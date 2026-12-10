# tests/test_run_panel.py
from __future__ import annotations
from enum import Enum
import time

from dataclasses import dataclass, field
from typing import Any, Callable
from ui.helpers.schemas import DEFAULT_PALETTE, PICKER_SCHEMAS, Field, Group, schema_for_object
from app.cad_app import CadApp
import app.commands as cmd

from imgui_bundle import imgui

import app.commands as cmd
from app.settings.categories import Category


from ui.base.panel_base import PanelBase
from tests.test_commands_audit import HeadlessEngineStub

app = CadApp()
app.engine = HeadlessEngineStub(app.current_project)

p = r"D:\Program\cad4\examples\model1.cd4"
app.put_command(cmd.OpenProject(path=p))
app.tick(0.016)

proj = app.current_project
print("Project:", proj.scene.grid)
mm= proj.math_model
from itertools import islice

liste= []

liste.extend(list(islice(mm.nodes.values(), 3)))
liste.extend(list(islice(mm.frames.values(), 2)))
liste.extend(list(islice(mm.areas.values(), 2)))
liste.extend(list(islice(mm.polygons.values(), 2)))

app.engine.sel_mgr.select_multiple(liste)
secili = list(app.engine.sel_mgr.get_selected())
# print("secili:", secili)

class TestPanel(PanelBase):
    def __init__(self, app=None, **overrides):
        super().__init__(app, **overrides)
        self.active_type: str | None = None
        self.visible = True

    def draw_content(self) -> None:
        self.draw_groups()

    def draw_groups(self) -> None:
        table_flags = (
            imgui.TableFlags_.borders_inner_h
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.no_saved_settings
        )
        groups = [["a","a1"],["b","b1"]]
        title= "title"
        for gi, group in enumerate(groups):
            flags = imgui.TreeNodeFlags_.default_open
            if not imgui.collapsing_header(f"{title}##grp_{gi}", flags):
                continue
            imgui.push_id(f"grp_{gi}")
            try:
                if imgui.begin_table(f"##schema_tbl_{gi}", 3, table_flags):
                    imgui.table_setup_column("Alan", imgui.TableColumnFlags_.width_fixed, 125.0)
                    imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_stretch)
                    imgui.table_setup_column("Birim", imgui.TableColumnFlags_.width_fixed, 55.0)
                    self.draw_field()
                    imgui.end_table()
            finally:
                imgui.pop_id()

    def draw_field(self) -> None:
        label= "test"
        key= "t_key"
        imgui.table_next_row()
        imgui.push_id(f"multi_{self.active_type}_{key}")
        try:
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text(label)

            imgui.table_set_column_index(1)
            imgui.text("2")
            imgui.set_next_item_width(-1)


            imgui.table_set_column_index(2)
            imgui.text("3")
        finally:
            imgui.pop_id()
    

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

    panel = TestPanel(app)

    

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
        panel.draw()
        
        
        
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