# render/element_renderer.py

import ctypes
from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from pyglm import glm
import numpy as np
from OpenGL.GL import *

from domain.element import Area, Frame, Link, Node, Line, Point, Polygon, Solid
from geometry.area_builder import AreaBuilder
from geometry.frame_builder import FrameBuilder
from geometry.line_builder import LineBuilder
from geometry.link_builder import LinkBuilder
from geometry.node_builder import NodeBuilder
from geometry.point_builder import PointBuilder
from geometry.polygon_builder import PolygonBuilder
from logging_config import CadLogger
from render.gl_utils import mat4_data

logger = CadLogger.get(__name__)

# =================================================================
# ORTAK RENK MANTIĞI (tek kaynak)
# =================================================================

def _final_color_for(element):
    def _valid(c):
        if c is None:
            return None
        try:
            if len(c) >= 3:
                return (float(c[0]), float(c[1]), float(c[2]))
        except (TypeError, IndexError, ValueError):
            pass
        return None

    # 1. Element kendi rengi (kullanıcı değiştirdiyse)
    c = _valid(getattr(element, "color", None))
    if c is not None:
        return c

    # 2. Frame / Area section rengi
    sec = getattr(element, "section", None)
    if sec is not None:
        c = _valid(getattr(sec, "color", None))
        if c is not None:
            return c

    # 3. Link prop rengi (link.prop yoksa propname → project lookup yok, atla)
    prop = getattr(element, "prop", None)
    if prop is not None:
        c = _valid(getattr(prop, "color", None))
        if c is not None:
            return c

    # 4. Tip bazlı fallback
    if hasattr(element, "thickness"):
        return (0.5, 0.8, 1.0)   # Area
    if getattr(element, "propname", None):
        return (0.0, 1.0, 0.0)   # Link
    return (0.7, 0.7, 0.7)       # Node / genel




T = TypeVar("T")


