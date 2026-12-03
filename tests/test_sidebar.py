from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from assets.themes import _load_fonts, _apply_dark_theme, ICONS
import app.commands as cmd
from domain.definition import Material
from ui.ui_host import UIHost

ALL_BUTTON = [
            ('new', ICONS['new'], 'New', cmd.NewProject()),
('open', ICONS['open'], 'Open', cmd.OpenProject(path= '')),
('save', ICONS['save'], 'Save', cmd.SaveProject()),
('save_as', ICONS['save_as'], 'Save As', cmd.SaveProjectAs()),
('import', ICONS['import'], 'Import', cmd.ImportS2K()),
('export', ICONS['export'], 'Export', cmd.ExportS2K()),
('close', ICONS['close'], 'Close', cmd.CloseProject()),
('exit', ICONS['exit'], 'Exit', cmd.QuitApp()),
('delete', ICONS['delete'], 'Delete', None),
('undo', ICONS['undo'], 'Undo', None),
('redo', ICONS['redo'], 'Redo', None),
('fit', ICONS['fit'], 'Fit', None),
('zoom_in', ICONS['zoom_in'], 'Zoom In', None),
('zoom_out', ICONS['zoom_out'], 'Zoom Out', None),
('zoom', ICONS['zoom'], 'Zoom', None),
('refresh', ICONS['refresh'], 'Refresh', None),
('pan', ICONS['pan'], 'Pan', None),
('home', ICONS['home'], 'Home', None),
('viewport', ICONS['viewport'], 'Viewport', None),
('view_mode', ICONS['2d'], '3D Mode', None),
('axes', ICONS['axes'], 'Axes', None),
('grid', ICONS['grid'], 'Grid', None),
('plane', ICONS['plane'], 'Plane', None),
('render', ICONS['render'], 'Render', None),
('label', ICONS['label'], 'Label', None),
('add', ICONS['add'], 'Add', None),
('draw', ICONS['draw'], 'Draw', None),
('line', ICONS['line'], 'Line', None),
('polygon', ICONS['polygon'], 'Polygon', None),
('frame', ICONS['frame'], 'Frame', None),
('node', ICONS['node'], 'Node', None),
('link', ICONS['link'], 'Link', None),
('spring', ICONS['spring'], 'Spring', None),
('selection', ICONS['selection'], 'Selection', None),
('rotate', ICONS['rotate'], 'Rotate', None),
('scale', ICONS['scale'], 'Scale', None),
('wind', ICONS['wind'], 'Wind', None),
('snow', ICONS['snow'], 'Snow', None),
('dead_load', ICONS['dead_load'], 'Dead Load', None),
('distributed_load', ICONS['distributed_load'], 'Distributed Load', None),
('force', ICONS['force'], 'Force', None),
('displacement', ICONS['displacement'], 'Displacement', None),
('support', ICONS['support'], 'Support', None),
('analysis', ICONS['analysis'], 'Analysis', None),
('results', ICONS['results'], 'Results', None),
('command', ICONS['command'], 'Command', None),
('inspector', ICONS['inspector'], 'Inspector', None),
('properties', ICONS['properties'], 'Properties', None),
('settings', ICONS['settings'], 'Settings', None),
('tools', ICONS['tools'], 'Tools', None),
('hidden', ICONS['hidden'], 'Hidden', None),
('lock', ICONS['lock'], 'Lock', None),
('unlock', ICONS['unlock'], 'Unlock', None),
('help', ICONS['help'], 'Help', None),
('info', ICONS['info'], 'Info', None),
('warning', ICONS['warning'], 'Warning', None),
        ]

# print(dir(imgui.ChildFlags_))
def rgb(hex_color, alpha=1.0):
    return imgui.ImVec4(
        ((hex_color >> 16) & 255) / 255.0,
        ((hex_color >> 8) & 255) / 255.0,
        (hex_color & 255) / 255.0,
        alpha
    )

