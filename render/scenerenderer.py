# render/scenerenderer.py
from __future__ import annotations

from OpenGL.GL import GL_UNIFORM_BUFFER, glBindBufferBase
from pyglm import glm

from render.light_ubo import LightUBO
from render.lightingsystem import LightingSystem
from render.presentation_renderer import PresentationRenderer


class SceneRenderer:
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

        self.presentation_renderer = PresentationRenderer(
            standard_shader,
            axes_shader,
            overlay_shader,
            simple_shader,
            grid_shader,
            label_shader,
            math_model_renderer,
        )

        self.engine = None
        self.projection: str = "3d"
        self.use_lights = True

    def init_gl(self):
        self.presentation_renderer.init_gl()
        self.lighting = LightingSystem()
        self.light_ubo = LightUBO()
        
    def __getattr__(self, name):
        presentation = self.__dict__.get("presentation_renderer")
        if presentation is not None and hasattr(presentation, name):
            return getattr(presentation, name)
        model = self.__dict__.get("math_model_renderer")
        if model is not None:
            return getattr(model, name)
        raise AttributeError(name)

    @property
    def pick_pass(self):
        return self.math_model_renderer.pick_pass if self.math_model_renderer else None

    def set_engine(self, engine):
        self.engine = engine
        self.presentation_renderer.set_engine(engine)
        if self.math_model_renderer is not None and hasattr(self.math_model_renderer, "bind_show"):
            self.math_model_renderer.bind_show(engine.show)

    def set_lighting(self, lighting):
        self.lighting = lighting

    def set_use_lights(self, enabled: bool):
        self.use_lights = bool(enabled)

    def _sync_lighting_ubo(self, camera):
        if not self.use_lights or self.light_ubo is None or camera is None:
            return
        scene = getattr(self.engine, "scene", None) if self.engine else None
        active_lighting = getattr(scene, "lighting", None) or self.lighting
        if active_lighting is None:
            return
        cpos = (camera.position.x, camera.position.y, camera.position.z)
        self.light_ubo.update(active_lighting, cpos)
        if getattr(self.light_ubo, "ubo", 0):
            glBindBufferBase(GL_UNIFORM_BUFFER, self.light_ubo.BINDING_POINT, self.light_ubo.ubo)

    def set_cam(self, camera):
        if self.math_model_renderer:
            self.math_model_renderer.set_cam(camera)

    def resize(self, width, height):
        if self.math_model_renderer:
            self.math_model_renderer.resize(width, height)

    def update_geo(
        self, math_model, scene=None, progress_cb=None,
        points=None, lines=None, polygons=None, solids=None,
        grid_axes=None, frames=None, nodes=None, areas=None, links=None,
    ):
        self.presentation_renderer.math_model = math_model
        if self.math_model_renderer:
            self.math_model_renderer.update_geo(
                math_model, scene=scene, progress_cb=progress_cb,
                points=points, lines=lines, polygons=polygons, solids=solids,
                frames=frames, nodes=nodes, areas=areas, links=links,
            )
        if scene is not None:
            self.presentation_renderer.set_scene_data(
                scene, polygons=polygons, lines=lines, grid_axes=grid_axes,
            )

    def set_scene_data(self, scene, polygons=None, lines=None, grid_axes=None):
        math_model = self.presentation_renderer.math_model
        if self.math_model_renderer:
            self.math_model_renderer.update_polygons(
                polygons if polygons is not None else (
                    math_model.polygons.values() if math_model else ()
                )
            )
            self.math_model_renderer.update_lines(
                lines if lines is not None else (
                    math_model.lines.values() if math_model else ()
                )
            )
        self.presentation_renderer.set_scene_data(
            scene, polygons=polygons, lines=lines, grid_axes=grid_axes,
        )

    def render(self, camera, target_fbo=0, force_id_pass=False,
               viewport_name=None, ucs=None, clip_planes=None,
               visible_ids=None, viewport_size=None):
        self._sync_lighting_ubo(camera)

        if not self.engine:
            if self.math_model_renderer:
                self.math_model_renderer.render(
                    camera, target_fbo, force_id_pass=force_id_pass,
                    clip_planes=clip_planes, visible_ids=visible_ids,
                )
            return

        engine = self.engine
        show = engine.show
        vw, vh = viewport_size if viewport_size is not None else (engine.w, engine.h)

        # 1) ÖNCE sahne geometrisi ve yapısal elemanları çiz
        if self.math_model_renderer:
            base = self.math_model_renderer
            if hasattr(base, "bind_show"):
                base.bind_show(show)
            if show.get("scene", False):
                base.render(
                    camera, target_fbo, force_id_pass=force_id_pass,
                    clip_planes=clip_planes, visible_ids=visible_ids,
                )

        # 2) SONRA sunum katmanını (grid, yükler, eksenler, etiketler) en üste çiz
        if show.get("presentation_any", False) and engine.scene is not None:
            model = (
                self.math_model_renderer.model_mat
                if self.math_model_renderer else glm.mat4(1.0)
            )
            self.presentation_renderer.render_scene_visuals(
                camera, model,
                engine.scene, engine.math_model, vw, vh,
                show, engine.active_wind_vector,
            )

    def render_scene_visuals(self, *args, **kwargs):
        return self.presentation_renderer.render_scene_visuals(*args, **kwargs)

    def render_math_model(self, camera, target_fbo=0):
        return self.render(camera, target_fbo)

    def update_sel(self):
        if self.math_model_renderer:
            self.math_model_renderer.update_sel()

    def update_dirty(self):
        if self.math_model_renderer:
            self.math_model_renderer.update_dirty()

    def remove_viewport(self, viewport_name):
        pass

    def cleanup(self):
        if self.light_ubo and hasattr(self.light_ubo, "cleanup"):
            self.light_ubo.cleanup()
        self.presentation_renderer.cleanup()
        if self.math_model_renderer:
            self.math_model_renderer.cleanup()