# core/engine.py
from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING, Callable

import numpy as np
from OpenGL.GL import (
    GL_COLOR_ATTACHMENT0,
    GL_FRAMEBUFFER,
    GL_VERSION,
    glBindFramebuffer,
    glDrawBuffer,
    glGetString,
    glViewport,
)
from pyglm import glm

import app.commands as cmd
from app.commands.edit_controller import EditController
from core.camera import Camera
from core.camera_controller import CameraController
from core.input_manager import InputManager
from core.marquee_selector import MarqueeSelector
from core.mrt import MRTFramebuffer
from core.selection_manager import SelectionManager
from core.selection_policy import SelectionPolicy
from domain.bounds import Bounds3D
from geometry.geometry_processor import GeometryProcessor
from render.interactionrenderer import InteractionRenderer
from render.mathmodelrenderer import MathModelRenderer
from render.scenerenderer import SceneRenderer
from render.shaderprogram import ShaderProgram
from render.snapsquare import SnapSquareRenderer
from tools.viewport_creation_tool import ViewportCreationTool
from logging_config import CadLogger
logger = CadLogger.get(__name__)

if TYPE_CHECKING:
    from domain.project import Project
    from viewport.viewport import Viewport


SHADER_DIR = Path(__file__).resolve().parent.parent / "render" / "shaders"
SHADER_NAMES = ("standard", "simple", "2d_overlay", "preview", "grid", "axes", "label")

_DEFAULT_SHOW: dict[str, bool] = {
    "scene": True,
    "grid": True,
    "points": True,
    "lines": True,
    "polygon": True,
    "solid": True,
    "area": True,
    "frame": True,
    "link": True,
    "node": True,
    "restraint": True,
    "interaction": True,
    "snap": True,
    "tool_preview": True,
    "presentation_any": True,
    "loads": True,
    "zones": False,
    "wind_vector": True,
    "labels": True,
    "grid_labels": False,
    "selected_labels": True,
    "global_axis": True,
    "local_axes": False,
}

_INV_CACHE: dict[tuple, glm.mat4] = {}
_MAX_INV_CACHE = 32


def _inv_pv(camera: Camera, width: int, height: int) -> glm.mat4:
    v = camera.get_view_matrix()
    p = camera.get_projection_matrix()
    key = (
        id(camera),
        width,
        height,
        float(v[0][0]), float(v[1][1]), float(v[2][2]),
        float(v[3][0]), float(v[3][1]), float(v[3][2]),
        float(p[0][0]), float(p[1][1]), float(p[2][2]), float(p[3][2]),
    )
    cached = _INV_CACHE.get(key)
    if cached is not None:
        return cached
    inv = glm.inverse(p * v)
    if len(_INV_CACHE) >= _MAX_INV_CACHE:
        _INV_CACHE.clear()
    _INV_CACHE[key] = inv
    return inv


def screen_ray(
    camera: Camera, x: float, y: float, width: int, height: int
) -> tuple[np.ndarray, np.ndarray] | None:
    if camera is None or width <= 0 or height <= 0:
        return None
    nx = 2.0 * x / width - 1.0
    ny = 1.0 - 2.0 * y / height
    inv = _inv_pv(camera, width, height)
    near = inv * glm.vec4(nx, ny, -1.0, 1.0)
    far = inv * glm.vec4(nx, ny, 1.0, 1.0)
    if abs(near.w) < 1e-12 or abs(far.w) < 1e-12:
        return None
    n3 = glm.vec3(near) / near.w
    f3 = glm.vec3(far) / far.w
    direction = f3 - n3
    length = float(glm.length(direction))
    if length < 1e-12:
        return None
    d = direction / length
    return (
        np.array([float(n3.x), float(n3.y), float(n3.z)], dtype=float),
        np.array([float(d.x), float(d.y), float(d.z)], dtype=float),
    )


def screen_to_world(
    camera: Camera, x: float, y: float, width: int, height: int, working_plane=None
):
    ray = screen_ray(camera, x, y, width, height)
    if ray is None:
        return None
    origin, direction = ray

    if working_plane is not None:
        n = np.asarray(working_plane.normal, dtype=float)
        o = np.asarray(working_plane.origin, dtype=float)
        denom = float(np.dot(n, direction))
        if abs(denom) < 1e-12:
            return None
        t = float(np.dot(n, o - origin)) / denom
        if t < 0.0:
            return None
        pt = origin + t * direction
        return glm.vec3(float(pt[0]), float(pt[1]), float(pt[2]))

    if abs(direction[2]) <= 1e-12:
        return None
    t = -origin[2] / direction[2]
    if t < 0.0:
        return None
    pt = origin + t * direction
    return glm.vec3(float(pt[0]), float(pt[1]), float(pt[2]))