class BaseRenderer(ABC, Generic[T]):
    supports_selection_edges = False

    def __init__(self, shader):

        self.shader = shader
        self.render_mode = 0   # 0 = simple, 1 = shaded (Varsayılan: simple)
        # ---------------------------------------------------------
        # Ana OpenGL buffer'ları
        # ---------------------------------------------------------

        self.vao = None
        self.vbo = None
        self.cbo = None
        self.ebo = None
        self.line_ebo = None
        self.id_vbo = None

        # ---------------------------------------------------------
        # Basit mod OpenGL buffer'ları
        # ---------------------------------------------------------
        self.simple_idbo = None
        self.simple_vao = None
        self.simple_vbo = None
        self.simple_cbo = None
        self.simple_vcount = 0
        self.simple_draw_mode = GL_LINES   # Alt sınıflar override eder

        # ---------------------------------------------------------
        # Elements
        # ---------------------------------------------------------

        self.elements: list[T] = []

        self.elem_to_idx: dict[str, tuple[int, int]] = {}
        self.elem_to_vcount: dict[str, int] = {}
        self.elem_to_inst: dict[str, int] = {}
        self.elem_to_cbo_offset: dict[str, int] = {}
        self.elem_to_simple_cbo_offset: dict[str, int] = {}
        self.elem_to_bounds: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._color_func = None

        self.vcount = 0
        self.icount = 0
        self.line_icount = 0
        self.inst_count = 0

        # ---------------------------------------------------------
        # Bounds
        # ---------------------------------------------------------

        self.bounds_min = np.array([float("inf")] * 3)
        self.bounds_max = np.array([float("-inf")] * 3)
        self.bounds_center = np.zeros(3)
        self.bounds_size = 1.0

        # ---------------------------------------------------------
        # Pick
        # ---------------------------------------------------------

        self.id_buffer_initialized = False

        # ---------------------------------------------------------
        # Point layout
        #   Frame / Area : pos3 + normal3 = 6 float
        #   Node  / Link : pos3 + normal3 + center3 = 9 float
        # ---------------------------------------------------------

        self.vertex_stride = 6 * 4
        self.has_center = False

        self.elem_to_simple_vcount: dict[str, int] = {}
        self.elem_to_edges: dict[str, np.ndarray] = {}
        self.point_size = 1000

    def _color_of(self, element):
        if self._color_func is not None:
            return self._color_func(element)
        return _final_color_for(element)

    # =============================================================
    # ABSTRACT
    # =============================================================

    @abstractmethod
    def build(self, e: T) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        pass

    @abstractmethod
    def draw_mode(self) -> int:
        pass

    def build_lines(self, e: T) -> np.ndarray:
        """FrameRenderer override eder."""
        return np.array([], dtype=np.uint32)

    def build_simple(self, e: T):
        """
        Basit mod (simple) için vertex + renk üretir.
        Alt sınıflar override eder.
        Returns: (vertices, colors)
        """
        return (
            np.array([], dtype=np.float32),
            np.array([], dtype=np.float32),
        )

    def render_pick(self, mvp, pick_shader, visible_ids=None, use_shaded=False, model=None):
        if pick_shader is None:
            return
        if model is None:
            model = glm.mat4(1.0)

        if use_shaded and self.vao and self.icount > 0:
            pick_shader.use()

            loc = pick_shader.get_loc("mvp")
            if loc != -1:
                glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))

            loc = pick_shader.get_loc("model")
            if loc != -1:
                glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(model))

            loc = pick_shader.get_loc("isConstantSize")
            if loc != -1:
                glUniform1i(loc, 1 if getattr(self, "uses_constant_size", False) else 0)

            loc = pick_shader.get_loc("pointScale")
            if loc != -1:
                glUniform1f(loc, float(getattr(self, "POINT_SCALE", 50.0)))

            glBindVertexArray(self.vao)
            glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, self.ebo)
            if visible_ids is None:
                glDrawElements(self.draw_mode(), self.icount, GL_UNSIGNED_INT, None)
            else:
                for element in self.elements:
                    uid = element.unique_id
                    if uid not in visible_ids or uid not in self.elem_to_idx:
                        continue
                    i_off, i_cnt = self.elem_to_idx[uid]
                    if i_cnt > 0:
                        glDrawElements(
                            self.draw_mode(), i_cnt, GL_UNSIGNED_INT,
                            ctypes.c_void_p(i_off * 4),
                        )
            glBindVertexArray(0)
            glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, 0)
            return

        self.render_simple(
            mvp, pick_shader, alpha=1.0, visible_ids=visible_ids, model=model, use_shade=False
        )

    def build_selection_lines(self, element) -> np.ndarray:
        return np.array([], dtype=np.float32)

    @staticmethod
    def _aabb_wireframe(mn, mx) -> np.ndarray:
        mn = np.asarray(mn, dtype=np.float32)
        mx = np.asarray(mx, dtype=np.float32)
        size = mx - mn
        pad = np.maximum(size * 0.05, 1e-4)
        mn = mn - pad
        mx = mx + pad
        x0, y0, z0 = mn
        x1, y1, z1 = mx
        corners = np.array([
            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
        ], dtype=np.float32)
        idx = np.array([
            [0, 1], [1, 2], [2, 3], [3, 0],
            [4, 5], [5, 6], [6, 7], [7, 4],
            [0, 4], [1, 5], [2, 6], [3, 7],
        ], dtype=np.int32)
        return corners[idx].reshape(-1, 3)

    # =============================================================
    # DIRTY
    # =============================================================

    def update_dirty(self, color_func=None):
        dirty = [e for e in self.elements if getattr(e, "needs_update", False)]
        if not dirty:
            return
        self._refresh_colors(color_func)
        
        for e in dirty:
            e.needs_update = False
            
    def update_single_element_color(self, element, color_getter=None):
        uid = getattr(element, "unique_id", None)
        if uid is None:
            return
        getter = color_getter or self._color_of
        rgb = np.array(getter(element)[:3], dtype=np.float32)

        if self.cbo and glIsBuffer(self.cbo) and uid in self.elem_to_cbo_offset:
            vc = self.elem_to_vcount.get(uid, 0)
            if vc > 0:
                data = np.tile(rgb, (vc, 1)).astype(np.float32)
                glBindBuffer(GL_ARRAY_BUFFER, self.cbo)
                glBufferSubData(GL_ARRAY_BUFFER, self.elem_to_cbo_offset[uid], data.nbytes, data)
                glBindBuffer(GL_ARRAY_BUFFER, 0)

        if self.simple_cbo and glIsBuffer(self.simple_cbo) and uid in self.elem_to_simple_cbo_offset:
            vc = self.elem_to_simple_vcount.get(uid, 0)
            if vc > 0:
                data = np.tile(rgb, (vc, 1)).astype(np.float32)
                glBindBuffer(GL_ARRAY_BUFFER, self.simple_cbo)
                glBufferSubData(GL_ARRAY_BUFFER, self.elem_to_simple_cbo_offset[uid], data.nbytes, data)
                glBindBuffer(GL_ARRAY_BUFFER, 0)

    def _refresh_colors(self, color_func=None):
        if not self.elements:
            return
        get_color = color_func or self._color_of
        
        # ---- Main CBO ----
        if self.cbo and glIsBuffer(self.cbo):
            cols = []
            for e in self.elements:
                if not getattr(e, "is_visible", getattr(e, "visible", True)):
                    continue
                if e.unique_id not in self.elem_to_vcount:
                    continue
                vc = self.elem_to_vcount[e.unique_id]
                if vc == 0:
                    continue
                color = get_color(e)
                cols.append(np.tile(color, (vc, 1)).astype(np.float32))
            
            if cols:
                new_colors = np.concatenate(cols)
                glBindBuffer(GL_ARRAY_BUFFER, self.cbo)
                glBufferSubData(GL_ARRAY_BUFFER, 0, new_colors.nbytes, new_colors)
                glBindBuffer(GL_ARRAY_BUFFER, 0)
        
        # ---- Simple CBO ----
        if self.simple_cbo is not None:
            simple_cols = []
            for e in self.elements:
                if not getattr(e, "is_visible", getattr(e, "visible", True)):
                    continue
                vc = self.elem_to_simple_vcount.get(e.unique_id, 0)
                if vc == 0:
                    continue
                simple_cols.append(np.tile(get_color(e), (vc, 1)).astype(np.float32))
            if simple_cols:
                new_colors = np.concatenate(simple_cols)
                glBindBuffer(GL_ARRAY_BUFFER, self.simple_cbo)
                current_size = glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE)
                if current_size == new_colors.nbytes:
                    glBufferSubData(GL_ARRAY_BUFFER, 0, new_colors.nbytes, new_colors)
                else:
                    glBufferData(GL_ARRAY_BUFFER, new_colors.nbytes, new_colors, GL_DYNAMIC_DRAW)
                glBindBuffer(GL_ARRAY_BUFFER, 0)

        for e in self.elements:
            e.needs_update = False
    # =============================================================
    # BOUNDS
    # =============================================================

    def get_bounds(self):
        return self.bounds_center.copy(), self.bounds_size

    # =============================================================
    # UPDATE
    # =============================================================

    def update(self, raw: list[T]):
        new_elements = [
                            e for e in raw
                            if getattr(e, "is_visible", getattr(e, "visible", True))
                        ]
        if (
            len(new_elements) == len(self.elements)
            and all(a is b for a, b in zip(self.elements, new_elements))
            and not any(getattr(e, "needs_update", False) for e in new_elements)
        ):
            return  # cache hit
        self.elements = new_elements
        self.elem_to_idx.clear()
        self.elem_to_vcount.clear()
        self.elem_to_inst.clear()
        self.elem_to_simple_vcount.clear()
        self.elem_to_cbo_offset.clear()
        self.elem_to_bounds.clear()
        self.elem_to_simple_cbo_offset.clear()
        self.elem_to_edges.clear()

        # --- Boş sahne -------------------------------------------------
        if not self.elements:
            self.vcount = 0
            self.icount = 0
            self.line_icount = 0
            self.inst_count = 0
            self._cleanup_main()
            self._cleanup_simple()
            return

        # --- Biriktiriciler -------------------------------------------
        verts, cols, ids, idxs, line_idxs = [], [], [], [], []
        simple_verts, simple_colors, simple_ids = [], [], []

        voff = ioff = line_ioff = 0
        simple_voff = 0

        self.bounds_min[:] = float("inf")
        self.bounds_max[:] = float("-inf")

        stride_floats = 9 if self.has_center else 6

        # --- Her element için -----------------------------------------
        for inst_idx, e in enumerate(self.elements):
            pick_id = int(getattr(e, "pick_id", e.unique_id))
            # ---------- Ana geometri ----------
            v, c, i = self.build(e)
            if len(v) > 0 and (len(v) % stride_floats) == 0:
                vc = len(v) // stride_floats
                ic = len(i)
                id_data = np.full(vc, pick_id, dtype=np.uint32)

                self.elem_to_idx[e.unique_id] = (ioff, ic)
                self.elem_to_vcount[e.unique_id] = vc
                self.elem_to_inst[e.unique_id] = inst_idx
                self.elem_to_cbo_offset[e.unique_id] = voff * 3 * 4

                arr = v.reshape(-1, stride_floats)
                if self.has_center:
                    pos = arr[:, 6:9]
                else:
                    pos = arr[:, :3]

                self.elem_to_bounds[e.unique_id] = (
                    pos.min(axis=0).copy(),
                    pos.max(axis=0).copy(),
                )
                self.bounds_min = np.minimum(self.bounds_min, pos.min(axis=0))
                self.bounds_max = np.maximum(self.bounds_max, pos.max(axis=0))

                if self.supports_selection_edges:
                    self.elem_to_edges[e.unique_id] = self._extract_boundary_edges(v, i, stride_floats)
                verts.append(v)
                cols.append(c)
                ids.append(id_data)
                idxs.append(i + voff)

                # Line (frame için)
                li = self.build_lines(e)
                if len(li) > 0:
                    line_idxs.append(li + voff)
                    line_ioff += len(li)

                voff += vc
                ioff += ic

            # ---------- Basit mod ----------
            sv, sc = self.build_simple(e)

            if sv is not None and len(sv) > 0:
                if (len(sv) % stride_floats) == 0:
                    simple_vc = len(sv) // stride_floats   # ← simple vertex sayısı
                    self.elem_to_simple_vcount[e.unique_id] = simple_vc
                    self.elem_to_simple_cbo_offset[e.unique_id] = simple_voff * 3 * 4
                    simple_verts.append(sv)
                    simple_colors.append(sc)
                    simple_ids.append(
                        np.full(simple_vc, pick_id, dtype=np.uint32)
                    )
                    if e.unique_id not in self.elem_to_bounds:
                        simple_pos = sv.reshape(-1, stride_floats)[:, :3]
                        self.elem_to_bounds[e.unique_id] = (
                            simple_pos.min(axis=0).copy(),
                            simple_pos.max(axis=0).copy(),
                        )
                    simple_voff += simple_vc
                else:
                    logger.info("...build_simple")
            else:
                self.elem_to_simple_vcount[e.unique_id] = 0   # ← boş element

        # --- Bounds ----------------------------------------------------
        if voff > 0:
            self.bounds_center = (self.bounds_min + self.bounds_max) * 0.5
            self.bounds_size = (
                np.linalg.norm(self.bounds_max - self.bounds_min) or 1.0
            )
        else:
            self.bounds_center = np.zeros(3)
            self.bounds_size = 1.0

        # --- Sayaçlar --------------------------------------------------
        self.vcount = voff
        self.icount = ioff
        self.line_icount = line_ioff
        self.inst_count = len(self.elements)

        # --- Ana buffer upload ----------------------------------------
        if self.icount > 0 and verts:
            vertex_data = np.concatenate(verts)
            color_data = np.concatenate(cols)
            id_data = np.concatenate(ids)
            index_data = np.concatenate(idxs)

            if line_idxs:
                line_index_data = np.concatenate(line_idxs)
            else:
                line_index_data = np.array([], dtype=np.uint32)

            self._upload(
                vertex_data,
                color_data,
                id_data,
                index_data,
                line_index_data,
            )
        # --- Simple buffer upload -------------------------------------
        if simple_verts:
            sv_all = np.concatenate(simple_verts).astype(np.float32)
            sc_all = np.concatenate(simple_colors).astype(np.float32)
            sid_all = np.concatenate(simple_ids)

            self._upload_simple(sv_all, sc_all, sid_all)
        else:
            self._cleanup_simple()

        for e in self.elements:
            e.needs_update = False

    # =============================================================
    # UPLOAD (main)
    # =============================================================

    def _upload(self, v, c, ids, i, line_i):
        # Sadece ana buffer'ları temizle, simple buffer'a DOKUNMA
        self._cleanup_main()

        self.vao = glGenVertexArrays(1)
        self.vbo = glGenBuffers(1)
        self.cbo = glGenBuffers(1)
        self.id_vbo = glGenBuffers(1)
        self.ebo = glGenBuffers(1)

        self.line_ebo = glGenBuffers(1) if len(line_i) > 0 else None

        glBindVertexArray(self.vao)

        # --- VBO ---
        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)
        glBufferData(GL_ARRAY_BUFFER, v.nbytes, v, GL_STATIC_DRAW)

        stride = self.vertex_stride

        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))

        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(12))

        if self.has_center:
            glEnableVertexAttribArray(4)
            glVertexAttribPointer(4, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(24))

        # --- Color ---
        glBindBuffer(GL_ARRAY_BUFFER, self.cbo)
        glBufferData(GL_ARRAY_BUFFER, c.nbytes, c, GL_DYNAMIC_DRAW)

        glEnableVertexAttribArray(2)
        glVertexAttribPointer(2, 3, GL_FLOAT, GL_FALSE, 3 * 4, ctypes.c_void_p(0))

        # --- Pick ID ---
        glBindBuffer(GL_ARRAY_BUFFER, self.id_vbo)
        glBufferData(GL_ARRAY_BUFFER, ids.nbytes, ids, GL_STATIC_DRAW)

        glEnableVertexAttribArray(3)
        glVertexAttribIPointer(3, 1, GL_UNSIGNED_INT, 0, None)

        # --- Triangle EBO ---
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, self.ebo)
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, i.nbytes, i, GL_STATIC_DRAW)

        # --- Line EBO ---
        if self.line_ebo is not None and len(line_i) > 0:
            glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, self.line_ebo)
            glBufferData(GL_ELEMENT_ARRAY_BUFFER, line_i.nbytes, line_i, GL_STATIC_DRAW)

        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, 0)

        self.id_buffer_initialized = True

    def _extract_boundary_edges(self, v, i, stride_floats):
        if len(i) == 0 or len(v) == 0:
            return np.array([], dtype=np.float32)

        raw_idx = np.asarray(i, dtype=np.int64).ravel()
        verts = np.asarray(v, dtype=np.float32).reshape(-1, stride_floats)
        n_verts = len(verts)

        # Zaten tek bir çizgi/kenar çifti geldiyse ([0, 1]) üçgen ayrıştırmaya girme
        if raw_idx.size == 2:
            i0, i1 = int(raw_idx[0]), int(raw_idx[1])
            if 0 <= i0 < n_verts and 0 <= i1 < n_verts:
                return np.concatenate([verts[i0], verts[i1]]).astype(np.float32)
            return np.array([], dtype=np.float32)

        # Üçgen indeks listesi 3'ün katı değilse fazla elemanları kırp veya boş dön
        if raw_idx.size < 3:
            return np.array([], dtype=np.float32)
        usable = (raw_idx.size // 3) * 3
        idx = raw_idx[:usable].reshape(-1, 3)
        count = {}
        for tri in idx:
            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                key = (a, b) if a < b else (b, a)
                count[key] = count.get(key, 0) + 1
        pos = np.asarray(v, dtype=np.float32).reshape(-1, stride_floats)[:, :3]
        edges = []
        for (a, b), n in count.items():
            if n != 1:
                continue
            edges.append([pos[a][0], pos[a][1], pos[a][2],
                        pos[b][0], pos[b][1], pos[b][2]])
        if not edges:
            return np.array([], dtype=np.float32)
        return np.array(edges, dtype=np.float32).reshape(-1, 6)

    def _extract_feature_edges(self, v, i, stride_floats, angle_deg=30.0):
        if len(i) == 0 or len(v) == 0:
            return np.array([], dtype=np.float32)
        idx = np.asarray(i, dtype=np.int64).reshape(-1, 3)
        pos = np.asarray(v, dtype=np.float32).reshape(-1, stride_floats)[:, :3]
        tri_n = np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]])
        lens = np.linalg.norm(tri_n, axis=1)
        lens[lens < 1e-9] = 1.0
        tri_n = tri_n / lens[:, None]
        cos_thr = float(np.cos(np.radians(angle_deg)))
        edge_tris = {}
        for ti, tri in enumerate(idx):
            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                key = (a, b) if a < b else (b, a)
                edge_tris.setdefault(key, []).append(ti)
        edges = []
        for (a, b), tlist in edge_tris.items():
            keep = False
            if len(tlist) == 1:
                keep = True
            else:
                n0 = tri_n[tlist[0]]
                for other in tlist[1:]:
                    if float(np.dot(n0, tri_n[other])) < cos_thr:
                        keep = True
                        break
            if not keep:
                continue
            edges.append([pos[a][0], pos[a][1], pos[a][2],
                        pos[b][0], pos[b][1], pos[b][2]])
        if not edges:
            return np.array([], dtype=np.float32)
        return np.array(edges, dtype=np.float32).reshape(-1, 6)

    def build_selection_segments(self, element) -> np.ndarray:
        return self.elem_to_edges.get(getattr(element, "unique_id", None),
                                    np.array([], dtype=np.float32))

    # =============================================================
    # UPLOAD (simple)
    # =============================================================

    def _upload_simple(self, v, c, ids):
        self._cleanup_simple()
        if len(v) == 0:
            return

        self.simple_vao = glGenVertexArrays(1)
        self.simple_vbo = glGenBuffers(1)
        self.simple_cbo = glGenBuffers(1)
        self.simple_idbo = glGenBuffers(1)

        glBindVertexArray(self.simple_vao)

        # Position (location 0) & Normal (location 1) — VBO, stride 24 veya 36
        glBindBuffer(GL_ARRAY_BUFFER, self.simple_vbo)
        glBufferData(GL_ARRAY_BUFFER, v.nbytes, v, GL_STATIC_DRAW)
        stride = self.vertex_stride

        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))

        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(12))

        if self.has_center:
            glEnableVertexAttribArray(4)
            glVertexAttribPointer(4, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(24))

        # Color (location 2) — CBO, stride 12 (3 float)
        glBindBuffer(GL_ARRAY_BUFFER, self.simple_cbo)
        glBufferData(GL_ARRAY_BUFFER, c.nbytes, c, GL_DYNAMIC_DRAW)
        glEnableVertexAttribArray(2)
        glVertexAttribPointer(2, 3, GL_FLOAT, GL_FALSE, 12, ctypes.c_void_p(0))

        # Pick ID (location 3) — idbo
        glBindBuffer(GL_ARRAY_BUFFER, self.simple_idbo)
        glBufferData(GL_ARRAY_BUFFER, ids.nbytes, ids, GL_STATIC_DRAW)
        glEnableVertexAttribArray(3)
        glVertexAttribIPointer(3, 1, GL_UNSIGNED_INT, 0, ctypes.c_void_p(0))

        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)

        stride_floats = 9 if self.has_center else 6
        self.simple_vcount = len(v) // stride_floats

    # =============================================================
    # SHADED RENDER
    # =============================================================

    def render(self, mvp, model=None, cam_pos=None, view=None, proj=None, visible_ids=None):
        if not self.vao or self.icount == 0:
            return
        if model is None:
            model = glm.mat4(1.0)
        if self.shader is None:
            return

        self.shader.use()

        mode_loc = self.shader.get_loc("renderMode")
        if mode_loc != -1:
            glUniform1i(mode_loc, self.render_mode)
            
        glUniformMatrix4fv(self.shader.get_loc("mvp"), 1, GL_FALSE, glm.value_ptr(mvp))
        glUniformMatrix4fv(self.shader.get_loc("model"), 1, GL_FALSE, glm.value_ptr(model))

        normal_matrix = glm.transpose(glm.inverse(glm.mat3(model)))
        glUniformMatrix3fv(
            self.shader.get_loc("normalMatrix"), 1, GL_FALSE,
            glm.value_ptr(normal_matrix),
        )

        if view is not None:
            loc = self.shader.get_loc("view")
            if loc != -1:
                glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(view))

        if proj is not None:
            loc = self.shader.get_loc("projection")
            if loc != -1:
                glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(proj))

        cl = self.shader.get_loc("useVertexColor")
        if cl != -1:
            glUniform1i(cl, 1)


        rim_intensity_loc = self.shader.get_loc("rimIntensity")
        if rim_intensity_loc != -1:
            glUniform1f(rim_intensity_loc, 0.08)
        rim_power_loc = self.shader.get_loc("rimPower")
        if rim_power_loc != -1:
            glUniform1f(rim_power_loc, 3.0)

        if cam_pos is not None:
            loc = self.shader.get_loc("lights.viewPos")
            if loc != -1:
                glUniform3f(loc, cam_pos.x, cam_pos.y, cam_pos.z)

        glBindVertexArray(self.vao)
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, self.ebo)
        if visible_ids is None:
            glDrawElements(self.draw_mode(), self.icount, GL_UNSIGNED_INT, None)
        else:
            for element in self.elements:
                uid = element.unique_id
                if uid not in visible_ids or uid not in self.elem_to_idx:
                    continue
                i_off, i_cnt = self.elem_to_idx[uid]
                if i_cnt == 0:
                    continue
                glDrawElements(
                    self.draw_mode(), i_cnt, GL_UNSIGNED_INT,
                    ctypes.c_void_p(i_off * 4),
                )
        glBindVertexArray(0)
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, 0)

    # =============================================================
    # SIMPLE RENDER
    # =============================================================

    def render_simple(self, mvp, shader, color=None, alpha=0.5, point_size=None,
                      visible_ids=None, model=None, use_shade=True):
        if not self.simple_vao or self.simple_vcount == 0:
            return
        sh = shader or self.shader
        sh.use()
        if model is None:
            model = glm.mat4(1.0)

        loc = sh.get_loc("mvp")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))

        loc = sh.get_loc("model")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(model))

        loc = sh.get_loc("useShade")
        if loc != -1:
            glUniform1i(loc, 1 if use_shade else 0)

        loc = sh.get_loc("isConstantSize")
        if loc != -1:
            glUniform1i(loc, 1 if getattr(self, "uses_constant_size", False) else 0)

        loc = sh.get_loc("pointScale")
        if loc != -1:
            glUniform1f(loc, float(getattr(self, "POINT_SCALE", 50.0)))

        loc = sh.get_loc("pointSize")
        if loc != -1:
            glUniform1f(loc, float(point_size if point_size is not None else self.point_size))

        loc = sh.get_loc("useVertexColor")
        if loc != -1:
            glUniform1i(loc, 1 if color is None else 0)

        if color is not None:
            oc = sh.get_loc("objectColor")
            if oc != -1:
                glUniform3f(oc, color[0], color[1], color[2])

        loc = sh.get_loc("alpha")
        if loc != -1:
            glUniform1f(loc, float(alpha))

        glBindVertexArray(self.simple_vao)
        if visible_ids is None:
            glDrawArrays(self.simple_draw_mode, 0, self.simple_vcount)
        else:
            offset = 0
            for element in self.elements:
                vc_ = self.elem_to_simple_vcount.get(element.unique_id, 0)
                if vc_ == 0:
                    continue
                if element.unique_id in visible_ids:
                    glDrawArrays(self.simple_draw_mode, offset, vc_)
                offset += vc_
        glBindVertexArray(0)

    # =============================================================
    # COLORS
    # =============================================================

    def update_colors(self, elements, color_func):
        if not self.cbo or not elements:
            return

        cols = []
        for e in elements:
            if e.unique_id not in self.elem_to_vcount:
                continue
            vc = self.elem_to_vcount[e.unique_id]
            if vc == 0:
                continue
            
            # DÜZELTME: Rengin daima RGB (3 elemanlı) olmasını garanti et
            raw_color = color_func(e)
            rgb_color = np.array(raw_color[:3], dtype=np.float32)
            
            cols.append(
                np.tile(rgb_color, (vc, 1))
            )

        if cols:
            new_colors = np.concatenate(cols)
            glBindBuffer(GL_ARRAY_BUFFER, self.cbo)
            glBufferSubData(GL_ARRAY_BUFFER, 0, new_colors.nbytes, new_colors)
            glBindBuffer(GL_ARRAY_BUFFER, 0)

    def update_simple_colors(self, elements, color_func):
        if self.simple_cbo is None:
            return
        if not self.elements:
            return
        simple_cols = []
        for e in self.elements:
            if not getattr(e, "is_visible", getattr(e, "visible", True)):
                continue
            if not e.is_visible:
                continue
            vc = self.elem_to_simple_vcount.get(e.unique_id, 0)
            if vc == 0:
                continue
            color = color_func(e)
            simple_cols.append(np.tile(np.array(color[:3], dtype=np.float32), (vc, 1)))
        if not simple_cols:
            return
        new_colors = np.concatenate(simple_cols).astype(np.float32)
        glBindBuffer(GL_ARRAY_BUFFER, self.simple_cbo)
        current_size = glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE)
        if current_size == new_colors.nbytes:
            glBufferSubData(GL_ARRAY_BUFFER, 0, new_colors.nbytes, new_colors)
        else:
            glBufferData(GL_ARRAY_BUFFER, new_colors.nbytes, new_colors, GL_DYNAMIC_DRAW)
        glBindBuffer(GL_ARRAY_BUFFER, 0)

    # =============================================================
    # GET
    # =============================================================

    def get(self, eid: str) -> T | None:
        return next((e for e in self.elements if e.unique_id == eid), None)

    # =============================================================
    # CLEANUP
    # =============================================================

    def _cleanup_main(self):
        for buf in [self.vbo, self.cbo, self.id_vbo, self.ebo, self.line_ebo]:
            if buf and glIsBuffer(buf):
                glDeleteBuffers(1, [int(buf)])

        if self.vao and glIsVertexArray(self.vao):
            glDeleteVertexArrays(1, [int(self.vao)])

        self.vao = None
        self.vbo = None
        self.cbo = None
        self.id_vbo = None
        self.ebo = None
        self.line_ebo = None
        self.id_buffer_initialized = False

    def _cleanup_simple(self):
        for buf in [self.simple_vbo, self.simple_cbo, self.simple_idbo]:
            if buf and glIsBuffer(buf):
                glDeleteBuffers(1, [int(buf)])

        if self.simple_vao and glIsVertexArray(self.simple_vao):
            glDeleteVertexArrays(1, [int(self.simple_vao)])

        self.simple_idbo = None
        self.simple_vao = None
        self.simple_vbo = None
        self.simple_cbo = None
        self.simple_vcount = 0

    def cleanup(self):
        self._cleanup_main()
        self._cleanup_simple()

