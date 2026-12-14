# tests/test_panel_runner.py
from __future__ import annotations
import glfw
import numpy as np
from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from typing import Any, Callable
from dataclasses import dataclass, field

from assets.themes import _load_fonts, _apply_dark_theme

from ui.helpers.schemas import _SCHEMAS


# --------------------------------------------------
# Mock'lar (gerekirse)
# --------------------------------------------------
class MockObject:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
    def __getattr__(self, name):
        return None


from imgui_bundle import imgui


# --------------------------------------------------
# Ana akış
# --------------------------------------------------
from app.cad_app import CadApp
import app.commands as cmd
app = CadApp()
p = r"D:\Program\cad4\examples\model6.cd4"
app.put_command(cmd.OpenProject(path=p))
app.tick(0.016)

proj = app.current_project
print("Project:", proj)

if not proj.math_model.frames:
    raise RuntimeError("Frame yok — test verisi eksik")

frame = next(iter(proj.math_model.frames.values()))


# --------------------------------------------------
# GLFW / ImGui
# --------------------------------------------------
if not glfw.init():
    raise RuntimeError("GLFW başlatılamadı")

window = glfw.create_window(1100, 750, "CAD4 Inspector Test", None, None)
if not window:
    glfw.terminate()
    raise RuntimeError("GLFW window oluşturulamadı")

glfw.make_context_current(window)
glfw.swap_interval(1)

imgui.create_context()
io = imgui.get_io()
io.config_flags |= imgui.ConfigFlags_.docking_enable
io.config_windows_move_from_title_bar_only = True

impl = GlfwRenderer(window)
_load_fonts()
_apply_dark_theme()

from OpenGL.GL import (
    glViewport, glClearColor, glClear, GL_COLOR_BUFFER_BIT,
)

from ui.base.panel_base import PanelBase


class StockPanel:
    panel_name = "stock_panel"
    title = "Stock Panel"

    def __init__(self, app=None, **overrides):
        self._tab_fn = overrides.pop("tab", None)
        # super().__init__(app=app, **overrides)

    def open(self, tab=None, **kwargs) -> None:
        if tab is not None:
            self._tab_fn = tab
        # super().open(**kwargs)

    def draw_content(self) -> None:
        imgui.text_colored(imgui.ImVec4(0.85, 0.85, 0.55, 1.0), "Stock Panel")
        if callable(self._tab_fn):
            self._tab_fn()
    def close(self):
        self.close()

panel = StockPanel()

while not glfw.window_should_close(window):
    glfw.poll_events()
    impl.process_inputs()
    imgui.new_frame()

    imgui.begin("Başla")

    panel.draw_content()
    imgui.end()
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