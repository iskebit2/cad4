# tests/test_pure.py
from __future__ import annotations
import time
from imgui_bundle import imgui
from app.cad_app import CadApp
import app.commands as cmd
from app.commands.registry import get_registry
from app.services.toolbar_builder import ToolbarBuilder
from tests.helpers import HeadlessEngineStub
from ui.ui_host import UIHost
from ui.widgets.toolbar import Toolbar

# ---------------------------------------------------------------- Uygulama
def main():
    import glfw
    from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
    from OpenGL.GL import GL_COLOR_BUFFER_BIT, glClear, glClearColor, glViewport
    from assets.themes import _apply_dark_theme, _load_fonts

    app = CadApp()
    app.engine = HeadlessEngineStub(app.current_project)
    app.put_command(cmd.OpenProject(path=r"D:\Program\cad4\examples\model1.cd4"))
    app.tick(0.016)
    proj = app.current_project

    if not glfw.init():
        raise RuntimeError("GLFW başlatılamadı")
    window = glfw.create_window(1400, 800, "Tree + Schema", None, None)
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


    last_time = time.perf_counter()

    # reg = app.panel_registry
    # cmd_reg = getattr(app, "command_registry", None) or get_registry()
    # builder = ToolbarBuilder(
    #             cmd_registry=cmd_reg,
    #             panel_registry=reg,
    #             layout_store=None,
    #             shortcut_store=None
    #         )
    
    # toolbar = Toolbar(
    #             put_command=app.put_command,
    #             builder=builder,
    #             app_getter=lambda: app,
    #         )
    ui_host = UIHost(app)
    ui_host.init_context()
    # imgui_backend = GlfwRenderer(window.window, attach_callbacks=False)
    app.attach_ui(ui_host)

    while not glfw.window_should_close(window):
        now = time.perf_counter()
        dt = now - last_time
        last_time = now

        app.tick(dt)
        glfw.poll_events()
        impl.process_inputs()
        imgui.new_frame()
        
        ui_host.draw_frame(dt)

        imgui.render()
        w, h = glfw.get_framebuffer_size(window)
        glViewport(0, 0, w, h)
        glClearColor(0.12, 0.13, 0.15, 1.0)
        glClear(GL_COLOR_BUFFER_BIT)
        impl.render(imgui.get_draw_data())
        glfw.swap_buffers(window)

    impl.shutdown()
    imgui.destroy_context()
    glfw.terminate()


if __name__ == "__main__":
    main()