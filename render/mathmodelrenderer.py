# render/mathmodelrenderer.py
from __future__ import annotations

from dataclasses import dataclass
import ctypes
import traceback
import numpy as np
from OpenGL.GL import *
from pyglm import glm

from render.element_renderer import (
    NodeRenderer,
    AreaRenderer,
    FrameRenderer,
    LinkRenderer,
    LineRenderer,
    PolygonRenderer,
    PointRenderer,
    SolidRenderer,
    _final_color_for,
)
from render.gl_utils import mat4_data
from render.light_ubo import LightUBO
from render.lightingsystem import LightingSystem
from render.pickpass import PickPass


from logging_config import CadLogger
logger = CadLogger.get(__name__)

@dataclass
class RenderStats:
    frame: int = 0
    node: int = 0
    area: int = 0
    link: int = 0
    tri: int = 0


class MathModelRenderer:
    RENDER_MODES = ("simple", "shaded")

    def __init__(
        self, pick_s, standard_s, node_s, simple_s, overlay_s, axes_s,
        w=1024, h=768, create_pick_pass=True,
    ):
        self.pick_s = pick_s
        self.standard_shader = standard_s
        self.node_shader = node_s
        self.simple_shader = simple_s
        self.overlay_shader = overlay_s
        self.axes_shader = axes_s

        self.scene = None
        self.math_model = None
        self.camera = None
        self._render_elements = {
            "points": [], "lines": [], "polygons": [], "solids": [],
            "frames": [], "nodes": [], "areas": [], "links": [],
        }
        self.render_mode = "simple"
        self.projection: str = "3d"

        # Yapısal analiz renderer'ları (MathModel)
        self.frame_r = FrameRenderer(self.standard_shader)
        self.area_r = AreaRenderer(self.standard_shader)
        self.link_r = LinkRenderer(self.standard_shader)
        self.node_r = NodeRenderer(self.standard_shader)

        # Saf geometri renderer'ları (Scene)
        self.point_r = PointRenderer(self.node_shader or self.simple_shader)
        self.line_r = LineRenderer(self.simple_shader or self.standard_shader)
        self.polygon_r = PolygonRenderer(self.simple_shader or self.standard_shader)
        self.solid_r = SolidRenderer(self.standard_shader)

        self.pick_pass = PickPass() if create_pick_pass else None
        if self.pick_pass:
            self.pick_pass.set_viewport(w, h)

        self.lighting = LightingSystem()
        self.light_ubo = LightUBO()

        self.show: dict[str, bool] = {}
        self.assoc_preview = None
        self.use_lights = True

        self.model_mat = glm.mat4(1.0)
        self.w = w
        self.h = h

        self.center = np.zeros(3)
        self.size = 1.0
        self._sel_overlay_vao = None
        self._sel_overlay_vbo = None
        self._sel_overlay_vcount = 0
        self._sel_overlay_dirty = True
        self._sel_overlay_color = (1.0, 0.7, 0.2)
        self._sel_overlay_alpha = 1.0

        self._bind_color_func()

    def _bind_color_func(self):
        for r in (self.point_r, self.line_r, self.polygon_r, self.solid_r,
                self.frame_r, self.node_r, self.area_r, self.link_r):
            if r is not None:
                r._color_func = self._get_final_color
                    
    def bind_show(self, show: dict[str, bool]) -> None:
        self.show = show

    def set_cam(self, c):
        self.camera = c

    def set_math_model(self, math_model):
        self.math_model = math_model

    def set_lighting(self, lighting):
        self.lighting = lighting

    def set_node_point_size(self, px: float):
        if self.node_r:
            self.node_r.set_point_size(px)
        if self.point_r:
            self.point_r.set_point_size(px)

    def set_node_size(self, size: float, rebuild: bool = True):
        if not self.node_r:
            return
        changed = self.node_r.set_node_size(size)
        if changed and rebuild and self.math_model:
            nodes = list(self.math_model.nodes.values())
            for n in nodes:
                n.mark_dirty()
            self.node_r.update(nodes)
            self.node_r.update_colors(nodes, self._get_final_color)
            self.node_r.update_simple_colors(nodes, self._get_final_color)

    def resize(self, w, h):
        self.w = w
        self.h = h
        if self.pick_pass:
            self.pick_pass.set_viewport(w, h)

    def update_geo(
        self, math_model=None, scene=None, progress_cb=None, *,
        points=None, lines=None, polygons=None, solids=None,
        frames=None, nodes=None, areas=None, links=None,
    ):  
        if math_model is None:
            math_model = self.math_model
        if scene is None:
            scene = self.scene
        if math_model is None and scene is None:
            return

        flt = getattr(math_model, "_render_filter", None) if math_model else None

        def _f(src_obj, attr_name, prepared):
            if prepared is not None:
                elements = list(prepared)
            elif src_obj is not None and hasattr(src_obj, attr_name):
                elements = list(getattr(src_obj, attr_name).values())
            else:
                elements = []
            if flt is None:
                return elements
            return [e for e in elements if e.unique_id in flt]

        # All drawable elements are owned by MathModel.
        points = _f(math_model, "points", points)
        lines = _f(math_model, "lines", lines)
        polygons = _f(math_model, "polygons", polygons)
        solids = _f(math_model, "solids", solids)
        frames = _f(math_model, "frames", frames)
        nodes = _f(math_model, "nodes", nodes)
        areas = _f(math_model, "areas", areas)
        links = _f(math_model, "links", links)

        self._render_elements = {
            "points": points, "lines": lines, "polygons": polygons, "solids": solids,
            "frames": frames, "nodes": nodes, "areas": areas, "links": links,
        }

        if self.pick_pass and hasattr(self.pick_pass, "clear_registry"):
            logger.debug("[update_geo] pick_pass.clear_registry")
            self.pick_pass.clear_registry()

        self.scene = scene
        self.math_model = math_model

        logger.debug("[update_geo] point_r.update")
        self.point_r.update(points)
        logger.debug("[update_geo] line_r.update")
        self.line_r.update(lines)
        logger.debug("[update_geo] polygon_r.update")
        self.polygon_r.update(polygons)
        logger.debug("[update_geo] solid_r.update")
        self.solid_r.update(solids)
        logger.debug("[update_geo] frame_r.update")
        self.frame_r.update(frames)
        logger.debug("[update_geo] node_r.update")
        self.node_r.update(nodes)
        logger.debug("[update_geo] area_r.update")
        self.area_r.update(areas)
        logger.debug("[update_geo] link_r.update")
        self.link_r.update(links)

        if self.pick_pass:
            for item, r in (
                (points, self.point_r),
                (lines, self.line_r),
                (polygons, self.polygon_r),
                (solids, self.solid_r),
                (frames, self.frame_r),
                (nodes, self.node_r),
                (areas, self.area_r),
                (links, self.link_r),
            ):
                for el in item:
                    el.pick_id = el.unique_id
                    self.pick_pass.register(
                        el.pick_id, getattr(el, "_geometry_source", el), r
                    )

        logger.debug("[update_geo] _update_bounds")
        self._update_bounds()
        logger.debug("[update_geo] update_sel")
        self.update_sel()

    def update_polygons(self, polygons):
        items = list(polygons)
        self._render_elements["polygons"] = items
        if self.polygon_r:
            self.polygon_r.update(items)

    def update_lines(self, lines):
        items = list(lines)
        self._render_elements["lines"] = items
        if self.line_r:
            self.line_r.update(items)

    def update_element_color(self, element):
        if not element:
            return
        el_type = getattr(element, "element_type", type(element).__name__).lower()
        mapping = {
            "point": self.point_r,
            "line": self.line_r,
            "polygon": self.polygon_r,
            "solid": self.solid_r,
            "frame": self.frame_r,
            "node": self.node_r,
            "area": self.area_r,
            "link": self.link_r,
        }
        renderer = mapping.get(el_type)
        if renderer and hasattr(renderer, "update_single_element_color"):
            renderer.update_single_element_color(element, self._get_final_color)
        else:
            self.update_sel()

    def update_sel(self):
        renderers_and_elements = (
            (self.point_r, self._render_elements["points"]),
            (self.line_r, self._render_elements["lines"]),
            (self.polygon_r, self._render_elements["polygons"]),
            (self.solid_r, self._render_elements["solids"]),
            (self.frame_r, self._render_elements["frames"]),
            (self.node_r, self._render_elements["nodes"]),
            (self.area_r, self._render_elements["areas"]),
            (self.link_r, self._render_elements["links"]),
        )
        for _, elements in renderers_and_elements:
            for element in elements:
                source = getattr(element, "_geometry_source", element)
                if source is not element:
                    element.is_selected = getattr(source, "is_selected", False)

        get_color = self._get_final_color
        for renderer, elements in renderers_and_elements:
            if not renderer:
                continue
            if renderer.cbo is not None:
                renderer.update_colors(elements, get_color)
            if renderer.simple_cbo is not None:
                renderer.update_simple_colors(elements, get_color)
        # self.sel_overlay.mark_dirty()

    def _renderer_element_pairs(self):
        return (
            (self.point_r, self._render_elements.get("points", [])),
            (self.line_r, self._render_elements.get("lines", [])),
            (self.polygon_r, self._render_elements.get("polygons", [])),
            (self.solid_r, self._render_elements.get("solids", [])),
            (self.frame_r, self._render_elements.get("frames", [])),
            (self.node_r, self._render_elements.get("nodes", [])),
            (self.area_r, self._render_elements.get("areas", [])),
            (self.link_r, self._render_elements.get("links", [])),
        )

    def _rebuild_selection_overlay(self):
        print("OVERLAY ENTER", self._sel_overlay_dirty, self._sel_overlay_vcount)
        self._sel_overlay_dirty = False
        chunks = []
        for renderer, elements in self._renderer_element_pairs():
            if renderer is None:
                continue
            for e in elements:
                if not getattr(e, "is_selected", False):
                    continue
                v = renderer.build_selection_lines(e)
                if v is None or len(v) == 0:
                    continue
                pts = np.asarray(v, dtype=np.float32).reshape(-1, 3)
                if len(pts) < 2:
                    continue
                box = renderer.elem_to_bounds.get(e.unique_id)
                if box is not None:
                    diag = float(np.linalg.norm(box[1] - box[0]))
                    width = max(diag * 0.01, 1e-3)
                else:
                    width = 0.01
                for i in range(0, len(pts) - 1, 2):
                    quad = self._segment_to_quad(pts[i], pts[i + 1], width)
                    if quad is not None:
                        chunks.append(quad)

        if not chunks:
            self._sel_overlay_vcount = 0
            return

        data = np.concatenate(chunks, axis=0).astype(np.float32)

        if self._sel_overlay_vao is None:
            self._sel_overlay_vao = glGenVertexArrays(1)
            self._sel_overlay_vbo = glGenBuffers(1)
            glBindVertexArray(self._sel_overlay_vao)
            glBindBuffer(GL_ARRAY_BUFFER, self._sel_overlay_vbo)
            glEnableVertexAttribArray(0)
            glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 12, ctypes.c_void_p(0))
            glBindVertexArray(0)
            glBindBuffer(GL_ARRAY_BUFFER, 0)

        glBindBuffer(GL_ARRAY_BUFFER, self._sel_overlay_vbo)
        glBufferData(GL_ARRAY_BUFFER, data.nbytes, data, GL_DYNAMIC_DRAW)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        self._sel_overlay_vcount = len(data)

    @staticmethod
    def _segment_to_quad(p0, p1, width):
        d = p1 - p0
        length = float(np.linalg.norm(d))
        if length < 1e-9:
            return None
        d = d / length
        up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        if abs(float(np.dot(d, up))) > 0.99:
            up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        perp = np.cross(d, up)
        perp = perp / np.linalg.norm(perp) * (width * 0.5)
        return np.array([
            p0 - perp, p0 + perp, p1 + perp,
            p0 - perp, p1 + perp, p1 - perp,
        ], dtype=np.float32)

    def _render_selection_overlay(self, mvp):
        if self._sel_overlay_dirty:
            self._rebuild_selection_overlay()
        if self._sel_overlay_vcount == 0 or self._sel_overlay_vao is None:
            return
        sh = self.simple_shader
        if sh is None:
            return

        sh.use()
        loc = sh.get_loc("mvp")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, mat4_data(mvp))
        loc = sh.get_loc("useVertexColor")
        if loc != -1:
            glUniform1i(loc, 0)
        loc = sh.get_loc("objectColor")
        if loc != -1:
            glUniform3f(loc, *self._sel_overlay_color)
        loc = sh.get_loc("alpha")
        if loc != -1:
            glUniform1f(loc, self._sel_overlay_alpha)

        glDisable(GL_DEPTH_TEST)
        glBindVertexArray(self._sel_overlay_vao)
        glDrawArrays(GL_TRIANGLES, 0, self._sel_overlay_vcount)
        glBindVertexArray(0)
        glEnable(GL_DEPTH_TEST)

    def _get_final_color(self, element):
        preview = self.assoc_preview
        if preview is not None and getattr(preview, "active", False):
            if getattr(element, "element_type", "") == "Frame":
                uid = getattr(element, "unique_id", None)
                if uid in preview.associated:
                    return (0.30, 0.95, 0.30, 1.0)
                if uid in preview.excluded:
                    return (0.95, 0.35, 0.35, 1.0)
                return (0.45, 0.45, 0.45, 0.35)
        return _final_color_for(element)

    def toggle_render_mode(self):
        modes = ["simple", "shaded"]
        idx = modes.index(self.render_mode) if self.render_mode in modes else 0
        self.render_mode = modes[(idx + 1) % len(modes)]
        return self.render_mode

    def _apply_clip_uniforms(self, shader, clip_planes):
        if shader is None:
            return
        planes = list(clip_planes) if clip_planes else []
        count = min(len(planes), 6)
        shader.use()
        shader.set_int("u_clip_active", 1 if count > 0 else 0)
        loc_cnt = shader.get_loc("u_clip_count")
        if loc_cnt != -1:
            glUniform1i(loc_cnt, count)
        loc_arr = shader.get_loc("u_clip_planes[0]")
        if loc_arr != -1 and count > 0:
            data = np.zeros((6, 4), dtype=np.float32)
            for i in range(count):
                data[i] = planes[i]
            glUniform4fv(loc_arr, 6, data)

    def render(self, cam, target_fbo=0, force_id_pass=False, clip_planes=None, visible_ids=None):
        if not cam:
            return

        for shader in (self.standard_shader, self.simple_shader, self.node_shader, self.pick_s):
            self._apply_clip_uniforms(shader, clip_planes)

        v = cam.get_view_matrix()
        p = cam.get_projection_matrix()
        mvp = p * v * self.model_mat
        cpos = glm.vec3(cam.position.x, cam.position.y, cam.position.z)

        if self.use_lights:
            self.light_ubo.update(self.lighting, (cpos.x, cpos.y, cpos.z))

        glEnable(GL_DEPTH_TEST)
        glDepthMask(GL_TRUE)
        glDisable(GL_CULL_FACE)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        # Önceki pass'lerden (presentation / interaction) sızan uniform'ları sıfırla
        for sh in (self.standard_shader, self.simple_shader):
            if sh is None:
                continue
            sh.use()
            loc_vc = sh.get_loc("useVertexColor")
            if loc_vc != -1:
                glUniform1i(loc_vc, 1)
            loc_a = sh.get_loc("alpha")
            if loc_a != -1:
                glUniform1f(loc_a, 1.0)
        glUseProgram(0)
        
        mode = 1 if self.render_mode == "shaded" else 0
        for r in (self.frame_r, self.node_r, self.area_r, self.link_r, self.solid_r):
            if r:
                r.render_mode = mode

        glDrawBuffer(GL_COLOR_ATTACHMENT0)

        if self.render_mode == "shaded":
            self._render_shaded(mvp, cpos, v, p, visible_ids)
        else:
            self._render_simple(mvp, visible_ids)

        
        

        if force_id_pass and self.pick_s is not None:
            self._render_id_pass(mvp, visible_ids)

        glDrawBuffer(GL_COLOR_ATTACHMENT0)

    def _render_shaded(self, mvp, cpos, v, p, visible_ids=None):
        self._render_scene_geometry(mvp, shaded=True, visible_ids=visible_ids)
        if self.show.get("area", False) and self.area_r:
            self.area_r.render(mvp, self.model_mat, cpos, v, p, visible_ids=visible_ids)
        if self.show.get("frame", False) and self.frame_r:
            self.frame_r.render(mvp, self.model_mat, cpos, v, p, visible_ids=visible_ids)
        if self.show.get("link", False) and self.link_r:
            self.link_r.render(mvp, self.model_mat, cpos, v, p, visible_ids=visible_ids)
        if self.show.get("node", False) and self.node_r:
            self.node_r.render(mvp, self.model_mat, cpos, v, p, visible_ids=visible_ids)

    def _render_simple(self, mvp, visible_ids=None):
        if not self.simple_shader:
            return
        glDisable(GL_CULL_FACE)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_DEPTH_TEST)

        self._render_scene_geometry(mvp, shaded=False, visible_ids=visible_ids)

        if self.show.get("frame", False) and self.frame_r:
            self.frame_r.render_simple(mvp, self.simple_shader, alpha=1.0, visible_ids=visible_ids)

        if self.show.get("area", False) and self.area_r:
            glDepthMask(GL_FALSE)
            self.area_r.render_simple(mvp, self.simple_shader, alpha=0.35, visible_ids=visible_ids)
            glDepthMask(GL_TRUE)

        if self.show.get("link", False) and self.link_r:
            self.link_r.render_simple(mvp, self.simple_shader, alpha=1.0, visible_ids=visible_ids)

        glDisable(GL_DEPTH_TEST)
        if self.show.get("node", False) and self.node_r:
            self.node_r.render_simple(mvp, self.node_shader, alpha=1.0, visible_ids=visible_ids)
            
            # if self.show.get("restraint", False):
            #     self.node_r.render_simple_restraint_lines(mvp, self.simple_shader, alpha=1.0)
        glEnable(GL_DEPTH_TEST)

    def _render_scene_geometry(self, mvp, shaded: bool, visible_ids=None):
        shader = self.simple_shader or self.standard_shader
        if self.show.get("polygon", True) and self.polygon_r:
            glDepthMask(GL_FALSE)
            self.polygon_r.render_simple(mvp, shader, alpha=0.45, visible_ids=visible_ids)
            glDepthMask(GL_TRUE)
        if self.show.get("solid", True) and self.solid_r:
            if shaded:
                self.solid_r.render(mvp, self.model_mat, visible_ids=visible_ids)
            else:
                self.solid_r.render_simple(mvp, shader, alpha=0.9, visible_ids=visible_ids)
        if self.show.get("lines", True) and self.line_r:
            self.line_r.render_simple(mvp, shader, alpha=1.0, visible_ids=visible_ids)
        if self.show.get("points", True) and self.point_r:
            glDisable(GL_DEPTH_TEST)
            self.point_r.render_simple(mvp, self.node_shader or shader, alpha=1.0, visible_ids=visible_ids)
            glEnable(GL_DEPTH_TEST)

    def _render_id_pass(self, mvp, visible_ids=None):
        pick_s = self.pick_s
        if pick_s is None:
            return

        depth_test = glIsEnabled(GL_DEPTH_TEST)
        blend = glIsEnabled(GL_BLEND)
        depth_mask = bool(glGetBooleanv(GL_DEPTH_WRITEMASK))

        glDrawBuffer(GL_COLOR_ATTACHMENT1)
        glDepthMask(GL_TRUE)
        glClear(GL_DEPTH_BUFFER_BIT)
        glEnable(GL_DEPTH_TEST)
        glDisable(GL_BLEND)

        pick_s.use()
        loc = pick_s.get_loc("mvp")
        if loc != -1:
            glUniformMatrix4fv(loc, 1, GL_FALSE, mat4_data(mvp))

        if self.show.get("area", False) and self.area_r:
            self.area_r.render_pick(mvp, pick_s, visible_ids=visible_ids)
        if self.show.get("solid", True) and self.solid_r:
            self.solid_r.render_pick(mvp, pick_s, visible_ids=visible_ids)
        if self.show.get("frame", False) and self.frame_r:
            self.frame_r.render_pick(mvp, pick_s, visible_ids=visible_ids)
        if self.show.get("link", False) and self.link_r:
            self.link_r.render_pick(mvp, pick_s, visible_ids=visible_ids)
        if self.show.get("polygon", True) and self.polygon_r:
            self.polygon_r.render_pick(mvp, pick_s, visible_ids=visible_ids)
        if self.show.get("lines", True) and self.line_r:
            self.line_r.render_pick(mvp, pick_s, visible_ids=visible_ids)
        if self.show.get("node", False) and self.node_r:
            self.node_r.render_pick(mvp, pick_s, visible_ids=visible_ids)
        if self.show.get("points", True) and self.point_r:
            self.point_r.render_pick(mvp, pick_s, visible_ids=visible_ids)

        glDepthMask(GL_TRUE if depth_mask else GL_FALSE)
        if depth_test:
            glEnable(GL_DEPTH_TEST)
        else:
            glDisable(GL_DEPTH_TEST)
        if blend:
            glEnable(GL_BLEND)
        else:
            glDisable(GL_BLEND)
        glDrawBuffer(GL_COLOR_ATTACHMENT0)

    def get_bounds(self):
        return self.center, self.size

    def get_element_from_id(self, pick_id):
        return self.pick_pass.get_element(pick_id) if self.pick_pass else None

    def update_dirty(self):
        for renderer in (
            self.point_r, self.line_r, self.polygon_r, self.solid_r,
            self.frame_r, self.node_r, self.area_r, self.link_r,
        ):
            if renderer:
                renderer.update_dirty()

    def _update_bounds(self):
        bounds_list = [
            b for b in (
                self.scene.bounds if self.scene else None,
                self.math_model.bounds if self.math_model else None,
            ) if b is not None
        ]
        if not bounds_list:
            self.center = np.zeros(3)
            self.size = 1.0
            return
        mins = np.vstack([b.min for b in bounds_list])
        maxs = np.vstack([b.max for b in bounds_list])
        lo = np.min(mins, axis=0)
        hi = np.max(maxs, axis=0)
        self.center = (lo + hi) * 0.5
        self.size = float(np.linalg.norm(hi - lo)) or 1.0

    def cleanup(self):
        # self.sel_overlay.cleanup()
        if self._sel_overlay_vbo and glIsBuffer(self._sel_overlay_vbo):
            glDeleteBuffers(1, [int(self._sel_overlay_vbo)])
        if self._sel_overlay_vao and glIsVertexArray(self._sel_overlay_vao):
            glDeleteVertexArrays(1, [int(self._sel_overlay_vao)])
        self._sel_overlay_vao = self._sel_overlay_vbo = None
        self._sel_overlay_vcount = 0
        
        for r in (
            self.point_r, self.line_r, self.polygon_r, self.solid_r,
            self.frame_r, self.node_r, self.area_r, self.link_r,
            self.pick_pass,
        ):
            if r and hasattr(r, "cleanup"):
                r.cleanup()

    def set_render_mode(self, mode: str):
        if mode not in self.RENDER_MODES:
            raise ValueError(f"Geçersiz render modu: {mode}")
        self.render_mode = mode

    def get_render_mode(self) -> str:
        return self.render_mode

    def set_assoc_preview(self, preview):
        self.assoc_preview = preview
        frames = self._render_elements.get("frames") or []
        if self.frame_r and frames:
            self.frame_r.update_colors(frames, self._get_final_color)
            if self.frame_r.simple_vao is not None:
                self.frame_r.update_simple_colors(frames, self._get_final_color)

    def set_show(self, key: str, value: bool):
        self.show[key] = bool(value)

    def get_show(self) -> dict:
        return dict(self.show)

    def set_use_lights(self, enabled: bool):
        self.use_lights = bool(enabled)

    def set_restraint_size(self, size: float) -> bool:
        if self.node_r:
            changed = self.node_r.builder.set_restraint_size(size)
            if changed and self.node_r.elements:
                self.node_r.update(list(self.node_r.elements))
            return changed
        return False