class GLContext:
    def __init__(self, width: int, height: int, shader_dir: Path | None = None) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.shader_dir = Path(shader_dir) if shader_dir else SHADER_DIR
        self.shaders: dict[str, ShaderProgram | None] = {}
        self._initialized = False

    def init(self) -> None:
        if self._initialized:
            return
        logger.info("GL_VERSION: %s", glGetString(GL_VERSION))
        for name in SHADER_NAMES:
            vert = self.shader_dir / f"{name}.vert"
            frag = self.shader_dir / f"{name}.frag"
            try:
                self.shaders[name] = ShaderProgram(name, str(vert), str(frag))
            except Exception:
                logger.exception("Shader yükleme hatası: %s", name)
                self.shaders[name] = None

        pick_frag = str(self.shader_dir / "pick.frag")
        for pick_name, vert_name in (
            ("pick_simple", "simple.vert"),
            ("pick_shaded", "standard.vert"),
        ):
            try:
                self.shaders[pick_name] = ShaderProgram(
                    pick_name, str(self.shader_dir / vert_name), pick_frag
                )
            except Exception:
                logger.exception("Pick shader yükleme hatası: %s", pick_name)
                self.shaders[pick_name] = None

        self.shaders["pick"] = self.shaders.get("pick_simple")
        self._initialized = True

    def resize(self, width: int, height: int) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))

    def get(self, name: str) -> ShaderProgram | None:
        return self.shaders.get(name)


class CameraRig:
    def __init__(self, width: int, height: int) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.cam = Camera()
        self.cam.set_aspect(self.width, self.height)
        self.cam.pitch = 30.0
        self.cam.yaw = -45.0
        self.cam.distance = 50.0
        self.cam._update_position()

    def resize(self, width: int, height: int) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.cam.set_aspect(self.width, self.height)

    def fit_view(self, bounds: Bounds3D | None) -> None:
        if bounds is not None:
            self.cam.update_bounds(bounds.center, bounds.size)
        else:
            self.cam.update_bounds((0.0, 0.0, 0.0), 10000.0)
        self.cam.focus_on_model()

    def zoom_extents(self, bounds: Bounds3D | None) -> None:
        self.fit_view(bounds)


class HoverSystem:
    THROTTLE = 0.05
    RETRY_ONCE = True

    def __init__(self, pick_pass, command_queue, resolve_element=None) -> None:
        self.pick_pass = pick_pass
        self.command_queue = command_queue
        self._resolve_element = resolve_element
        self.element_id: int = 0
        self.element = None
        self.pointer: tuple[str, int, int] | None = None
        self.listeners_present: bool = True
        self._pending = False
        self._last_x = -1
        self._last_y = -1
        self._last_time = 0.0
        self._hover_retry = False

    def set_resolver(self, resolve_element) -> None:
        self._resolve_element = resolve_element

    def set_pick_pass(self, pick_pass) -> None:
        self.pick_pass = pick_pass

    def invalidate(self) -> None:
        self.element_id = 0
        self.element = None

    def clear(self) -> None:
        self.element_id = 0
        self.element = None
        self._last_x = -1
        self._last_y = -1

    def set_pointer(self, viewport_name: str, x: int, y: int) -> None:
        self.pointer = (viewport_name, int(x), int(y))

    def start_pick(self, x: float, y: float, viewport: Viewport | None = None) -> None:
        if self.pick_pass is None:
            return
        now = time.time()
        if (now - self._last_time) < self.THROTTLE:
            return
        if (x, y) == (self._last_x, self._last_y):
            return
        if viewport is not None:
            ok = self.pick_pass.pick_async(
                int(x),
                int(y),
                source_fbo=viewport.fbo.fbo,
                viewport_size=(viewport.width, viewport.height),
            )
        else:
            ok = self.pick_pass.pick_async(x, y)
        if ok:
            self._last_x = x
            self._last_y = y
            self._last_time = now
            self._pending = True

    def check_pick_result(self) -> bool:
        if not self._pending:
            return False
        pick_id, _, _ = self.pick_pass.check_pick()
        if pick_id is None:
            if not getattr(self.pick_pass, "pending_pick", False):
                self._pending = False
            return False
        self._pending = False

        if pick_id == 0 and self.RETRY_ONCE and not self._hover_retry:
            self._hover_retry = True
            self._last_x = -1
            self._last_y = -1
            return False

        was_retry = self._hover_retry
        self._hover_retry = False
        self._update_hover(int(pick_id), force=was_retry)
        return True

    def _update_hover(self, pick_id: int, force: bool = False) -> None:
        if not force and pick_id == self.element_id:
            return
        old = self.element_id
        self.element_id = pick_id
        self.element = (
            self._resolve_element(pick_id)
            if (pick_id and self._resolve_element)
            else None
        )
        if (force or old != pick_id) and self.command_queue and self.listeners_present:
            self.command_queue.put(cmd.HoverChanged(pick_id))


