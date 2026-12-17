# render/presentation_renderer.py
from __future__ import annotations
from utils.geometry_utils import get_plane_frame, frame_local_axes, centroid

import ctypes
import math

import numpy as np
from OpenGL.GL import *
from pyglm import glm

from render.axes_renderer import LocalAxesRenderer
from render.global_axis_renderer import GlobalAxisRenderer
from render.grid_renderer import GridRenderer, BubbleRenderer
from render.label_batch import LabelBatch
from render.load_renderer import LoadRenderer
from tools.font_atlas import FontAtlas
from logging_config import CadLogger

logger = CadLogger.get(__name__)


class PresentationRenderer:

    def __init__(
        self,
        standard_shader=None,
        axes_shader=None,
        overlay_shader=None,
        simple_shader=None,
        grid_shader=None,
        label_shader=None,
        math_model_renderer=None,
    ):
        self.math_model_renderer = math_model_renderer

        self.standard_shader = standard_shader
        self.axes_shader = axes_shader
        self.overlay_shader = overlay_shader
        self.simple_shader = simple_shader
        self.grid_shader = grid_shader
        self.label_shader = label_shader

        self.scene = None
        self.math_model = None
        self.engine = None
        self._projection = "3d"
        self._scene_polygons = []
        self._scene_lines = []

        self.global_axis = GlobalAxisRenderer(axes_shader)
        self.grid = GridRenderer(grid_shader)
        self.bubble = BubbleRenderer(grid_shader)

        self.loads = LoadRenderer()
        self.axes = LocalAxesRenderer(axes_shader)

        self.font = FontAtlas(None, size=32, supersample=2)
        self.labels = LabelBatch(label_shader, self.font)

        self.zone_vao = None
        self.zone_vbo = None
        self.zone_vcount = 0
        self.zone_outline_vao = None
        self.zone_outline_vbo = None
        self.zone_outline_vcount = 0

        self.show = {}

    @property
    def polygon(self):
        return self.math_model_renderer.polygon_r if self.math_model_renderer else None

    @property
    def lines(self):
        return self.math_model_renderer.line_r if self.math_model_renderer else None

    @property
    def pick_pass(self):
        return self.math_model_renderer.pick_pass if self.math_model_renderer else None

    @property
    def load_renderer(self):
        return self.loads

    def init_gl(self):
        required = {
            "axes_shader": self.axes_shader,
            "label_shader": self.label_shader,
        }

        missing = [name for name, shader in required.items() if shader is None]

        if missing:
            raise RuntimeError(f"Missing shaders: {', '.join(missing)}")

        self.global_axis.init_gl()
        self.axes.init_gl()
        self.labels.init_gl()
        
    def set_engine(self, engine):
        self.engine = engine
        self.show = engine.show

    def set_loads_enabled(self, enabled):
        self.loads.enabled = bool(enabled)

    def set_load_scale(self, scale):
        self.loads.profile_scale = float(scale)

    def set_projection(self, projection):
        self._projection = projection

    def _compute_cam_scale(self):
        bounds = [
            item for item in (
                self.scene.bounds if self.scene else None,
                self.math_model.bounds if self.math_model else None,
            ) if item is not None
        ]
        if not bounds:
            return 1.0
        minimum = np.min([item.min for item in bounds], axis=0)
        maximum = np.max([item.max for item in bounds], axis=0)
        return float(np.linalg.norm(maximum - minimum)) or 1.0

    def set_scene_data(self, scene, polygons=None, lines=None, grid_axes=None):
        self.scene = scene

        if self.math_model_renderer is not None and scene is not None:
            lighting = getattr(scene, "lighting", None)
        #     if lighting is not None:
        #         self.math_model_renderer.set_lighting(lighting)

        if polygons is None:
            if self.math_model is not None and hasattr(self.math_model, "polygons"):
                polygons = list(self.math_model.polygons.values())
            else:
                polygons = []

        if lines is None:
            if self.math_model is not None and hasattr(self.math_model, "lines"):
                lines = list(self.math_model.lines.values())
            else:
                lines = []

        self._scene_polygons = list(polygons)
        self._scene_lines = list(lines)

        grid = getattr(scene, "grid", None) if scene is not None else None
        if self.grid.grid is not grid:
            self.grid.set_grid(grid)
        if grid_axes is not None:
            self.grid.set_axes(grid_axes)

        self.refresh_zones(self._scene_polygons)

    def render_scene_visuals(
        self, camera, model, scene, math_model, width, height, show,
        active_wind_vector=None,
    ):
        self.show = show
        self._bind_grid(scene)
        mvp = camera.get_projection_matrix() * camera.get_view_matrix() * model
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        if show.get("grid", False) and self.grid.grid:
            glDepthMask(GL_FALSE)
            self.grid.draw(mvp)
            glDepthMask(GL_TRUE)

        if show.get("wind_vector", False) and active_wind_vector is not None:
            self._draw_wind_vector(mvp, active_wind_vector, scene, math_model)

        if show.get("zones", False):
            self._draw_zones(mvp)

        if show.get("loads", False):
            glDisable(GL_DEPTH_TEST)
            self.loads.render(mvp)
            glEnable(GL_DEPTH_TEST)

        if show.get("local_axes", False):
            self._draw_local_axes(camera, scene, math_model)

        if show.get("global_axis", False):
            self._draw_global_axis(camera, width, height)

        if show.get("labels", False):
            self._draw_labels(camera, scene, math_model, height)

        # Bir sonraki karenin veya interaction pass'in state'ini bozmamak için sıfırla
        glUseProgram(0)
        glDepthMask(GL_TRUE)
        glEnable(GL_DEPTH_TEST)
        glDisable(GL_POLYGON_OFFSET_FILL)
        glDisable(GL_POLYGON_OFFSET_LINE)

    def update_polygons(self, polygons):
        self._update_zones(polygons)

    def update_loads(self, math_model, camera_scale=1.0, scene_size=1.0, unit_system=None, wind_results=None):
        self.loads.update(math_model, camera_scale=camera_scale, scene_size=scene_size)

    def _bind_grid(self, scene):
        g = getattr(scene, "grid", None)
        if self.grid.grid is not g:
            self.grid.set_grid(g)

    def refresh_zones(self, polygons):
        self._update_zones(polygons)

    def _update_zones(self, polygons):
        all_cpe = []
        for pg in polygons:
            if not getattr(pg, "is_visible", True):
                continue
            zone_dict = getattr(pg, "zone_children_by_direction", None) or {}
            direction = getattr(pg, "show_zones_direction", None)
            if direction is None or direction not in zone_dict:
                continue
            for zone in zone_dict.get(direction, []):
                v = self._zone_scalar(zone)
                if v is not None:
                    all_cpe.append(v)

        if not all_cpe:
            self._cleanup_zone_verts()
            self._cleanup_zone_outline()
            return

        cpe_min = min(all_cpe)
        cpe_max = max(all_cpe)
        span = max(abs(cpe_min), abs(cpe_max), 1e-6)
        cpe_lo, cpe_hi = -span, span

        verts = []
        outline = []
        for pg in polygons:
            if not getattr(pg, "is_visible", True):
                continue
            zone_dict = getattr(pg, "zone_children_by_direction", None) or {}
            direction = getattr(pg, "show_zones_direction", None)
            if direction is None or direction not in zone_dict:
                continue
            for zone in zone_dict.get(direction, []):
                coords = zone.get("coords") or []
                if len(coords) < 3:
                    continue
                color = self._zone_color(zone, cpe_lo, cpe_hi)
                for i in range(1, len(coords) - 1):
                    for c in (coords[0], coords[i], coords[i + 1]):
                        verts += [c[0], c[1], c[2], *color[:3]]
                n = len(coords)
                for i in range(n):
                    a = coords[i]
                    b = coords[(i + 1) % n]
                    outline += [a[0], a[1], a[2], b[0], b[1], b[2]]

        if verts:
            self._upload_zone_verts(np.array(verts, np.float32))
        else:
            self._cleanup_zone_verts()

        if outline:
            self._upload_zone_outline(np.array(outline, np.float32))
        else:
            self._cleanup_zone_outline()

    def _zone_scalar(self, zone):
        cpez = zone.get("cpe10_override") or zone.get("cpe10", (0.0, 0.0))
        if isinstance(cpez, (list, tuple)):
            vals = [float(x) for x in cpez if x is not None]
            if not vals:
                return None
            return max(vals, key=abs)
        return float(cpez)

    def _zone_color(self, zone, cpe_lo, cpe_hi):
        v = self._zone_scalar(zone)
        if v is None:
            return (0.5, 0.5, 0.5)
        span = max(abs(cpe_lo), abs(cpe_hi), 1e-6)
        t = 0.5 + 0.5 * (v / span)
        t = max(0.0, min(1.0, t))
        if t < 0.25:
            k = t / 0.25
            return (0.10 + 0.20 * k, 0.40 + 0.50 * k, 0.95)
        if t < 0.5:
            k = (t - 0.25) / 0.25
            return (0.30 - 0.10 * k, 0.90, 0.95 - 0.55 * k)
        if t < 0.75:
            k = (t - 0.5) / 0.25
            return (0.20 + 0.75 * k, 0.90, 0.40 - 0.30 * k)
        k = (t - 0.75) / 0.25
        return (0.95, 0.90 - 0.75 * k, 0.10)

    def _upload_zone_verts(self, verts):
        if self.zone_vao is None:
            self.zone_vao = glGenVertexArrays(1)
            self.zone_vbo = glGenBuffers(1)
        glBindVertexArray(self.zone_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.zone_vbo)
        glBufferData(GL_ARRAY_BUFFER, verts.nbytes, verts, GL_DYNAMIC_DRAW)
        stride = 6 * 4
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))
        glEnableVertexAttribArray(2)
        glVertexAttribPointer(2, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(12))
        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        self.zone_vcount = len(verts) // 6

    def _upload_zone_outline(self, verts):
        if self.zone_outline_vao is None:
            self.zone_outline_vao = glGenVertexArrays(1)
            self.zone_outline_vbo = glGenBuffers(1)
        glBindVertexArray(self.zone_outline_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.zone_outline_vbo)
        glBufferData(GL_ARRAY_BUFFER, verts.nbytes, verts, GL_DYNAMIC_DRAW)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 3 * 4, ctypes.c_void_p(0))
        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        self.zone_outline_vcount = len(verts) // 3

    def _cleanup_zone_verts(self):
        if self.zone_vbo:
            glDeleteBuffers(1, [self.zone_vbo])
            self.zone_vbo = None
        if self.zone_vao:
            glDeleteVertexArrays(1, [self.zone_vao])
            self.zone_vao = None
        self.zone_vcount = 0

    def _cleanup_zone_outline(self):
        if self.zone_outline_vbo:
            glDeleteBuffers(1, [self.zone_outline_vbo])
            self.zone_outline_vbo = None
        if self.zone_outline_vao:
            glDeleteVertexArrays(1, [self.zone_outline_vao])
            self.zone_outline_vao = None
        self.zone_outline_vcount = 0

    def _draw_zones(self, mvp):
        if not (self.show.get("zones", False) and self.zone_vao and self.zone_vcount):
            return
        sh = self.simple_shader or self.standard_shader
        if not sh:
            return
        sh.use()
        for name in ("u_mvp", "mvp", "MVP"):
            loc = sh.get_loc(name)
            if loc != -1:
                glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))
                break
        vc = sh.get_loc("useVertexColor")
        if vc != -1:
            glUniform1i(vc, 1)
        a = sh.get_loc("alpha")
        if a != -1:
            glUniform1f(a, 0.95)

        glEnable(GL_POLYGON_OFFSET_FILL)
        glPolygonOffset(-2.0, -2.0)
        glBindVertexArray(self.zone_vao)
        glDrawArrays(GL_TRIANGLES, 0, self.zone_vcount)
        glBindVertexArray(0)
        glDisable(GL_POLYGON_OFFSET_FILL)

        if self.zone_outline_vao and self.zone_outline_vcount:
            for name in ("u_mvp", "mvp", "MVP"):
                loc = sh.get_loc(name)
                if loc != -1:
                    glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))
                    break
            vc = sh.get_loc("useVertexColor")
            if vc != -1:
                glUniform1i(vc, 0)
            oc = sh.get_loc("objectColor")
            if oc != -1:
                glUniform3f(oc, 0.05, 0.05, 0.05)
            a = sh.get_loc("alpha")
            if a != -1:
                glUniform1f(a, 1.0)
            glEnable(GL_POLYGON_OFFSET_LINE)
            glPolygonOffset(-1.0, -1.0)
            #glLineWidth(1.0)
            glBindVertexArray(self.zone_outline_vao)
            glDrawArrays(GL_LINES, 0, self.zone_outline_vcount)
            glBindVertexArray(0)
            glDisable(GL_POLYGON_OFFSET_LINE)
            vc = sh.get_loc("useVertexColor")
            if vc != -1:
                glUniform1i(vc, 1)
            glUseProgram(0)

    def _draw_global_axis(self, cam, w, h):
        self.global_axis.begin_frame(cam, w, h, projection=self._projection)
        self.global_axis.render()

    def _draw_local_axes(self, cam, scene, math_model):
        if scene is None and math_model is None:
            return

        base = cam.get_projection_matrix() * cam.get_view_matrix()
        cam_scale = self._compute_cam_scale()
        user_scale = float(
            getattr(scene, "show_local_axes_scale", None)
            or getattr(math_model, "show_local_axes_scale", 1.0)
        )
        scale = max(cam_scale * 0.03 * user_scale, 1e-3)
        only_sel = bool(
            getattr(scene, "show_local_axes_for_selected", False)
            or getattr(math_model, "show_local_axes_for_selected", False)
        )

        self.axes_shader.use()
        loc = self.axes_shader.get_loc("u_mvp")

        glDisable(GL_DEPTH_TEST)
        glBindVertexArray(self.axes.vao)

        def _emit(rot: glm.mat3, origin) -> None:
            m = glm.mat4(rot)
            m[3] = glm.vec4(float(origin[0]), float(origin[1]), float(origin[2]), 1.0)
            mvp = base * glm.scale(m, glm.vec3(scale))
            if loc != -1:
                glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))
            glDrawArrays(GL_LINES, 0, 6)
            glDrawArrays(GL_TRIANGLES, 6, 9)

        # 1) Yapısal Elemanlar (MathModel: Frame & Area)
        if math_model is not None:
            for f in math_model.frames.values():
                if not getattr(f, "is_visible", True) or getattr(f, "show_axes_override", None) is False:
                    continue
                if only_sel and not getattr(f, "is_selected", False):
                    continue
                _emit(frame_local_axes(f), centroid(f))

            for a in math_model.areas.values():
                if not getattr(a, "is_visible", True) or getattr(a, "show_axes_override", None) is False:
                    continue
                if only_sel and not getattr(a, "is_selected", False):
                    continue
                if len(getattr(a, "nodes", ())) < 3:
                    continue
                center, u, v, n = get_plane_frame(a)
                _emit(glm.mat3(u, v, n), center)

        # Polygons are owned by MathModel.
        if self._scene_polygons:
            polys = self._scene_polygons
        elif math_model is not None and hasattr(math_model, "polygons"):
            polys = math_model.polygons.values()
        else:
            polys = ()

        for p in polys:
            if not getattr(p, "is_visible", True) or getattr(p, "show_axes_override", None) is False:
                continue
            if only_sel and not getattr(p, "is_selected", False):
                continue
            if hasattr(p, "is_valid") and not p.is_valid():
                continue
            center, u, v, n = get_plane_frame(p)
            _emit(glm.mat3(u, v, n), center)

        glBindVertexArray(0)
        glEnable(GL_DEPTH_TEST)

    def _draw_labels(self, cam, scene, math_model, screen_h):
        if self.show.get("grid_labels", False):
            self._grid_labels(cam)
        if self.show.get("selected_labels", False):
            self._selected_element_labels(cam, scene, math_model, screen_h)

    def _line_label_axes(self, p1, p2, cam_pos, view_mat):
        """
        1B elemanlar için ekran izdüşümü tabanlı (u, v) baz vektörleri üretir:
        - Eleman ekranda uzadıkça lokal 1 eksenine tam hizalanır.
        - Zenit/uçtan bakışta (ekran izdüşümü kısaldığında) billboard'a yumuşak geçiş yapar, kaybolmaz.
        - Sağ-el kuralını ekran düzleminde garanti ettiği için asla ters/aynalı dönmez.
        """
        u_world = np.array(
            [float(p2.x - p1.x), float(p2.y - p1.y), float(p2.z - p1.z)],
            dtype=np.float32,
        )
        length = float(np.linalg.norm(u_world))
        if length < 1e-6:
            u_world = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        else:
            u_world /= length

        cam_right = np.array([view_mat[0][0], view_mat[1][0], view_mat[2][0]], dtype=np.float32)
        cam_up    = np.array([view_mat[0][1], view_mat[1][1], view_mat[2][1]], dtype=np.float32)

        # Lokal 1 ekseninin ekran düzlemindeki (2B) izdüşümü
        ux = float(np.dot(u_world, cam_right))
        uy = float(np.dot(u_world, cam_up))
        proj_len = math.hypot(ux, uy)

        # Zenit / tam uçtan bakış: eleman ekranda nokta gibiyse yatay billboard olarak göster
        if proj_len < 0.22:
            return cam_right, cam_up

        ux /= proj_len
        uy /= proj_len

        # Okunabilirlik kuralı (teknik resim standardı):
        # - Yatay/eğik elemanlarda soldan sağa (ux >= 0)
        # - Düşey elemanlarda aşağıdan yukarıya (uy >= 0)
        if abs(ux) >= abs(uy):
            if ux < 0.0:
                ux, uy = -ux, -uy
        else:
            if uy < 0.0:
                ux, uy = -ux, -uy

        # 2B'de +90 derece saat yönü tersi dik vektör: det([ux, vx; uy, vy]) = +1 (asla aynalanmaz)
        vx, vy = -uy, ux

        # Eğer eğik durumda v ekran aşağısına bakıyorsa, çubuğun üstünde kalması için v'yi yukarı al
        # (sadece yataya yakın açılarda; düşeyde vx = -uy sola bakar ki yazı kolonun sol üstünde dursun)
        u_screen = cam_right * ux + cam_up * uy
        v_screen = cam_right * vx + cam_up * vy
        return u_screen, v_screen

    def _element_label_text(self, el, prefix: str) -> str:
        lbl = getattr(el, "label", "") or ""
        return self._ascii_safe(lbl if lbl else f"{prefix}{el.unique_id}")

    def _selected_element_labels(self, cam, scene, math_model, screen_h):
        cam_pos = (cam.position.x, cam.position.y, cam.position.z)
        view = cam.get_view_matrix()
        proj = cam.get_projection_matrix()
        fov_rad = math.radians(getattr(cam, "fov", 45.0))
        bg_dark = (0.08, 0.10, 0.14, 0.84)

        # 1) 1B ELEMANLAR (Frame, Link, Line) -> Lokal 1 eksenine hizalı, ortasının hemen üstünde
        linear_items = []

        if math_model is not None:
            for f in getattr(math_model, "frames", {}).values():
                if getattr(f, "is_selected", False) and getattr(f, "is_visible", True):
                    c = (
                        (f.node_i.x + f.node_j.x) * 0.5,
                        (f.node_i.y + f.node_j.y) * 0.5,
                        (f.node_i.z + f.node_j.z) * 0.5,
                    )
                    u, v = self._line_label_axes(f.node_i, f.node_j, cam_pos, view)
                    linear_items.append((c, self._element_label_text(f, "F"), (1.0, 1.0, 0.3, 1.0), u, v))

            for lk in getattr(math_model, "links", {}).values():
                if getattr(lk, "is_selected", False) and getattr(lk, "is_visible", True):
                    c = (
                        (lk.node_i.x + lk.node_j.x) * 0.5,
                        (lk.node_i.y + lk.node_j.y) * 0.5,
                        (lk.node_i.z + lk.node_j.z) * 0.5,
                    )
                    u, v = self._line_label_axes(lk.node_i, lk.node_j, cam_pos, view)
                    linear_items.append((c, self._element_label_text(lk, "L"), (0.45, 1.0, 0.65, 1.0), u, v))

        if scene is not None:
            for ln in getattr(scene, "lines", {}).values():
                if not getattr(ln, "is_selected", False) or not getattr(ln, "is_visible", True):
                    continue
                if getattr(ln, "structural_elem", None) is not None:
                    continue
                p1 = getattr(ln, "p1", None) or getattr(ln, "v1", None)
                p2 = getattr(ln, "p2", None) or getattr(ln, "v2", None)
                if p1 is not None and p2 is not None:
                    c = ((p1.x + p2.x) * 0.5, (p1.y + p2.y) * 0.5, (p1.z + p2.z) * 0.5)
                    u, v = self._line_label_axes(p1, p2, cam_pos, view)
                    linear_items.append((c, self._element_label_text(ln, "LN"), (0.85, 0.92, 1.0, 1.0), u, v))

        if linear_items:
            self.labels.begin(
                view=view, proj=proj, cam_pos=cam_pos,
                screen_h=screen_h, fov_y_rad=fov_rad, mode="element",
            )
            for center, text, color, u_axis, v_axis in linear_items:
                dist = math.dist(center, cam_pos)
                wpp = (2.0 * max(dist, 1e-3) * math.tan(fov_rad * 0.5)) / max(1, screen_h)
                lift = v_axis * (7.0 * wpp)  # Eleman çizgisinin 7 px yukarısı
                pos_above = (
                    center[0] + float(lift[0]),
                    center[1] + float(lift[1]),
                    center[2] + float(lift[2]),
                )
                self.labels.add(
                    world_pos=pos_above,
                    text=text,
                    color=color,
                    pixel_size=13.0,
                    anchor="bottom-center",
                    u_axis=u_axis,
                    v_axis=v_axis,
                    bg_color=bg_dark,
                    border_color=(color[0], color[1], color[2], 0.65),
                    padding_px=(5.0, 2.5),
                )
            self.labels.flush(disable_depth=True)

        # 2) 0B / 2B / 3B ELEMANLAR (Node, Point, Area, Polygon, Solid)
        billboard_items = []

        if math_model is not None:
            for nd in getattr(math_model, "nodes", {}).values():
                if getattr(nd, "is_selected", False) and getattr(nd, "is_visible", True):
                    billboard_items.append(
                        ((nd.x, nd.y, nd.z), self._element_label_text(nd, "N"), (0.35, 0.85, 1.0, 1.0), "bottom-center", 9.0)
                    )

            for ar in getattr(math_model, "areas", {}).values():
                if getattr(ar, "is_selected", False) and getattr(ar, "is_visible", True):
                    pts = getattr(ar, "nodes", None) or getattr(ar, "points", ())
                    if pts:
                        cx = sum(p.x for p in pts) / len(pts)
                        cy = sum(p.y for p in pts) / len(pts)
                        cz = sum(p.z for p in pts) / len(pts)
                        billboard_items.append(
                            ((cx, cy, cz), self._element_label_text(ar, "A"), (1.0, 0.72, 0.30, 1.0), "center", 0.0)
                        )

        if scene is not None:
            for pt in getattr(scene, "points", {}).values():
                if not getattr(pt, "is_selected", False) or not getattr(pt, "is_visible", True):
                    continue
                if getattr(pt, "structural_node", None) is not None:
                    continue
                billboard_items.append(
                    ((pt.x, pt.y, pt.z), self._element_label_text(pt, "P"), (0.55, 0.90, 1.0, 1.0), "bottom-center", 9.0)
                )

            for pg in getattr(scene, "polygons", {}).values():
                if not getattr(pg, "is_selected", False) or not getattr(pg, "is_visible", True):
                    continue
                if getattr(pg, "structural_elem", None) is not None:
                    continue
                pts = getattr(pg, "points", None) or getattr(pg, "nodes", ())
                if pts:
                    cx = sum(p.x for p in pts) / len(pts)
                    cy = sum(p.y for p in pts) / len(pts)
                    cz = sum(p.z for p in pts) / len(pts)
                    billboard_items.append(
                        ((cx, cy, cz), self._element_label_text(pg, "PG"), (0.95, 0.55, 0.95, 1.0), "center", 0.0)
                    )

            for sd in getattr(scene, "solids", {}).values():
                if not getattr(sd, "is_selected", False) or not getattr(sd, "is_visible", True):
                    continue
                pts = getattr(sd, "points", ())
                if pts:
                    cx = sum(p.x for p in pts) / len(pts)
                    cy = sum(p.y for p in pts) / len(pts)
                    cz = sum(p.z for p in pts) / len(pts)
                    billboard_items.append(
                        ((cx, cy, cz), self._element_label_text(sd, "S"), (1.0, 0.65, 0.25, 1.0), "center", 0.0)
                    )

        if billboard_items:
            cam_up = np.array([view[0][1], view[1][1], view[2][1]], dtype=np.float32)
            self.labels.begin(
                view=view, proj=proj, cam_pos=cam_pos,
                screen_h=screen_h, fov_y_rad=fov_rad, mode="billboard",
            )
            for center, text, color, anchor, lift_px in billboard_items:
                pos = center
                if lift_px > 0.0:
                    dist = math.dist(center, cam_pos)
                    wpp = (2.0 * max(dist, 1e-3) * math.tan(fov_rad * 0.5)) / max(1, screen_h)
                    off = cam_up * (lift_px * wpp)
                    pos = (center[0] + float(off[0]), center[1] + float(off[1]), center[2] + float(off[2]))
                self.labels.add(
                    world_pos=pos,
                    text=text,
                    color=color,
                    pixel_size=13.0,
                    anchor=anchor,
                    bg_color=bg_dark,
                    border_color=(color[0], color[1], color[2], 0.65),
                    padding_px=(5.0, 2.5),
                )
            self.labels.flush(disable_depth=True)

    def _grid_labels(self, cam):
        dg = self.grid.grid
        if not dg or not dg.show_labels:
            return
        anchors = [a for a in self.grid.get_label_anchors() if a["text"]]
        if not anchors:
            return

        mvp = cam.get_projection_matrix() * cam.get_view_matrix()
        overflow = dg.label_overflow

        self.bubble.begin()
        info = []
        for a in anchors:
            info.append(self.bubble.add(
                anchor=a["anchor"],
                direction=a["direction_world"],
                normal=a["plane_normal"],
                text_width=a["text_world_width"],
                color=(*a["color"][:3], 1.0),
                leader_len=overflow,
            ))
        self.bubble.flush(mvp)

        self.labels.begin(mode="world", mvp=mvp)
        for a, i in zip(anchors, info):
            safe_text = self._ascii_safe(a["text"])
            encoded = safe_text.encode("latin-1", "replace")
            advances = self.labels.lut["advance"][np.frombuffer(encoded, dtype=np.uint8)]
            size_world = a["text_world_width"] * self.font.size / float(advances.sum())
            self.labels.add(
                world_pos=i["center"],
                text=a["text"],
                color=(*a["color"][:3], 1.0),
                size_world=size_world,
                anchor="center",
                u_axis=i["u_axis"],
                v_axis=i["v_axis"],
            )
        self.labels.flush(disable_depth=True)

    def _frame_label_axes(self, frame):
        x = np.asarray(frame.get_axis(), dtype=np.float32)
        ref = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        # Eleman düşeyse global Z yerine global Y kullan
        if abs(np.dot(x, ref)) > 0.99:
            ref = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        y = np.cross(ref, x)
        y /= np.linalg.norm(y)
        return x, y

    def _draw_wind_vector(self, mvp, vec, scene, math_model=None):
        if not vec:
            return
        sh = self.simple_shader or self.standard_shader
        if not sh:
            return

        bounds = [
            item for item in (
                scene.bounds if scene else None,
                math_model.bounds if math_model else None,
            ) if item is not None
        ]
        if not bounds:
            return

        minimum = np.min([item.min for item in bounds], axis=0).astype(np.float32)
        maximum = np.max([item.max for item in bounds], axis=0).astype(np.float32)
        size_xyz = maximum - minimum
        diag = float(np.linalg.norm(size_xyz))

        if diag < 1e-6:
            return

        arrow_len = diag * 0.35

        start = np.array([
            (minimum[0] + maximum[0]) * 0.5,
            (minimum[1] + maximum[1]) * 0.5,
            maximum[2],
        ], dtype=np.float32)

        v_dir = np.array(vec, dtype=np.float32)
        norm = float(np.linalg.norm(v_dir))
        if norm < 1e-6:
            return
        v_dir /= norm

        end = start + v_dir * arrow_len
        head_len = arrow_len * 0.18
        head_width = arrow_len * 0.06
        head_base = end - v_dir * head_len

        up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        if abs(float(np.dot(v_dir, up))) > 0.99:
            up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        right = np.cross(v_dir, up)
        right /= np.linalg.norm(right)
        up_dir = np.cross(right, v_dir)
        up_dir /= np.linalg.norm(up_dir)

        lines = np.array([
            start[0], start[1], start[2], end[0], end[1], end[2],
            end[0], end[1], end[2],
            head_base[0] + right[0] * head_width,
            head_base[1] + right[1] * head_width,
            head_base[2] + right[2] * head_width,
            end[0], end[1], end[2],
            head_base[0] - right[0] * head_width,
            head_base[1] - right[1] * head_width,
            head_base[2] - right[2] * head_width,
            end[0], end[1], end[2],
            head_base[0] + up_dir[0] * head_width,
            head_base[1] + up_dir[1] * head_width,
            head_base[2] + up_dir[2] * head_width,
            end[0], end[1], end[2],
            head_base[0] - up_dir[0] * head_width,
            head_base[1] - up_dir[1] * head_width,
            head_base[2] - up_dir[2] * head_width,
        ], dtype=np.float32)

        sh.use()
        loc = sh.get_loc("mvp")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, glm.value_ptr(mvp))
        vc = sh.get_loc("useVertexColor")
        if vc != -1:
            glUniform1i(vc, 0)
        oc = sh.get_loc("objectColor")
        if oc != -1:
            glUniform3f(oc, 1.0, 0.3, 0.2)
        a = sh.get_loc("alpha")
        if a != -1:
            glUniform1f(a, 1.0)
        #glLineWidth(1.0)

        vao = glGenVertexArrays(1)
        vbo = glGenBuffers(1)
        glBindVertexArray(vao)
        glBindBuffer(GL_ARRAY_BUFFER, vbo)
        glBufferData(GL_ARRAY_BUFFER, lines.nbytes, lines, GL_STREAM_DRAW)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 3 * 4, ctypes.c_void_p(0))
        glDisable(GL_DEPTH_TEST)
        glDrawArrays(GL_LINES, 0, len(lines) // 3)
        glEnable(GL_DEPTH_TEST)
        glBindVertexArray(0)
        glDeleteBuffers(1, [vbo])
        glDeleteVertexArrays(1, [vao])
        #glLineWidth(1.0)
        vc = sh.get_loc("useVertexColor")
        if vc != -1:
            glUniform1i(vc, 1)
        glUseProgram(0)

    @staticmethod
    def _ascii_safe(text: str) -> str:
        return (
            text.replace("²", "^2")
                .replace("³", "^3")
                .replace("·", "*")
                .replace("×", "x")
                .replace("→", "->")
                .replace("←", "<-")
                .replace("±", "+/-")
                .replace("°", "deg")
                .replace("Δ", "Delta")
                .replace("µ", "u")
                .replace("–", "-")
                .replace("—", "-")
        )

    def cleanup(self):
        self._cleanup_zone_verts()
        self._cleanup_zone_outline()
        for r in (self.loads, self.axes, self.bubble, self.labels):
            if hasattr(r, "cleanup"):
                r.cleanup()
