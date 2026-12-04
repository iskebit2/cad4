from __future__ import annotations
import glfw
from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from queue import Queue
from typing import Any, Callable
from dataclasses import dataclass, field

from core.input_manager import InputManager
from domain.element import Point, Line, Polygon
from domain.project import Project
from data.enums import PolygonType
from assets.themes import _load_fonts, _apply_dark_theme
from tools.area_to_frame import AreaToFrame
from ui.inspector.controller import InspectorController
from ui.inspector.polygon.assign_load_tab import AssignLoadTab
from ui.inspector.polygon.frame_assoc_tab import FrameAssocTab
from ui.inspector.polygon.frame_transfer_tab import FrameTransferTab
from ui.inspector.polygon.geometry_tab import GeometryTab
from ui.inspector.polygon.load_manager_tab import LoadManagerTab
from ui.inspector.polygon.topbar import TopBar
from ui.inspector.polygon.wind_zones_tab import WindZonesTab
from ui.base.inspector_panel import InspectorContext
from ui.inspector.schemas import CatalogAdapter
from ui.widgets.color_picker import color_edit3
from ui.inspector.topbar import TopBar

from app.cad_app import CadApp
import app.commands as cmd


# --------------------------------------------------
# Mock'lar (gerekirse)
# --------------------------------------------------
class MockObject:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
    def __getattr__(self, name):
        return None


# --------------------------------------------------
# Schema tanımları
# --------------------------------------------------
@dataclass
class Field:
    key: str
    label: str
    kind: str = "str"
    choices: list[str] | None = None
    editable: bool = True
    step: float = 0.1
    format: str = "%.3f"
    unit: str | None = None
    action: Action | None = None


@dataclass
class Action:
    label: str
    command: Any = None
    callback: Callable | None = None
    icon: str | None = None
    tooltip: str | None = None
    width: float = 0.0
    enabled: bool = True


@dataclass
class Group:
    title: str
    fields: list[Field] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    default_open: bool = True


def polygon_schema(poly: Polygon) -> list[Group]:
    assoc_count = len(getattr(poly, "associated", set()) or set())
    return [
        Group("Genel", fields=[
            Field("label", "Etiket"),
            Field("poly_type", "Tip", "enum",
                  choices=[pt.name for pt in PolygonType]),
            Field("color", "Renk", "color"),
            Field("is_visible", "Görünür", "bool"),
            Field("action_plane", "action", "Plane",
                    action=Action(
                        "Plane",
                        callback=lambda obj, app: app.put_command(
                            cmd.ElementToPlane(element_id=int(obj.unique_id), kind="poly")
                        ),
                        icon="⊡",
                    )),
            Field("action_show", "Show", "action",
                  action=Action(
                      "Show",
                      command=lambda obj: cmd.TogglePolygon(enabled=None),
                      icon="✎",
                  )),
        ]),
        Group("Assoc", fields=[
            Field("assoc_auto", "Otomatik Tara", "bool"),
            Field("assoc_depth", "Depth", "float"),
            Field("assoc_count", "Assoc Sayısı", "info"),
            Field("action_scan", "Tara", "action",
                  action=Action(
                "Tara",
                callback=lambda obj, app: app.put_command(
                    cmd.ScanAssociations(polygon_id=obj.unique_id)
                ),
                icon="⊞",
            ),
                  ),
            Field("action_clear", "Temizle", "action",
                  action=Action(
                      "İlişkileri Temizle",
                      callback=lambda obj, app: app.put_command(
                          cmd.ClearAssociations(polygon_id=obj.unique_id)
                      ),
                      icon="🗑",
                  )),
        ], default_open=False),
        Group("Rüzgar Bölgeleri", fields=[
            Field("show_zones_direction", "Yön", "enum",
                  choices=["01", "02", ""]),
        ]),
    ]


# --------------------------------------------------
# Çizim fonksiyonları
# --------------------------------------------------
def draw_color_field(obj, item):
    value = getattr(obj, item.key, None)
    rgb = list(value[:3]) if value else [0.8, 0.3, 0.8]
    alpha = value[3] if value and len(value) > 3 else 1.0
    changed, new_rgb = color_edit3(item.label, rgb)
    if changed and item.editable:
        return (*new_rgb, alpha)
    return None


def draw_action(action, obj, app):
    etiket= action.icon if action.icon else action.label
    if not action.enabled:
        imgui.begin_disabled()
    if imgui.button(etiket, imgui.ImVec2(action.width, 0)):
        if action.command is not None:
            app.put_command(action.command(obj))
        elif action.callback is not None:
            action.callback(obj, app)
    if not action.enabled:
        imgui.end_disabled()


def draw_property_field(obj, item, app):
    imgui.table_next_row()
    imgui.table_next_column()
    imgui.text_disabled(item.label)
    imgui.table_next_column()

    value = getattr(obj, item.key, None)

    if item.kind == "info":
        imgui.text_disabled(str(value))

    elif item.kind == "bool":
        changed, new_value = imgui.checkbox(f"##{item.key}", bool(value))
        if changed and item.editable:
            setattr(obj, item.key, new_value)

    elif item.kind == "float":
        imgui.set_next_item_width(-1)
        changed, new_value = imgui.input_float(
            f"##{item.key}", float(value or 0.0), item.step,
        )
        if changed and item.editable:
            setattr(obj, item.key, new_value)

    elif item.kind == "enum":
        choices = item.choices or []
        # enum → name dönüşümü
        current_name = value.name if isinstance(value, PolygonType) else str(value)
        current = choices.index(current_name) if current_name in choices else -1
        imgui.set_next_item_width(-1)
        changed, new_index = imgui.combo(f"##{item.key}", current, choices)
        if changed and item.editable and 0 <= new_index < len(choices):
            # string → enum geri dönüşümü
            if item.key == "poly_type":
                setattr(obj, item.key, PolygonType[choices[new_index]])
            else:
                setattr(obj, item.key, choices[new_index])

    elif item.kind == "str":
        imgui.set_next_item_width(-1)
        changed, new_value = imgui.input_text(f"##{item.key}", str(value or ""))
        if changed and item.editable:
            setattr(obj, item.key, new_value)

    elif item.kind == "color":
        new_value = draw_color_field(obj, item)
        if new_value is not None:
            setattr(obj, item.key, list(new_value))
    elif item.kind == "action" and item.action is not None:
        draw_action(item.action, obj, app)

    else:
        imgui.text(str(value))