# =================================================================
# NODE
# =================================================================

class NodeRenderer(BaseRenderer[Node]):
    uses_constant_size = True
    DEFAULT_POINT_SIZE = 6.0
    POINT_SCALE = 0.002

    def __init__(self, shader):
        super().__init__(shader)
        self.builder = NodeBuilder()
        self.vertex_stride = 9 * 4
        self.has_center = True
        self.simple_draw_mode = GL_TRIANGLES
        self.point_size = self.DEFAULT_POINT_SIZE

        # Serbest düğümlerin simple modda GL_POINTS ile çizimi için ikincil bufferlar
        self.free_vao = None
        self.free_vbo = None
        self.free_cbo = None
        self.free_idbo = None
        self.free_vcount = 0
        self.free_elements: list[Node] = []
        self.elem_to_free_cbo_offset: dict[str, int] = {}

    def set_point_size(self, px: float) -> bool:
        px = float(px)
        if px <= 0 or abs(self.point_size - px) < 1e-6:
            return False
        self.point_size = px
        return True

    def _simple_node_color(self, n: Node, fallback_cols: np.ndarray) -> np.ndarray:
        # Seçiliyse veya kullanıcı özel renk atadıysa onu kullan; aksi halde builder sembol rengini koru
        if getattr(n, "is_selected", False) or getattr(n, "color", None) is not None:
            col = np.array(self._color_of(n)[:3], dtype=np.float32)
            return np.tile(col, (len(fallback_cols), 1))
        return fallback_cols

    def build(self, n: Node):
        return self.builder.build(n)

    def build_simple(self, n: Node):
        v, c = self.builder.build_simple(n)
        if len(v) == 0:
            return np.array([], dtype=np.float32), np.array([], dtype=np.float32)
        return v, self._simple_node_color(n, c)

    def draw_mode(self) -> int:
        return GL_TRIANGLES

    def update(self, raw: list[Node]):
        super().update(raw)
        self._rebuild_free_points()

    def _rebuild_free_points(self):
        self._cleanup_free_points()
        self.free_elements.clear()
        self.elem_to_free_cbo_offset.clear()

        if not self.elements:
            return

        verts, cols, ids = [], [], []
        offset = 0
        for n in self.elements:
            v, c = self.builder.build_simple_point(n)
            if len(v) == 0:
                continue
            pick_id = int(getattr(n, "pick_id", n.unique_id))
            col = self._simple_node_color(n, c)
            self.free_elements.append(n)
            self.elem_to_free_cbo_offset[n.unique_id] = offset * 3 * 4
            verts.append(v)
            cols.append(col)
            ids.append(np.array([pick_id], dtype=np.uint32))
            offset += 1

        if not verts:
            return

        v_all = np.concatenate(verts).astype(np.float32)
        c_all = np.concatenate(cols).astype(np.float32)
        id_all = np.concatenate(ids).astype(np.uint32)

        self.free_vao = glGenVertexArrays(1)
        self.free_vbo = glGenBuffers(1)
        self.free_cbo = glGenBuffers(1)
        self.free_idbo = glGenBuffers(1)

        glBindVertexArray(self.free_vao)

        glBindBuffer(GL_ARRAY_BUFFER, self.free_vbo)
        glBufferData(GL_ARRAY_BUFFER, v_all.nbytes, v_all, GL_STATIC_DRAW)
        stride = self.vertex_stride
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(12))
        glEnableVertexAttribArray(4)
        glVertexAttribPointer(4, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(24))

        glBindBuffer(GL_ARRAY_BUFFER, self.free_cbo)
        glBufferData(GL_ARRAY_BUFFER, c_all.nbytes, c_all, GL_DYNAMIC_DRAW)
        glEnableVertexAttribArray(2)
        glVertexAttribPointer(2, 3, GL_FLOAT, GL_FALSE, 12, ctypes.c_void_p(0))

        glBindBuffer(GL_ARRAY_BUFFER, self.free_idbo)
        glBufferData(GL_ARRAY_BUFFER, id_all.nbytes, id_all, GL_STATIC_DRAW)
        glEnableVertexAttribArray(3)
        glVertexAttribIPointer(3, 1, GL_UNSIGNED_INT, 0, ctypes.c_void_p(0))

        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        self.free_vcount = len(self.free_elements)

    def update_simple_colors(self, elements, color_func):
        super().update_simple_colors(elements, color_func)
        if not self.free_cbo or not self.free_elements:
            return
        cols = []
        for n in self.free_elements:
            c = color_func(n) if (getattr(n, "is_selected", False) or getattr(n, "color", None) is not None) else self.builder.COLOR_NODE
            cols.append(np.array([c[:3]], dtype=np.float32))
        if cols:
            new_colors = np.concatenate(cols).astype(np.float32)
            glBindBuffer(GL_ARRAY_BUFFER, self.free_cbo)
            glBufferSubData(GL_ARRAY_BUFFER, 0, new_colors.nbytes, new_colors)
            glBindBuffer(GL_ARRAY_BUFFER, 0)

    def render(self, mvp, model=None, cam_pos=None, view=None, proj=None, visible_ids=None):
        if self.shader:
            self.shader.use()
            loc = self.shader.get_loc("isConstantSize")
            if loc != -1:
                glUniform1i(loc, 1)
            loc = self.shader.get_loc("pointScale")
            if loc != -1:
                glUniform1f(loc, float(self.POINT_SCALE))
        super().render(mvp, model, cam_pos, view, proj, visible_ids=visible_ids)

    def render_simple(self, mvp, shader, color=None, alpha=1.0, point_size=None,
                      visible_ids=None, model=None, use_shade=False):
        has_symbols = bool(self.simple_vao and self.simple_vcount > 0)
        has_points = bool(self.free_vao and self.free_vcount > 0)
        if not has_symbols and not has_points:
            return

        sh = shader or self.shader
        if sh is None:
            return
        sh.use()
        if model is None:
            model = glm.mat4(1.0)

        loc = sh.get_loc("mvp")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))

        loc = sh.get_loc("model")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(model))

        loc = sh.get_loc("useShade")
        if loc != -1:
            glUniform1i(loc, 1 if use_shade else 0)

        loc = sh.get_loc("useVertexColor")
        if loc != -1:
            glUniform1i(loc, 1 if color is None else 0)

        if color is not None:
            oc = sh.get_loc("objectColor")
            if oc != -1:
                glUniform3f(oc, color[0], color[1], color[2])

        loc = sh.get_loc("alpha")
        if loc != -1:
            glUniform1f(loc, float(alpha))

        # 1) Mesnet / Yay / Kısıt içeren düğümler -> Sabit ekran boyutlu 3B üçgen semboller
        if has_symbols:
            loc = sh.get_loc("isConstantSize")
            if loc != -1:
                glUniform1i(loc, 1)
            loc = sh.get_loc("pointScale")
            if loc != -1:
                glUniform1f(loc, float(self.POINT_SCALE))

            glBindVertexArray(self.simple_vao)
            if visible_ids is None:
                glDrawArrays(GL_TRIANGLES, 0, self.simple_vcount)
            else:
                offset = 0
                for element in self.elements:
                    vc_ = self.elem_to_simple_vcount.get(element.unique_id, 0)
                    if vc_ == 0:
                        continue
                    if element.unique_id in visible_ids:
                        glDrawArrays(GL_TRIANGLES, offset, vc_)
                    offset += vc_
            glBindVertexArray(0)

        # 2) Serbest düğümler -> Piksel noktası (GL_POINTS)
        if has_points:
            loc = sh.get_loc("isConstantSize")
            if loc != -1:
                glUniform1i(loc, 0)
            loc = sh.get_loc("pointSize")
            if loc != -1:
                glUniform1f(loc, float(point_size if point_size is not None else self.point_size))

            glBindVertexArray(self.free_vao)
            glEnable(GL_PROGRAM_POINT_SIZE)
            if visible_ids is None:
                glDrawArrays(GL_POINTS, 0, self.free_vcount)
            else:
                for idx, element in enumerate(self.free_elements):
                    if element.unique_id in visible_ids:
                        glDrawArrays(GL_POINTS, idx, 1)
            glDisable(GL_PROGRAM_POINT_SIZE)
            glBindVertexArray(0)

    def render_pick(self, mvp, pick_shader, visible_ids=None, use_shaded=False, model=None):
        if use_shaded:
            super().render_pick(mvp, pick_shader, visible_ids=visible_ids, use_shaded=True, model=model)
            return
        self.render_simple(
            mvp, pick_shader, alpha=1.0, point_size=10.0,
            visible_ids=visible_ids, model=model, use_shade=False,
        )

    def _cleanup_free_points(self):
        for buf in (self.free_vbo, self.free_cbo, self.free_idbo):
            if buf and glIsBuffer(buf):
                glDeleteBuffers(1, [int(buf)])
        if self.free_vao and glIsVertexArray(self.free_vao):
            glDeleteVertexArrays(1, [int(self.free_vao)])
        self.free_vao = None
        self.free_vbo = None
        self.free_cbo = None
        self.free_idbo = None
        self.free_vcount = 0

    def cleanup(self):
        self._cleanup_free_points()
        super().cleanup()

