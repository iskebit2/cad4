# tests/test_run_panel.py
from __future__ import annotations
import time
from pathlib import Path

import glfw
from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from OpenGL.GL import GL_COLOR_BUFFER_BIT, glClear, glClearColor, glViewport
import numpy as np

from app.cad_app import CadApp
import app.commands as cmd
from domain.element import Polygon
from ui.widgets.polygon_2d_view import Polygon2DView
from assets.themes import _apply_dark_theme, _load_fonts
from tests.helpers import HeadlessEngineStub

def main(app,polygon,proj) -> None:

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

    panel = Polygon2DView(polygon=polygon, app=app, project=proj)
    last = time.perf_counter()

    try:
        while not glfw.window_should_close(window):
            now = time.perf_counter()
            dt = min(now - last, 0.1)   # clamp: pencere sürüklerken sıçrama olmasın
            last = now

            glfw.poll_events()
            impl.process_inputs()
            imgui.new_frame()

            app.tick(dt)

            if app.panel_registry is not None:
                for _spec, reg in app.panel_registry.visible_instances():
                    reg.draw()
            panel.draw()

            imgui.render()
            w, h = glfw.get_framebuffer_size(window)
            glViewport(0, 0, w, h)
            glClearColor(0.12, 0.13, 0.15, 1.0)
            glClear(GL_COLOR_BUFFER_BIT)
            impl.render(imgui.get_draw_data())
            glfw.swap_buffers(window)
    finally:
        impl.shutdown()
        imgui.destroy_context()
        glfw.terminate()

if __name__ == "__main__":
    app = CadApp()
    app.engine = HeadlessEngineStub(app.current_project)

    p = Path(__file__).resolve().parents[1] / "examples" / "model1.cd4"
    app.put_command(cmd.OpenProject(path=str(p)))
    app.tick(0.016)

    proj = app.current_project
    mm = proj.math_model
    polygon = list(mm.polygons.values())[0]
    
    main(app, polygon, proj)

   