class ToolsRegistry:
    def __init__(self, engine: Engine, sel_mgr: SelectionManager | None = None) -> None:
        self.engine = engine
        self.sel_policy = None
        self.sel_mgr = sel_mgr
        self.marquee = None
        self.edit = None
        self.draw_mgr = None
        self.viewport_create_tool = None
        self.snap = None

        self._factory_sel_policy: Callable = SelectionPolicy
        self._factory_sel_mgr: Callable = SelectionManager
        self._factory_marquee: Callable = MarqueeSelector
        self._factory_edit: Callable = EditController
        self._factory_viewport_create_tool: Callable = ViewportCreationTool
        self._factory_snap: Callable = SnapSquareRenderer

    def build(self) -> None:
        eng = self.engine
        self.sel_policy = self._factory_sel_policy(eng.input)
        if self.sel_mgr is None:
            self.sel_mgr = self._factory_sel_mgr()
        self.marquee = self._factory_marquee(eng, self.sel_mgr, self.sel_policy)
        self.edit = self._factory_edit(eng)
        self.viewport_create_tool = self._factory_viewport_create_tool(eng)
        eng.input.register(self.viewport_create_tool)
        if self.draw_mgr is not None:
            eng.input.register(self.draw_mgr)
        self.snap = self._factory_snap()

    def tick(self) -> None:
        pass