# =================================================================
# FRAME
# =================================================================

class FrameRenderer(BaseRenderer[Frame]):

    def __init__(self, shader):
        super().__init__(shader)
        self.builder = FrameBuilder()
        self.vertex_stride = 6 * 4
        self.has_center = False
        self.simple_draw_mode = GL_LINES

    def build(self, f):
        v, c, i = self.builder.build(f)
        return v, c, i

    def build_lines(self, f):
        return self.builder.build_lines(f)

    def build_simple(self, frame):
        v = self.builder.build_simple_lines(frame)
        if len(v) == 0:
            return np.array([], dtype=np.float32), np.array([], dtype=np.float32)
        color = self._color_of(frame)
        c = np.tile(np.array(color[:3], dtype=np.float32), (len(v) // 6, 1))
        return v, c

    def draw_mode(self):
        return GL_TRIANGLES

    def render(self, mvp, model=None, cam_pos=None, view=None, proj=None,
               visible_ids=None):
        self.shader.use()
        loc = self.shader.get_loc("isConstantSize")
        if loc != -1:
            glUniform1i(loc, 0)
        a = self.shader.get_loc("alpha")
        if a != -1:
            glUniform1f(a, 0.8)
        super().render(mvp, model, cam_pos, view, proj, visible_ids=visible_ids)

    def build_selection_lines(self, f):
        v = self.builder.build_simple_lines(f)
        if v is None or len(v) == 0:
            return np.array([], dtype=np.float32)
        pos = np.asarray(v, dtype=np.float32).reshape(-1, 6)[:, :3]
        return pos.reshape(-1, 6)
# =================================================================
# AREA
# =================================================================

class AreaRenderer(BaseRenderer[Area]):
    supports_selection_edges = True

    def __init__(self, shader):
        super().__init__(shader)
        self.builder = AreaBuilder()
        self.lighting = None
        self.vertex_stride = 6 * 4
        self.has_center = False
        self.simple_draw_mode = GL_TRIANGLES

    def build(self, a):
        return self.builder.build(a)

    def build_selection_lines(self, e):
        return self.build_selection_segments(e)

    def build_simple(self, a):
        v = self.builder.build_simple(a)
        if len(v) == 0:
            return np.array([], dtype=np.float32), np.array([], dtype=np.float32)
        color = self._color_of(a)
        c = np.tile(np.array(color[:3], dtype=np.float32), (len(v) // 6, 1))
        return v, c

    def draw_mode(self):
        return GL_TRIANGLES

    def set_lighting(self, l):
        self.lighting = l

    def render(self, mvp, model=None, cam_pos=None, view=None, proj=None,
               visible_ids=None):
        self.shader.use()
        loc = self.shader.get_loc("isConstantSize")
        if loc != -1:
            glUniform1i(loc, 0)
        a = self.shader.get_loc("alpha")
        if a != -1:
            glUniform1f(a, 0.4)
        mode_loc = self.shader.get_loc("renderMode")
        if mode_loc != -1:
            glUniform1i(mode_loc, self.render_mode)
        super().render(mvp, model, cam_pos, view, proj, visible_ids=visible_ids)


# =================================================================
# LINK
# =================================================================

class LinkRenderer(BaseRenderer[Link]):

    def __init__(self, shader):
        super().__init__(shader)
        self.builder = LinkBuilder()
        self.vertex_stride = 6 * 4
        self.has_center = False
        self.simple_draw_mode = GL_LINES

    def build(self, l):
        v, c, i = self.builder.build(l)

        # Builder 9-float döndürüyorsa 6-float'a indir
        if len(v) > 0 and len(v) % 9 == 0:
            v_6 = []
            for j in range(0, len(v), 9):
                v_6.extend([v[j], v[j+1], v[j+2], v[j+3], v[j+4], v[j+5]])
            v = np.array(v_6, dtype=np.float32)

        return v, c, i

    def build_simple(self, l):
        v = self.builder.build_simple_lines(l)
        if len(v) == 0:
            return np.array([], dtype=np.float32), np.array([], dtype=np.float32)
        color = self._color_of(l)
        c = np.tile(np.array(color[:3], dtype=np.float32), (len(v) // 6, 1))
        return v, c

    def draw_mode(self):
        return GL_TRIANGLES

    def render(self, mvp, model=None, cam_pos=None, view=None, proj=None,
               visible_ids=None):
        self.shader.use()
        loc = self.shader.get_loc("isConstantSize")
        if loc != -1:
            glUniform1i(loc, 0)
        super().render(mvp, model, cam_pos, view, proj, visible_ids=visible_ids)

    def build_selection_lines(self, l):
        v = self.builder.build_simple_lines(l)
        if v is None or len(v) == 0:
            return np.array([], dtype=np.float32)
        pos = np.asarray(v, dtype=np.float32).reshape(-1, 6)[:, :3]
        return pos.reshape(-1, 6)

class PolygonRenderer(BaseRenderer[Polygon]):
    supports_selection_edges = True

    def __init__(self, shader):
        super().__init__(shader)
        self.builder = PolygonBuilder()
        self.vertex_stride = 6 * 4
        self.has_center = False
        self.simple_draw_mode = GL_TRIANGLES

    def build(self, p):
        return self.builder.build(p)

    def build_selection_lines(self, e):
        return self.build_selection_segments(e)

    def build_lines(self, p):
        return self.builder.build_lines(p)

    def build_simple(self, p):
        v = self.builder.build_simple(p)
        if v is None or len(v) == 0:
            return (np.array([], dtype=np.float32),
                    np.array([], dtype=np.float32))
        vc = len(v) // 6
        c = np.tile(_final_color_for(p)[:3], (vc, 1)).astype(np.float32)
        return v, c

    def draw_mode(self):
        return GL_TRIANGLES

class LineRenderer(BaseRenderer[Line]):

    def __init__(self, shader):
        super().__init__(shader)
        self.builder = LineBuilder()
        self.vertex_stride = 6 * 4   # pos3 + normal3
        self.has_center = False
        self.simple_draw_mode = GL_LINES

    def _endpoints(self, ln):
        p1 = getattr(ln, "p1", None) or getattr(ln, "v1", None)
        p2 = getattr(ln, "p2", None) or getattr(ln, "v2", None)
        return p1, p2

    def _line_verts(self, ln) -> np.ndarray:
        v = self.builder.build_simple_lines(ln)
        if len(v) > 0:
            return v
        p1, p2 = self._endpoints(ln)
        if p1 is None or p2 is None:
            return np.array([], dtype=np.float32)
        return np.array([
            p1.x, p1.y, p1.z, 0.0, 0.0, 1.0,
            p2.x, p2.y, p2.z, 0.0, 0.0, 1.0,
        ], dtype=np.float32)

    def build(self, ln):
        v = self._line_verts(ln)
        if len(v) == 0:
            return (
                np.array([], dtype=np.float32),
                np.array([], dtype=np.float32),
                np.array([], dtype=np.uint32),
            )
        c = np.tile(_final_color_for(ln)[:3], (2, 1)).astype(np.float32)
        i = np.array([0, 1], dtype=np.uint32)
        return v, c, i

    def build_simple(self, ln):
        v = self._line_verts(ln)
        if len(v) == 0:
            return np.array([], dtype=np.float32), np.array([], dtype=np.float32)
        c = np.tile(_final_color_for(ln)[:3], (2, 1)).astype(np.float32)
        return v, c

    def draw_mode(self):
        return GL_LINES

    def draw(self, mvp, visible_ids=None):
        self.render_simple(mvp, self.shader, alpha=1.0, visible_ids=visible_ids)

    def render_pick(self, mvp, pick_shader, visible_ids=None, use_shaded=False, model=None):
        if not self.simple_vao or self.simple_vcount == 0 or not pick_shader:
            return
        if model is None:
            model = glm.mat4(1.0)
        pick_shader.use()
        loc = pick_shader.get_loc("mvp")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))
        loc = pick_shader.get_loc("model")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(model))
        glBindVertexArray(self.simple_vao)
        if visible_ids is None:
            glDrawArrays(GL_LINES, 0, self.simple_vcount)
        else:
            offset = 0
            for e in self.elements:
                vc_ = self.elem_to_simple_vcount.get(e.unique_id, 0)
                if vc_ == 0:
                    continue
                if e.unique_id in visible_ids:
                    glDrawArrays(GL_LINES, offset, vc_)
                offset += vc_
        glBindVertexArray(0)

    def build_selection_lines(self, ln):
        v = self._line_verts(ln)
        if len(v) == 0:
            return np.array([], dtype=np.float32)
        pos = v.reshape(-1, 6)[:, :3]
        return pos.reshape(-1, 6)

class PointRenderer(BaseRenderer[Point]):
    DEFAULT_POINT_SIZE = 5.0

    def __init__(self, shader):
        super().__init__(shader)
        self.builder = PointBuilder()
        self.vertex_stride = 9 * 4   # pos3 + normal3 + center3
        self.has_center = True
        self.simple_draw_mode = GL_POINTS
        self.point_size = self.DEFAULT_POINT_SIZE

    def set_point_size(self, px: float) -> bool:
        px = float(px)
        if px <= 0 or abs(self.point_size - px) < 1e-6:
            return False
        self.point_size = px
        return True

    def build(self, p: Point):
        # Saf Point yalnızca nokta olarak çizilir (shaded mesh yoktur)
        return (
            np.array([], dtype=np.float32),
            np.array([], dtype=np.float32),
            np.array([], dtype=np.uint32),
        )

    def build_simple(self, p: Point):
        v = self.builder.build_simple_points(p)
        c = np.array([self._color_of(p)[:3]], dtype=np.float32)
        return v, c

    def render_pick(self, mvp, pick_shader, visible_ids=None, use_shaded=False, model=None):
        self.render_simple(
            mvp, pick_shader, alpha=1.0, point_size=10.0,
            visible_ids=visible_ids, model=model, use_shade=False
        )
        
    def draw_mode(self) -> int:
        return GL_POINTS

    def render_simple(self, mvp, shader, color=None, alpha=1.0, point_size=None,
                      visible_ids=None, model=None, use_shade=False):
        if not self.simple_vao or self.simple_vcount == 0:
            return
        sh = shader or self.shader
        sh.use()
        if model is None:
            model = glm.mat4(1.0)

        loc = sh.get_loc("pointSize")
        if loc != -1:
            glUniform1f(loc, float(point_size if point_size is not None else self.point_size))

        loc = sh.get_loc("mvp")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))

        loc = sh.get_loc("model")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(model))

        loc = sh.get_loc("useShade")
        if loc != -1:
            glUniform1i(loc, 1 if use_shade else 0)

        loc = sh.get_loc("useVertexColor")
        if loc != -1:
            glUniform1i(loc, 1 if color is None else 0)

        if color is not None:
            oc = sh.get_loc("objectColor")
            if oc != -1:
                glUniform3f(oc, color[0], color[1], color[2])

        loc = sh.get_loc("alpha")
        if loc != -1:
            glUniform1f(loc, float(alpha))

        glBindVertexArray(self.simple_vao)
        glEnable(GL_PROGRAM_POINT_SIZE)

        if visible_ids is None:
            glDrawArrays(GL_POINTS, 0, self.simple_vcount)
        else:
            offset = 0
            for element in self.elements:
                vc_ = self.elem_to_simple_vcount.get(element.unique_id, 1)
                if vc_ == 0:
                    continue
                if element.unique_id in visible_ids:
                    glDrawArrays(GL_POINTS, offset, vc_)
                offset += vc_

        glDisable(GL_PROGRAM_POINT_SIZE)
        glBindVertexArray(0)