class SideBar:

    def __init__(self, app):
        self.app = app
        self.toolbar_width = 24

        self.toggle_test = False
        self.font, self.icon_font = _load_fonts()

        self._buttons = {('home', ICONS['home'], 'Home', None),
('viewport', ICONS['viewport'], 'Viewport', None),
('view_mode', ICONS['2d'], '3D Mode', None),
('axes', ICONS['axes'], 'Axes', None),
('grid', ICONS['grid'], 'Grid', None),
('plane', ICONS['plane'], 'Plane', None),
('render', ICONS['render'], 'Render', None),}

    def _push_sidebar_style(self):
        imgui.push_style_var(
            imgui.StyleVar_.window_padding,
            imgui.ImVec2(0, 0)
        )
        imgui.push_style_var(
            imgui.StyleVar_.cell_padding,
            imgui.ImVec2(0, 0)
        )
        imgui.push_style_var(
            imgui.StyleVar_.frame_padding,
            imgui.ImVec2(0, 0)
        )
        imgui.push_style_var(
            imgui.StyleVar_.item_spacing,
            imgui.ImVec2(0, 1)
        )
        imgui.push_style_color(
            imgui.Col_.child_bg,
            rgb(0x20242B, 1)
        )
        imgui.push_style_color(
                imgui.Col_.button,
                rgb(0x20242B, 1)
            )
    
    def _draw_buttons(self):
        for key, icon, tooltip, command in self._buttons:

            if imgui.button(
                f"{icon}##toolbar_{key}",
                imgui.ImVec2(-1, 28)
            ):
                self.app.put_command(command)

            if imgui.is_item_hovered():
                imgui.set_tooltip(tooltip)

    def draw(self):
        self._push_sidebar_style()
        window_flags = (
        imgui.WindowFlags_.no_scrollbar
        # | imgui.WindowFlags_.no_scroll_with_mouse
    )

        imgui.set_cursor_pos_x(0)
        # imgui.set_cursor_pos_y(0)
        try:
            if imgui.begin_child(
                    "##left_toolbar",
                    imgui.ImVec2(self.toolbar_width, 0),
                    imgui.ChildFlags_.none,
                    window_flags
                ):
                    self._draw_buttons()
            imgui.end_child()
        finally:
            imgui.pop_style_color(2)
            imgui.pop_style_var(4)

    def _button_enabled(self, key: str) -> bool:
        c = True if self.toggle_test else False
        self.toggle_test = c
        return c

    def _on_button(self, key):
        if key == "viewport":
            imgui.open_popup("##viewport_popup")
            return

        self.app.put_command(key)

    @property
    def is_2d(self) -> bool:
        manager = self.app.viewport_manager
        return bool(manager and manager.active and manager.active.is_2d)

    def _draw_viewport_popup(self):
        if imgui.begin_popup("##viewport_popup"):
            imgui.text_disabled("Select Viewport")
            imgui.separator()

            for vp in ("XY", "XZ", "YZ", "ISO"):
                if imgui.menu_item(vp, "", False, True)[0]:
                    self._emit(vp.lower())

            imgui.end_popup()

    def _draw_view_mode_button(self):

        is_2d = self.is_2d

        icon = ICONS['2d'] if is_2d else ICONS['3d']
        tip = "3D Mode" if is_2d else "2D Mode"
        print(is_2d, tip)
        if imgui.button(icon, imgui.ImVec2(28, 28)):
            self.app.put_command(cmd.Toggle2D())

        if imgui.is_item_hovered():
            imgui.set_tooltip(tip)

    def _emit(self, vp):
        self.app.put_command(cmd.OpenViewport(vp))

def _vec2(x: float, y: float) -> imgui.ImVec2:
    return imgui.ImVec2(x, y)

class NewWindow:
    def __init__(self, app):
        self.app = app
        self.sidebar = SideBar(app)

    def draw(self):
        imgui.push_style_var(
            imgui.StyleVar_.window_padding,
            imgui.ImVec2(0, 0)
        )

        imgui.begin("MainWindow")
        imgui.set_cursor_pos_x(1)
        # width = imgui.get_content_region_avail().x
        height = imgui.get_content_region_avail().y
        # Sol sidebar
        self.sidebar.draw()
        imgui.same_line(spacing=0)
        # Sağ içerik
        
        if imgui.begin_child(
            "##main_content",
            imgui.ImVec2(0, height),
            imgui.ChildFlags_.none
        ):
            self._draw_main_content()
        imgui.end_child()
        imgui.pop_style_var()
        imgui.end()

    def _draw_main_content(self):
            p= self.app.current_project
            imgui.text("Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. \nUt enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat.")
            clicked = imgui.button("Lorem ?", _vec2(28.0, 24.0))
            if imgui.collapsing_header("Materials"):
                for k in p.materials:
                    imgui.text(p.materials[k].name)
            
            if imgui.collapsing_header("Sections"):
                for section in self.app.current_project.sections:
                    if section:
                        imgui.text(section)

# --------------------------------------------------
# GLFW / ImGui
# --------------------------------------------------
import glfw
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
_apply_dark_theme()

from OpenGL.GL import (
    glViewport, glClearColor, glClear, GL_COLOR_BUFFER_BIT,
)

# --------------------------------------------------
# Ana akış
# --------------------------------------------------
from app.cad_app import CadApp

app = CadApp()
p = r"D:\Program\cad4\model3.cd4"
app.execute(cmd.OpenProject(path=p))
app.tick(0.016)

proj = app.current_project
print("Project:", proj)

if not proj.math_model.polygons:
    raise RuntimeError("Polygon yok — test verisi eksik")

poly = next(iter(proj.math_model.polygons.values()))

pencere = NewWindow(app)
while not glfw.window_should_close(window):
    glfw.poll_events()
    impl.process_inputs()
    imgui.new_frame()   
    pencere.draw()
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