class RendererPipeline:
    def __init__(self, width: int, height: int, shaders: dict) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.shaders = shaders
        self.mrt = MRTFramebuffer(self.width, self.height)

        self.scene = None
        self.math_model = None

        self.renderer = None
        self.presentation = None
        self.interaction = None
        self.pick_pass = None

        self._build()

    def _build(self) -> None:
        s = self.shaders
        mmr = MathModelRenderer(
            pick_s=s.get("pick_simple"),
            pick_shaded_s=s.get("pick_shaded"),
            standard_s=s["standard"],
            
            simple_s=s["simple"],
            overlay_s=s["2d_overlay"],
            axes_s=s["axes"],
            w=self.width,
            h=self.height,
        )
        self.renderer = SceneRenderer(
            standard_shader=s["standard"],
            axes_shader=s["axes"],
            overlay_shader=s["2d_overlay"],
            simple_shader=s["simple"],
            grid_shader=s["grid"],
            label_shader=s.get("label"),
            math_model_renderer=mmr,
        )
        self.renderer.init_gl()
        self.pick_pass = self.renderer.pick_pass
        self.pick_pass.set_main_fbo(self.mrt.fbo)
        self.presentation = self.renderer.presentation_renderer
        self.interaction = InteractionRenderer(overlay_shader=s["2d_overlay"])

    def resize(self, width: int, height: int) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.mrt.resize(self.width, self.height)
        self.renderer.resize(self.width, self.height)
        self.pick_pass.set_viewport(self.width, self.height)
        self.pick_pass.set_main_fbo(self.mrt.fbo)

    def update_geo(self, project: Project | None) -> None:
        if project is None:
            return
        self.scene = project.scene
        self.math_model = project.math_model
        if self.presentation is None:
            return
        geo = GeometryProcessor.process(project.scene, None, project.math_model)
        self.renderer.update_geo(
            project.math_model,
            project.scene,
            points=geo.points,
            lines=geo.lines,
            polygons=geo.polygons,
            solids=geo.solids,
            grid_axes=geo.grid_axes,
            frames=geo.frames,
            nodes=geo.nodes,
            areas=geo.areas,
            links=geo.links,
        )
        cam_scale = (
            self.renderer._compute_cam_scale()
            if hasattr(self.renderer, "_compute_cam_scale")
            else 1.0
        )
        self.presentation.update_loads(
            project.math_model,
            camera_scale=cam_scale,
            scene_size=getattr(self.renderer, "size", 1.0),
            unit_system=project.unit_system,
            wind_results=project.loads.wind_results,
        )

    def render(
        self,
        vp: Viewport,
        camera_rig: CameraRig,
        engine=None,
        pointer=None,
        draw_interaction: bool = True,
    ) -> None:
        if not self.renderer or not self.mrt:
            return

        self.mrt.bind()
        self.mrt.clear()
        glViewport(0, 0, vp.width, vp.height)
        glDrawBuffer(GL_COLOR_ATTACHMENT0)

        self.renderer.render(
            vp.camera,
            vp.fbo.fbo,
            force_id_pass=True,
            viewport_name=vp.name,
            ucs=vp.ucs,
            clip_planes=vp.clip_planes_4d(),
            visible_ids=vp.visible_ids,
            viewport_size=(vp.width, vp.height),
        )

        self.mrt.blit_to(
            vp.fbo.fbo,
            target_w=vp.width,
            target_h=vp.height,
            copy_id=True,
            source_w=vp.width,
            source_h=vp.height,
        )

        if draw_interaction and self.interaction is not None and engine is not None:
            glBindFramebuffer(GL_FRAMEBUFFER, vp.fbo.fbo)
            glViewport(0, 0, vp.width, vp.height)
            self.interaction.render(
                engine,
                vp.width,
                vp.height,
                camera=vp.camera,
                viewport_name=vp.name,
                mouse_pos=pointer,
                ucs=vp.ucs,
                visible_ids=vp.visible_ids,
            )

        glBindFramebuffer(GL_FRAMEBUFFER, 0)

    def get_element_by_id(self, pick_id: int):
        return self.renderer.get_element_from_id(pick_id) if self.renderer else None

    def iter_render_elements(self):
        mmr = self.math_model_renderer
        if mmr is None:
            return
        for elems in mmr._render_elements.values():
            yield from elems

    @property
    def math_model_renderer(self):
        return getattr(self.renderer, "math_model_renderer", None) if self.renderer else None

    @property
    def grid(self):
        return self.presentation.grid if self.presentation else None

    def fit_view_bounds(self) -> Bounds3D | None:
        bounds_list = [
            b
            for b in (
                self.scene.bounds if self.scene else None,
                self.math_model.bounds if self.math_model else None,
            )
            if b is not None
        ]
        if not bounds_list:
            return None
        mins = np.vstack([b.min for b in bounds_list])
        maxs = np.vstack([b.max for b in bounds_list])
        return Bounds3D(min=np.min(mins, axis=0), max=np.max(maxs, axis=0))

    def cleanup(self) -> None:
        if self.renderer:
            self.renderer.cleanup()
        if self.interaction and hasattr(self.interaction, "cleanup"):
            self.interaction.cleanup()
        if self.mrt:
            self.mrt.cleanup()