class SolidRenderer(BaseRenderer[Solid]):
    supports_selection_edges = True

    def __init__(self, shader):
        super().__init__(shader)
        self.vertex_stride = 6 * 4
        self.has_center = False
        self.simple_draw_mode = GL_LINES

    def build(self, s: Solid):
        pts = getattr(s, "points", []) or []
        faces = getattr(s, "faces", []) or []
        if len(pts) < 4 or not faces:
            return (
                np.array([], dtype=np.float32),
                np.array([], dtype=np.float32),
                np.array([], dtype=np.uint32),
            )

        color = _final_color_for(s)[:3]
        verts = []
        idxs = []
        v_cursor = 0

        for face in faces:
            if len(face) < 3:
                continue
            p0 = pts[face[0]]
            p1 = pts[face[1]]
            p2 = pts[face[2]]
            u = np.array([p1.x - p0.x, p1.y - p0.y, p1.z - p0.z], dtype=np.float32)
            v = np.array([p2.x - p0.x, p2.y - p0.y, p2.z - p0.z], dtype=np.float32)
            n = np.cross(u, v)
            norm = float(np.linalg.norm(n))
            n = (n / norm) if norm > 1e-9 else np.array([0.0, 0.0, 1.0], dtype=np.float32)

            for idx in face:
                pt = pts[idx]
                verts.extend([pt.x, pt.y, pt.z, float(n[0]), float(n[1]), float(n[2])])

            for k in range(1, len(face) - 1):
                idxs.extend([v_cursor, v_cursor + k, v_cursor + k + 1])

            v_cursor += len(face)

        if not verts:
            return (
                np.array([], dtype=np.float32),
                np.array([], dtype=np.float32),
                np.array([], dtype=np.uint32),
            )

        v_arr = np.array(verts, dtype=np.float32)
        vc = len(v_arr) // 6
        c_arr = np.tile(np.array(color, dtype=np.float32), (vc, 1))
        i_arr = np.array(idxs, dtype=np.uint32)
        return v_arr, c_arr, i_arr

    def build_selection_lines(self, s):
        v, _, i = self.build(s)
        return self._extract_feature_edges(v, i, 6, angle_deg=30.0)

    def build_simple(self, s: Solid):
        pts = getattr(s, "points", []) or []
        faces = getattr(s, "faces", []) or []
        if len(pts) < 3 or not faces:
            return np.array([], dtype=np.float32), np.array([], dtype=np.float32)

        edge_set: set[tuple[int, int]] = set()
        line_verts = []
        for face in faces:
            m = len(face)
            for k in range(m):
                a, b = face[k], face[(k + 1) % m]
                key = (min(a, b), max(a, b))
                if key in edge_set:
                    continue
                edge_set.add(key)
                pa, pb = pts[a], pts[b]
                line_verts.extend([
                    pa.x, pa.y, pa.z, 0.0, 0.0, 1.0,
                    pb.x, pb.y, pb.z, 0.0, 0.0, 1.0,
                ])

        if not line_verts:
            return np.array([], dtype=np.float32), np.array([], dtype=np.float32)

        v_arr = np.array(line_verts, dtype=np.float32)
        vc = len(v_arr) // 6
        c_arr = np.tile(_final_color_for(s)[:3], (vc, 1)).astype(np.float32)
        return v_arr, c_arr

    def draw_mode(self) -> int:
        return GL_TRIANGLES

    def render_pick(self, mvp, pick_shader, visible_ids=None, use_shaded=True, model=None):
        super().render_pick(
            mvp, pick_shader, visible_ids=visible_ids, use_shaded=use_shaded, model=model
        )