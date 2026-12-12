# tests/test_schema.py
from __future__ import annotations
from enum import Enum
import time

from dataclasses import dataclass, field
from typing import Any, Callable
from domain.element import Polygon
from ui.helpers.schemas import DEFAULT_PALETTE, PICKER_SCHEMAS, Field, Group, schema_for_object
from app.cad_app import CadApp
import app.commands as cmd

from imgui_bundle import imgui

import app.commands as cmd
from app.settings.categories import Category


from ui.base.schema_panel import SchemaPanel
from tests.test_commands_audit import HeadlessEngineStub

app = CadApp()
app.engine = HeadlessEngineStub(app.current_project)

p = r"D:\Program\cad4\examples\model_2.cd4"
app.put_command(cmd.OpenProject(path=p))
app.tick(0.016)

proj = app.current_project
print("Project:", proj.scene.grid)
mm= proj.math_model
# from itertools import islice


# points= []
# for pt_label in ["131", "130", "142", "143"]:
#     pts = mm.get_element_by_label(pt_label)
#     print(pts.unique_id)
#     points.append(pts)
# polygon = Polygon(points=points)
# mm.add_polygon(polygon)    
   

# liste= []

# liste.extend(list(islice(mm.nodes.values(), 3)))
# liste.extend(list(islice(mm.frames.values(), 2)))
# liste.extend(list(islice(mm.areas.values(), 2)))
# liste.extend(list(islice(mm.polygons.values(), 2)))

# app.engine.sel_mgr.select_multiple(liste)
# secili = list(app.engine.sel_mgr.get_selected())
# # print("secili:", secili)
# print(f"x_coords: {proj.scene.grid.x_coords}",
#       f"y_coords: {proj.scene.grid.y_coords}",
#        f"z_coords: {proj.scene.grid.z_coords}"
#       )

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

    panel = SchemaPanel(app)

    app.execute_command(cmd.AddStory(name="Zemin", elevation=3500.0, height=3500.0, is_master=True))
    app.execute_command(cmd.AddStory(name="1. Kat", height=3000.0, similar_to="Zemin"))
    app.execute_command(cmd.CreatePlaneFromStory(story_name="1. Kat"))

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

        if imgui.button("Katlar (Stories)##open_stories_schema"):
            proj = getattr(app, "current_project", None)
            if proj is not None and getattr(proj, "stories", None):
                stories = proj.ordered_stories() if hasattr(proj, "ordered_stories") else list(proj.stories.values())
                app.put_command(
                    cmd.OpenPanel(
                        name="schema_panel",
                        kwargs={
                            "target": stories,
                            "title": f"Katlar ({len(stories)})",
                            "live": False,
                        },
                    )
                )
        if imgui.button("Panel##toggle_panel"):
            app.put_command(
                cmd.TogglePanel("polygon_properties")
            )
        
        if app.panel_registry is not None:
            for _spec, panel_reg in app.panel_registry.visible_instances():
                panel_reg.draw()
        
        # panel.draw()
        
        
        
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