class Engine:
    def __init__(self, width: int, height: int, command_queue) -> None:
        self.w = max(1, int(width))
        self.h = max(1, int(height))
        self.command_queue = command_queue

        self.gl = None
        self.is_headless = False
        self.camera_rig = CameraRig(self.w, self.h)
        self.input = InputManager()
        self.camera_ctrl = None
        self.pipeline: RendererPipeline | None = None
        self.hover: HoverSystem | None = None
        self.tools: ToolsRegistry | None = None

        self.show: dict[str, bool] = dict(_DEFAULT_SHOW)
        self.hover_visual_enabled = True
        self.active_wind_vector = None
        self.viewport_manager = None
        self._external_sel_mgr: SelectionManager | None = None
    
    def init_gl(self) -> None:
        if self.gl is not None:
            return

        self.gl = GLContext(self.w, self.h)
        self.gl.init()

        self.pipeline = RendererPipeline(self.w, self.h, self.gl.shaders)

        self.tools = ToolsRegistry(self, sel_mgr=self._external_sel_mgr)
        self.tools.build()

        if self.tools.sel_mgr is not None and self.pipeline.renderer is not None:
            self.tools.sel_mgr.subscribe(
                lambda _items: self.pipeline.renderer.update_sel()
            )

        if self.pipeline.renderer is not None:
            self.pipeline.renderer.set_engine(self)

        self.hover = HoverSystem(
            self.pipeline.pick_pass,
            self.command_queue,
            resolve_element=self._find_element,
        )

        self.camera_ctrl = CameraController(self)
        self.input.set_fallback(self.camera_ctrl)


    def init_headless(self) -> None:
        self.is_headless = True

        self.tools = ToolsRegistry(self, sel_mgr=self._external_sel_mgr)
        self.tools.build()

        self.hover = None
        self.pipeline = None
        self.camera_ctrl = None

    def resize(self, w: int, h: int) -> None:
        self.w = max(1, int(w))
        self.h = max(1, int(h))
        self.camera_rig.resize(self.w, self.h)
        if self.pipeline is not None:
            self.pipeline.resize(self.w, self.h)

    def update_geo(self, project: Project | None = None) -> None:
        if project is not None and self.pipeline is not None:
            self.pipeline.update_geo(project)

    def render_viewport(self, vp: Viewport) -> None:
        pipe = self.pipeline
        if pipe is None:
            return

        if pipe.math_model is not None or pipe.scene is not None:
            try:
                vp.rebuild_visible_ids(pipe.math_model, pipe.scene)
            except TypeError:
                if pipe.math_model is not None:
                    vp.rebuild_visible_ids(pipe.math_model)

        renderer = getattr(pipe, "renderer", None)
        mm_renderer = getattr(renderer, "math_model_renderer", None)

        prev_show = dict(self.show)
        prev_mode = getattr(mm_renderer, "render_mode", None) if mm_renderer is not None else None
        prev_proj_r = getattr(renderer, "projection", None) if renderer is not None else None
        prev_proj_m = getattr(mm_renderer, "projection", None) if mm_renderer is not None else None

        try:
            self.show.update(vp.effective_show(prev_show))

            if vp.render_mode and mm_renderer is not None:
                if hasattr(mm_renderer, "set_render_mode"):
                    mm_renderer.set_render_mode(vp.render_mode)
                else:
                    mm_renderer.render_mode = vp.render_mode

            proj_tag = "plane_2d" if getattr(vp, "is_2d", False) else "3d"
            if renderer is not None and hasattr(renderer, "projection"):
                renderer.projection = proj_tag
            if mm_renderer is not None and hasattr(mm_renderer, "projection"):
                mm_renderer.projection = proj_tag

            clip_planes = vp.clip_planes_4d() if hasattr(vp, "clip_planes_4d") else []

            pointer = None
            hov = self.hover
            if hov is not None and hov.pointer is not None and hov.pointer[0] == vp.name:
                pointer = hov.pointer[1:]
            elif self.input is not None:
                mp = self.input.state.mouse_pos
                pointer = (int(mp.x), int(mp.y))

            pipe.render(
                vp,
                self.camera_rig,
                engine=self,
                pointer=pointer,
                draw_interaction=bool(self.show.get("interaction", True)),
            )
        finally:
            self.show = prev_show
            if mm_renderer is not None and prev_mode is not None:
                if hasattr(mm_renderer, "set_render_mode"):
                    mm_renderer.set_render_mode(prev_mode)
                else:
                    mm_renderer.render_mode = prev_mode
            if renderer is not None and prev_proj_r is not None:
                renderer.projection = prev_proj_r
            if mm_renderer is not None and prev_proj_m is not None:
                mm_renderer.projection = prev_proj_m

    def tick(self) -> None:
        if self.hover is not None and self.hover._pending:
            self.hover.check_pick_result()
        if self.tools is not None:
            self.tools.tick()

    def fit_view(self) -> None:
        bounds = self.pipeline.fit_view_bounds() if self.pipeline else None
        self.camera_rig.fit_view(bounds)

    def zoom_extents(self) -> None:
        pipe = self.pipeline
        if pipe:
            if pipe.scene:
                pipe.scene.refresh_bounds()
            if pipe.math_model:
                pipe.math_model.refresh_bounds()
        self.fit_view()

    def set_viewport_pointer(self, viewport, x: int, y: int) -> None:
        if self.hover is not None:
            self.hover.set_pointer(viewport.name, x, y)

    def clear_hover(self) -> None:
        if self.hover is not None:
            self.hover.clear()

    def handle_pick_from_hover(self, ctrl: bool = False) -> None:
        sel = self.sel_mgr
        if sel is None:
            return
        element = self.hover_element
        if element is not None:
            sel.select(element, additive=ctrl)
        elif not ctrl:
            sel.clear()

    def start_hover_pick(self, x: int, y: int) -> None:
        if self.hover is not None:
            self.hover.start_pick(x, y)

    def start_viewport_hover_pick(self, viewport, x: int, y: int) -> None:
        if self.hover is not None:
            self.hover.set_pointer(viewport.name, x, y)
            self.hover.start_pick(x, y, viewport=viewport)

    def check_pick_result(self) -> bool:
        return self.hover.check_pick_result() if self.hover is not None else False

    def _find_element(self, pick_id: int):
        return self.pipeline.get_element_by_id(pick_id) if self.pipeline else None

    def _active_viewport(self):
        vm = self.viewport_manager
        return vm.active if vm is not None else None

    def screen_ray(self, x: float, y: float):
        return screen_ray(self.cam, x, y, self.w, self.h)

    def screen_to_world(self, x: float, y: float, vp=None):
        target_vp = vp or self._active_viewport()
        cam = target_vp.camera if target_vp is not None else self.cam
        w = target_vp.width if target_vp is not None else self.w
        h = target_vp.height if target_vp is not None else self.h
        ucs = getattr(target_vp, "ucs", None) if target_vp is not None else None
        return screen_to_world(cam, x, y, w, h, ucs)

    def update_world_pos(self, x: float, y: float, vp=None) -> None:
        inp = self.input
        if inp is None:
            return
        target_vp = vp or self._active_viewport()
        world = self.screen_to_world(x, y, vp=target_vp)
        if world is None:
            inp.mouse_world_valid = False
            inp.mouse_ucs_pos = None
            return
        inp.mouse_world_pos = world
        inp.mouse_world_valid = True
        ucs = getattr(target_vp, "ucs", None) if target_vp is not None else None
        if ucs is not None:
            loc = ucs.world_to_local((world.x, world.y, world.z))
            inp.mouse_ucs_pos = (float(loc[0]), float(loc[1]), float(loc[2]))
            inp.mouse_ucs_name = getattr(target_vp, "name", "UCS")
        else:
            inp.mouse_ucs_pos = (float(world.x), float(world.y), float(world.z))
            inp.mouse_ucs_name = "Global"

    def cleanup(self) -> None:
        if self.pipeline is not None:
            self.pipeline.cleanup()
        self.pipeline = None
        self.tools = None
        self.hover = None

    @property
    def cam(self):
        return self.camera_rig.cam

    @property
    def renderer(self):
        return self.pipeline.renderer if self.pipeline else None

    @property
    def pick_pass(self):
        return self.pipeline.pick_pass if self.pipeline else None

    @property
    def mrt(self):
        return self.pipeline.mrt if self.pipeline else None

    @property
    def presentation_renderer(self):
        return self.pipeline.presentation if self.pipeline else None

    @property
    def interaction_renderer(self):
        return self.pipeline.interaction if self.pipeline else None

    @property
    def math_model_renderer(self):
        return self.pipeline.math_model_renderer if self.pipeline else None

    @property
    def grid(self):
        return self.pipeline.grid if self.pipeline else None

    @property
    def scene(self):
        return self.pipeline.scene if self.pipeline else None

    @property
    def math_model(self):
        return self.pipeline.math_model if self.pipeline else None

    @property
    def hover_id(self) -> int:
        return self.hover.element_id if self.hover else 0

    @property
    def hover_element(self):
        return self.hover.element if self.hover else None

    @property
    def preview_s(self):
        return self.gl.get("preview") if self.gl else None

    @property
    def pick_s(self):
        return self.gl.get("pick") if self.gl else None

    @property
    def sel_mgr(self):
        return self.tools.sel_mgr if self.tools else None

    @property
    def sel_policy(self):
        return self.tools.sel_policy if self.tools else None

    @property
    def draw_mgr(self):
        return self.tools.draw_mgr if self.tools else None

    @property
    def viewport_create_tool(self):
        return self.tools.viewport_create_tool if self.tools else None

    @property
    def marquee(self):
        return self.tools.marquee if self.tools else None

    @property
    def edit(self):
        return self.tools.edit if self.tools else None

    @property
    def snap(self):
        return self.tools.snap if self.tools else None

    @property
    def pending_pick_check(self) -> bool:
        return bool(self.hover._pending) if self.hover else False

    @property
    def viewport_pointer(self):
        return self.hover.pointer if self.hover else None

    def _combined_bounds(self):
        return self.pipeline.fit_view_bounds() if self.pipeline else None

    def set_scene(self, project) -> None:
        if self.sel_mgr is not None and project is not None:
            self.sel_mgr.bind_model(
                getattr(project, "math_model", None),
                getattr(project, "scene", None),
            )
        if self.pipeline is None:
            return
        self.update_geo(project)
        self.fit_view()