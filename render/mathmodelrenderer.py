# render/mathmodelrenderer.py
from __future__ import annotations

import numpy as np
from OpenGL.GL import *
from pyglm import glm

from render.element_renderer import (
    AreaRenderer,
    FrameRenderer,
    LineRenderer,
    LinkRenderer,
    NodeRenderer,
    PointRenderer,
    PolygonRenderer,
    SolidRenderer,
    _final_color_for,
)
from render.pickpass import PickPass
from render.selection_overlay import SelectionOverlay

from logging_config import CadLogger
logger = CadLogger.get(__name__)


def apply_clip_planes(shader, clip_planes) -> None:
    if shader is None:
        return
    planes = list(clip_planes) if clip_planes else []
    count = min(len(planes), 6)
    shader.use()

    loc_cnt = shader.get_loc("uClipPlaneCount")
    if loc_cnt != -1:
        glUniform1i(loc_cnt, count)

    for i in range(6):
        loc = shader.get_loc(f"uClipPlane{i}")
        if loc == -1:
            continue
        if i < count:
            a, b, c, d = planes[i]
            glUniform4f(loc, float(a), float(b), float(c), float(d))
        else:
            glUniform4f(loc, 0.0, 0.0, 0.0, 1.0)


class MathModelRenderer:
    RENDER_MODES = ("simple", "shaded")

    def __init__(
        self,
        pick_s,
        standard_s,
        simple_s,
        overlay_s,
        axes_s,
        w=1024,
        h=768,
        create_pick_pass=True,
        pick_shaded_s=None,
    ):
        self.pick_s = pick_s
        self.pick_simple_s = pick_s
        self.pick_shaded_s = pick_shaded_s or pick_s
        self.shader = standard_s
        self.standard_shader = standard_s
        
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

        self.point_r = PointRenderer(self.simple_shader or self.standard_shader)
        self.line_r = LineRenderer(self.simple_shader or self.standard_shader)
        self.polygon_r = PolygonRenderer(self.simple_shader or self.standard_shader)
        self.solid_r = SolidRenderer(self.standard_shader)
        self.node_r = NodeRenderer(self.standard_shader)
        self.frame_r = FrameRenderer(self.standard_shader)
        self.area_r = AreaRenderer(self.standard_shader)
        self.link_r = LinkRenderer(self.standard_shader)

        self.pick_pass = PickPass() if create_pick_pass else None
        if self.pick_pass:
            self.pick_pass.set_viewport(w, h)

        self.show: dict[str, bool] = {
            "points": True,
            "lines": True,
            "polygon": True,
            "solid": True,
            "frame": True,
            "node": True,
            "area": True,
            "link": True,
            "restraint": True,
        }
        self.assoc_preview = None

        self.model_mat = glm.mat4(1.0)
        self.w = w
        self.h = h

        self.center = np.zeros(3)
        self.size = 1.0

        self.sel_overlay = SelectionOverlay()
        self.sel_overlay.bind_pairs_provider(self._renderer_element_pairs)

        self._bind_color_func()

    def _renderer_element_pairs(self):
        return (
            (self.point_r, self._render_elements["points"]),
            (self.line_r, self._render_elements["lines"]),
            (self.polygon_r, self._render_elements["polygons"]),
            (self.solid_r, self._render_elements["solids"]),
            (self.frame_r, self._render_elements["frames"]),
            (self.node_r, self._render_elements["nodes"]),
            (self.area_r, self._render_elements["areas"]),
            (self.link_r, self._render_elements["links"]),
        )

    def _bind_color_func(self):
        for r in (
            self.point_r, self.line_r, self.polygon_r, self.solid_r,
            self.frame_r, self.node_r, self.area_r, self.link_r,
        ):
            if r is not None:
                r._color_func = self._get_final_color

    def bind_show(self, show: dict[str, bool] | None) -> None:
        if show:
            self.show = dict(show)

    def _apply_clip_uniforms(self, shader, clip_planes) -> None:
        apply_clip_planes(shader, clip_planes)

    def set_cam(self, c):
        self.camera = c

    def set_math_model(self, math_model):
        self.math_model = math_model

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
        self,
        math_model=None,
        scene=None,
        progress_cb=None,
        *,
        points=None,
        lines=None,
        polygons=None,
        solids=None,
        frames=None,
        nodes=None,
        areas=None,
        links=None,
    ):
        if math_model is None:
            math_model = self.math_model
        if scene is None:
            scene = self.scene
        if math_model is None and scene is None:
            return

        flt = getattr(math_model, "_render_filter", None) if math_model else None

        def _f(primary_obj, fallback_obj, attr_name, prepared):
            if prepared is not None:
                elements = list(prepared)
            elif primary_obj is not None and hasattr(primary_obj, attr_name):
                elements = list(getattr(primary_obj, attr_name).values())
            elif fallback_obj is not None and hasattr(fallback_obj, attr_name):
                elements = list(getattr(fallback_obj, attr_name).values())
            else:
                elements = []
            if flt is None:
                return elements
            return [e for e in elements if e.unique_id in flt]

        points = _f(math_model, scene, "points", points)
        lines = _f(math_model, scene, "lines", lines)
        polygons = _f(math_model, scene, "polygons", polygons)
        solids = _f(math_model, scene, "solids", solids)
        frames = _f(math_model, scene, "frames", frames)
        nodes = _f(math_model, scene, "nodes", nodes)
        areas = _f(math_model, scene, "areas", areas)
        links = _f(math_model, scene, "links", links)

        self._render_elements = {
            "points": points, "lines": lines, "polygons": polygons, "solids": solids,
            "frames": frames, "nodes": nodes, "areas": areas, "links": links,
        }

        if self.pick_pass and hasattr(self.pick_pass, "clear_registry"):
            self.pick_pass.clear_registry()

        self.scene = scene
        self.math_model = math_model

        self.point_r.update(points)
        self.line_r.update(lines)
        self.polygon_r.update(polygons)
        self.solid_r.update(solids)
        self.frame_r.update(frames)
        self.node_r.update(nodes)
        self.area_r.update(areas)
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

        self._update_bounds()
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
        if getattr(self, "sel_overlay", None) is not None:
            self.sel_overlay.mark_dirty()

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

    def render(self, cam, target_fbo=0, force_id_pass=False, clip_planes=None, visible_ids=None):
        if not cam:
            return

        for shader in (
            self.standard_shader,
            self.simple_shader,
            self.pick_simple_s,
            self.pick_shaded_s,
        ):
            self._apply_clip_uniforms(shader, clip_planes)

        for shader in (self.standard_shader, self.simple_shader):
            if shader is None:
                continue
            shader.use()
            loc_vc = shader.get_loc("useVertexColor")
            if loc_vc != -1:
                glUniform1i(loc_vc, 1)
            loc_a = shader.get_loc("alpha")
            if loc_a != -1:
                glUniform1f(loc_a, 1.0)
        glUseProgram(0)

        v = cam.get_view_matrix()
        p = cam.get_projection_matrix()
        mvp = p * v * self.model_mat
        cpos = glm.vec3(cam.position.x, cam.position.y, cam.position.z)

        glEnable(GL_DEPTH_TEST)
        glDepthMask(GL_TRUE)
        glDisable(GL_CULL_FACE)
        glDisable(GL_BLEND)

        mode = 1 if self.render_mode == "shaded" else 0
        for r in (self.frame_r, self.node_r, self.area_r, self.link_r, self.solid_r):
            if r:
                r.render_mode = mode

        cur_fbo = int(glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING))
        if cur_fbo != 0:
            glDrawBuffer(GL_COLOR_ATTACHMENT0)

        if self.render_mode == "shaded":
            self._render_shaded(mvp, cpos, v, p, visible_ids)
        else:
            self._render_simple(mvp, visible_ids)

        if getattr(self, "sel_overlay", None) is not None:
            self.sel_overlay.render(mvp, self.w, self.h)

        if force_id_pass and cur_fbo != 0 and (self.pick_simple_s is not None or self.pick_shaded_s is not None):
            self._render_id_pass(mvp, visible_ids)

        if cur_fbo != 0:
            glDrawBuffer(GL_COLOR_ATTACHMENT0)
        glUseProgram(0)

    def _render_id_pass(self, mvp, visible_ids=None):
        is_shaded = (self.render_mode == "shaded")
        main_pick = self.pick_shaded_s if is_shaded else self.pick_simple_s
        simple_pick = self.pick_simple_s or main_pick
        if main_pick is None and simple_pick is None:
            return

        depth_test = glIsEnabled(GL_DEPTH_TEST)
        blend = glIsEnabled(GL_BLEND)
        depth_mask = bool(glGetBooleanv(GL_DEPTH_WRITEMASK))

        glDrawBuffer(GL_COLOR_ATTACHMENT1)
        glDepthMask(GL_TRUE)
        glClear(GL_DEPTH_BUFFER_BIT)
        glEnable(GL_DEPTH_TEST)
        glDisable(GL_BLEND)

        if main_pick is not None:
            if self.show.get("area", True) and self.area_r:
                self.area_r.render_pick(
                    mvp, main_pick, visible_ids=visible_ids,
                    use_shaded=is_shaded, model=self.model_mat,
                )
            if self.show.get("solid", True) and self.solid_r:
                self.solid_r.render_pick(
                    mvp, main_pick, visible_ids=visible_ids,
                    use_shaded=is_shaded, model=self.model_mat,
                )
            if self.show.get("frame", True) and self.frame_r:
                self.frame_r.render_pick(
                    mvp, main_pick, visible_ids=visible_ids,
                    use_shaded=is_shaded, model=self.model_mat,
                )
            if self.show.get("link", True) and self.link_r:
                self.link_r.render_pick(
                    mvp, main_pick, visible_ids=visible_ids,
                    use_shaded=is_shaded, model=self.model_mat,
                )
            if self.show.get("node", True) and self.node_r:
                self.node_r.render_pick(
                    mvp, main_pick, visible_ids=visible_ids,
                    use_shaded=is_shaded, model=self.model_mat,
                )

        if simple_pick is not None:
            if self.show.get("polygon", True) and self.polygon_r:
                self.polygon_r.render_pick(
                    mvp, simple_pick, visible_ids=visible_ids,
                    use_shaded=False, model=self.model_mat,
                )
            if self.show.get("lines", True) and self.line_r:
                self.line_r.render_pick(
                    mvp, simple_pick, visible_ids=visible_ids,
                    use_shaded=False, model=self.model_mat,
                )
            if self.show.get("points", True) and self.point_r:
                self.point_r.render_pick(
                    mvp, simple_pick, visible_ids=visible_ids,
                    use_shaded=False, model=self.model_mat,
                )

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

    def _render_shaded(self, mvp, cpos, v, p, visible_ids=None):
        glDisable(GL_BLEND)
        self._render_scene_geometry(mvp, shaded=True, visible_ids=visible_ids)
        if self.show.get("area", True) and self.area_r:
            self.area_r.render(mvp, self.model_mat, cpos, v, p, visible_ids=visible_ids)
        if self.show.get("frame", True) and self.frame_r:
            self.frame_r.render(mvp, self.model_mat, cpos, v, p, visible_ids=visible_ids)
        if self.show.get("link", True) and self.link_r:
            self.link_r.render(mvp, self.model_mat, cpos, v, p, visible_ids=visible_ids)
        if self.show.get("node", True) and self.node_r:
            self.node_r.render(mvp, self.model_mat, cpos, v, p, visible_ids=visible_ids)

    def _render_simple(self, mvp, visible_ids=None):
        if not self.simple_shader:
            return
        glDisable(GL_CULL_FACE)
        glEnable(GL_DEPTH_TEST)
        glDisable(GL_BLEND)

        self._render_scene_geometry(mvp, shaded=False, visible_ids=visible_ids)

        if self.show.get("frame", True) and self.frame_r:
            self.frame_r.render_simple(mvp, self.simple_shader, alpha=1.0, visible_ids=visible_ids)

        if self.show.get("link", True) and self.link_r:
            self.link_r.render_simple(mvp, self.simple_shader, alpha=1.0, visible_ids=visible_ids)

        if self.show.get("area", True) and self.area_r:
            glEnable(GL_BLEND)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            glDepthMask(GL_FALSE)
            self.area_r.render_simple(mvp, self.simple_shader, alpha=0.35, visible_ids=visible_ids)
            glDepthMask(GL_TRUE)
            glDisable(GL_BLEND)

        glDisable(GL_DEPTH_TEST)
        if self.show.get("node", True) and self.node_r:
            self.node_r.render_simple(mvp, self.simple_shader, alpha=1.0, visible_ids=visible_ids)
        glEnable(GL_DEPTH_TEST)

    def _render_scene_geometry(self, mvp, shaded: bool, visible_ids=None):
        shader = self.simple_shader or self.standard_shader
        glDisable(GL_BLEND)
        if self.show.get("solid", True) and self.solid_r:
            if shaded:
                self.solid_r.render(mvp, self.model_mat, visible_ids=visible_ids)
            else:
                self.solid_r.render_simple(mvp, shader, alpha=0.9, visible_ids=visible_ids)
        if self.show.get("lines", True) and self.line_r:
            self.line_r.render_simple(mvp, shader, alpha=1.0, visible_ids=visible_ids)
        if self.show.get("polygon", True) and self.polygon_r:
            glEnable(GL_BLEND)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            glDepthMask(GL_FALSE)
            self.polygon_r.render_simple(mvp, shader, alpha=0.45, visible_ids=visible_ids)
            glDepthMask(GL_TRUE)
            glDisable(GL_BLEND)
        if self.show.get("points", True) and self.point_r:
            glDisable(GL_DEPTH_TEST)
            self.point_r.render_simple(mvp, self.simple_shader or shader, alpha=1.0, visible_ids=visible_ids)
            glEnable(GL_DEPTH_TEST)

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
        if getattr(self, "sel_overlay", None) is not None:
            self.sel_overlay.cleanup()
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

    def set_restraint_size(self, size: float) -> bool:
        if self.node_r:
            changed = self.node_r.builder.set_restraint_size(size)
            if changed and self.node_r.elements:
                self.node_r.update(list(self.node_r.elements))
            return changed
        return False