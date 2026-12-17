# tests/test_run_panel.py
from __future__ import annotations
from enum import Enum
import time
from typing import Any



from domain.plane import Plane
from ui.base.schema_panel import SchemaRenderer

from app.cad_app import CadApp
import app.commands as cmd

from imgui_bundle import imgui

import app.commands as cmd
from tests.test_commands_audit import HeadlessEngineStub
from ui.helpers.schemas import _SCHEMAS

app = CadApp()
app.engine = HeadlessEngineStub(app.current_project)

p = r"D:\Program\cad4\examples\model6.cd4"
app.put_command(cmd.OpenProject(path=p))
app.tick(0.016)

proj = app.current_project
mm= proj.math_model

if not proj.math_model.polygons:
    raise RuntimeError("Polygon yok — test verisi eksik")

polygon = next(iter(proj.math_model.polygons.values()))
plane = Plane()

def _schema_for_type(type_key: str, sample: Any) -> list:
    from ui.helpers.schemas import (
        point_schema, line_schema, polygon_schema, plane_schema
    )
    from ui.helpers.schemas.base_schema import generic_schema_for
    if type_key in ("Node", "Point"):         return point_schema(sample)
    if type_key in ("Frame", "Link", "Line"): return line_schema(sample)
    if type_key in ("Area", "Polygon"):       return polygon_schema(sample)
    if type_key in ("Plane"): return plane_schema(sample)
    return generic_schema_for(sample)


schema = _schema_for_type("Plane", plane)
elements= [plane]
panel = SchemaRenderer(app,)
panel.visible = True



def frame():
    import glfw
    from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
    from OpenGL.GL import GL_COLOR_BUFFER_BIT, glClear, glClearColor, glViewport

    from assets.themes import _apply_dark_theme, _load_fonts


    if not glfw.init():
        raise RuntimeError("GLFW başlatılamadı")

    window = glfw.create_window(1100, 750, "Panel Test", None, None)
    if not window:
        glfw.terminate()
        raise RuntimeError("GLFW window oluşturulamadı")

    glfw.make_context_current(window)
    glfw.swap_interval(1)

    imgui.create_context()
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.docking_enable
    io.config_windows_move_from_title_bar_only = True

    _load_fonts(font_size=16)
    _apply_dark_theme()
    impl = GlfwRenderer(window)
    target_dt = 1.0 / 60.0
    last_time = time.perf_counter()

    

    

    while not glfw.window_should_close(window):
        now = time.perf_counter()
        dt = now - last_time
        last_time = now

        # window.poll_events()
        app.tick(dt)

        glfw.poll_events()
        impl.process_inputs()
        imgui.new_frame()

        imgui.set_next_window_size(imgui.ImVec2(1020, 680), imgui.Cond_.first_use_ever)
        app.tick(0.016)
        if app.panel_registry is not None:
            for _spec, panel_reg in app.panel_registry.visible_instances():
                panel_reg.draw()
        panel.draw(elements, schema)
        
        
        
        imgui.render()
        width, height = glfw.get_framebuffer_size(window)
        glViewport(0, 0, width, height)
        glClearColor(0.12, 0.13, 0.15, 1.0)
        glClear(GL_COLOR_BUFFER_BIT)
        impl.render(imgui.get_draw_data())
        glfw.swap_buffers(window)

    impl.shutdown()
    imgui.destroy_context()
    glfw.terminate()

if __name__ == "__main__":
    frame()