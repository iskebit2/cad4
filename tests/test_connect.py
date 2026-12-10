# tests/test_panel_runner.py
from __future__ import annotations
import glfw
import numpy as np
from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from typing import Any, Callable
from dataclasses import dataclass, field

from assets.themes import _load_fonts, _apply_dark_theme

from app.cad_app import CadApp
import app.commands as cmd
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
app = CadApp()
p = r"D:\Program\cad4\examples\model.cd4"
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
import pythoncom
import threading
from logging_config import CadLogger
logger = CadLogger.get(__name__)


class ConnectPanel:
    panel_name = "connect_panel"
    title = "Sap Connect Panel"

    def __init__(self, app=None, **kwargs):
        self.app = app
        self.sap = None

    def draw_content(self) -> None:
        imgui.text_colored(imgui.ImVec4(0.85, 0.85, 0.55, 1.0), "Sap2000")
        imgui.same_line(spacing=10.0)
        if imgui.button("Connect"):
            self.connect_to_sap()

        imgui.new_line()
        if imgui.button("get frame"):
            self.select_object_from_sap()

    def connect_to_sap(self):
        """Connect to SAP2000"""
        from app.services.sap_connect import cSap
        def connect_thread():
            pythoncom.CoInitialize()
            try:
                self.sap = cSap()               
                logger.info("SAP2000 bağlantısı başarılı")
            except Exception as e:
                logger.info(f"SAP2000 bağlantısı başarısız: {e}")
            finally:
                pythoncom.CoUninitialize()
        
        threading.Thread(target=connect_thread, daemon=True).start()

    def update_connection_status(self, connected, error_msg=""):
        """Update connection status"""
        if connected:
            # status_bar.notify_key(key, action, mods)
            pass
        else:
            pass

    def select_object_from_sap(self):
        selected = self.sap.get_selected_objects()
        frames = [o for o in selected if o['type'] == 'Frame']
        for frame in frames:
            f_name = frame['name']
            p1, p2 = self.sap.get_frame_endpoints(f_name)
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            angle = np.degrees(np.arctan2(dy, dx))
            PropName, SAuto,ret = self.sap.SapModel.FrameObj.GetSection(f_name)
            ret = self.sap.SapModel.FrameObj.GetLoadDistributed(f_name)
            print(ret)
            info_text = f"Noktalar: {p1[0]:.2f},{p1[1]:.2f} → {p2[0]:.2f},{p2[1]:.2f} | XY Açısı: {angle:.2f}° PropName: {PropName}"
            logger.info(info_text)


    def close(self):
        self.close()

panel = ConnectPanel()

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