def draw_property_group(obj, group, app):
    flags = imgui.TreeNodeFlags_.default_open if group.default_open else imgui.TreeNodeFlags_.none
    if not imgui.collapsing_header(group.title, flags):
        return
    table_flags = (
        imgui.TableFlags_.borders_inner_v
        | imgui.TableFlags_.row_bg
        | imgui.TableFlags_.sizing_stretch_prop
    )
    if imgui.begin_table(f"##props_{group.title}", 2, table_flags):
        imgui.table_setup_column("Property", imgui.TableColumnFlags_.width_stretch, 0.40)
        imgui.table_setup_column("Value", imgui.TableColumnFlags_.width_stretch, 0.60)
        for item in group.fields:
            draw_property_field(obj, item, app)
        imgui.end_table()
    


def draw_property_grid(obj, schema, app):
    for group in schema:
        draw_property_group(obj, group, app)


# --------------------------------------------------
# Ana akış
# --------------------------------------------------
app = CadApp()
p = r"D:\Program\cad4\model3.cd4"
app.execute(cmd.OpenProject(path=p))
app.tick(0.016)

proj = app.current_project
print("Project:", proj)

if not proj.math_model.polygons:
    raise RuntimeError("Polygon yok — test verisi eksik")

poly = next(iter(proj.math_model.polygons.values()))
print("Polygon:", poly)

ctx = InspectorContext(app=app)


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


class Inspector:

    def __init__(self, app):
        self.app = app
        self.show_left_panel = False
        self.topbar = TopBar(self)
        self.controller = InspectorController(on_applied=self._on_applied)
        self._bind_app()
        self.topbar = TopBar(self)

    def _bind_app(self) -> None:
        """app'ten scene/catalog/selection'ı çek ve controller'a bağla."""
        app = self.app
        if app is None:
            return
        self.controller.scene = self._resolve_math_model()
        self.controller.catalog = self._resolve_catalog()

    def _resolve_project(self):
        ps = getattr(self.app, "project_service", None) if self.app else None
        return getattr(ps, "project", None) if ps else None

    def _resolve_math_model(self):
        project = self._resolve_project()
        if project is None:
            return None
        return getattr(project, "math_model", None) or getattr(project, "scene", None)

    def _resolve_scene(self):
        project = self._resolve_project()
        return getattr(project, "scene", None) if project else None

    def _resolve_catalog(self):
        """app.section_catalog dict → Catalog protokolü (adapter)."""
        app = self.app
        if app is None:
            return None
        # 1) app zaten protokol implement eden bir catalog sunuyorsa onu kullan
        cat = getattr(app, "catalog", None)
        if cat is not None and hasattr(cat, "list_sections"):
            return cat
        # 2) ui_host tarafından atanmış adapter varsa onu koru
        existing = getattr(self.controller, "catalog", None)
        if existing is not None and hasattr(existing, "list_sections"):
            return existing
        # 3) section_catalog dict → adapter
        raw = getattr(app, "section_catalog", None)
        if raw is None:
            return None
        if hasattr(raw, "list_sections"):
            return raw
        return CatalogAdapter(app)

    def _resolve_selection(self) -> list:
        engine = getattr(self.app, "engine", None) if self.app else None
        sel_mgr = getattr(engine, "sel_mgr", None) if engine else None
        if sel_mgr is None:
            return []
        getter = getattr(sel_mgr, "get_selected", None)
        if callable(getter):
            try:
                return list(getter())
            except Exception:
                return []
        return list(getattr(sel_mgr, "selected", set()) or set())

    def draw(self, poly):
        imgui.begin("Inspector")

        self.topbar.draw()

        if self.show_left_panel:
            if imgui.begin_child(
                "left_filter_panel",
                imgui.ImVec2(180, 0),
                True
            ):
                self.draw_filters()
            imgui.end_child()

            imgui.same_line(0, 4)

        if imgui.begin_child(
            "inspector_content",
            imgui.ImVec2(0, 0),
            False
        ):
            draw_property_grid(
                poly,
                polygon_schema(poly),
                self.app
            )
        imgui.end_child()

        imgui.end()

    def draw_filters(self):
        imgui.text("Filtreler")
        imgui.separator()
        # Filtre kontrolleri

    def _on_applied(self, payload: dict) -> None:
            app = self.app
            if app is None:
                return
            import app.commands as cmd
            node_uids = payload.get("node_uids", [])
            if node_uids:
                app.put_command(cmd.PropagateGeometryChange(node_uids=node_uids))
            app.put_command(cmd.RefreshGeometry())

inspector = Inspector(app)


while not glfw.window_should_close(window):
    glfw.poll_events()
    impl.process_inputs()
    imgui.new_frame()

    inspector.draw(poly)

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