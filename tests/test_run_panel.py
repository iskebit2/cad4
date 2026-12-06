# tests/test_run_panel.py
import glfw
from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from OpenGL.GL import GL_COLOR_BUFFER_BIT, glClear, glClearColor, glViewport

from assets.themes import _apply_dark_theme, _load_fonts
from retaining.retaining_wall_panel import RetainingWallPanel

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

panel = RetainingWallPanel()

while not glfw.window_should_close(window):
    glfw.poll_events()
    impl.process_inputs()
    imgui.new_frame()

    imgui.set_next_window_size(imgui.ImVec2(1020, 680), imgui.Cond_.first_use_ever)
    panel.show()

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