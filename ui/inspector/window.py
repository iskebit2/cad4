# ui/inspector/window.py
from __future__ import annotations

import app.commands as cmd
from imgui_bundle import imgui

from ui.inspector.controller import InspectorController
from ui.helpers.catalog import CatalogAdapter
from ui.inspector.topbar import TopBar
from ui.inspector.widgets import _col, draw_schema_field
from ui.base.panel_base import Category

PANEL_LINKS: dict[str, list[tuple[str, str, str]]] = {
    "Node":    [("joint_load", "Yük / Kütle", "⚡")],
    "Point":   [("joint_load", "Yük / Kütle", "⚡")],
    "Frame":   [("frame_load", "Çubuk Yükleri", "⚡"), ("definition", "Kesit Tanımları", "⚙")],
    "Link":    [("definition", "Link Tanımları", "⚙")],
    "Area":    [("load_assign", "Alan Yükleri", "⚡")],
    "Polygon": [
        ("polygon_properties", "Poligon Paneli", "⬡"),
        ("polygon_frame_assoc", "Frame Assoc", "⛓"),
        ("polygon_assign_load", "Yük Ata", "⚡"),
        ("polygon_frame_transfer", "Yük Aktarımı", "⇄"),
    ],
    "Solid":   [("definition", "Malzeme Tanımları", "⚙")],
}

class InspectorWindow:

    __abstract__ = False
    panel_name = "inspector_panel"
    title = "Inspector"
    category = Category.MANAGEMENT
    quick = True
    menu_label = "Inspector"
    icon = "log-in"
    shortcut = "F10"
    context = ("app",)

    def __init__(self, app=None, *, standalone: bool = False):
        self.app = app
        self.standalone = standalone
        self.visible = False
        self._first_open = True

        self.controller = InspectorController(app=app, catalog=self._resolve_catalog())
        self.topbar = TopBar(self)

    @property
    def is_open(self) -> bool:
        return self.visible

    def show(self) -> None:
        self.open()

    def hide(self) -> None:
        self.close()

    def set_context(self, ctx: dict) -> None:
        if "app" in ctx and ctx["app"] is not None:
            self.app = ctx["app"]
            self.controller._app = self.app
            self.controller.catalog = self._resolve_catalog()

    def open(self) -> None:
        self.visible = True
        self._first_open = True

    def close(self) -> None:
        self.visible = False

    def toggle(self) -> None:
        if self.visible:
            self.close()
        else:
            self.open()

    def set_catalog(self, catalog) -> None:
        self.controller.catalog = catalog

    def set_project(self, project) -> None:
        self.set_selection([])

    def on_selection_changed(self, selected: list) -> None:
        self.controller.set_selection(list(selected or []))

    def set_selection(self, elements: list) -> None:
        self.controller.set_selection(list(elements or []))

    def refresh(self) -> None:
        self.controller.load_values()

    def _resolve_catalog(self):
        if self.app is None:
            return None
        cat = getattr(self.app, "catalog", None)
        if cat is not None and hasattr(cat, "list_sections"):
            return cat
        return CatalogAdapter(self.app)

    def draw(self) -> None:
        if not self.visible:
            return
        if self._first_open and not self.standalone:
            imgui.set_next_window_pos(imgui.ImVec2(1150, 100), imgui.Cond_.first_use_ever)
            imgui.set_next_window_size(imgui.ImVec2(340, 640), imgui.Cond_.first_use_ever)
            self._first_open = False

        expanded, opened = imgui.begin("Inspector", True)
        try:
            if not opened:
                self.close()
                return
            self._draw_body()
        finally:
            imgui.end()

    def _draw_body(self) -> None:
        self.topbar.draw()
        imgui.separator()
        imgui.begin_child("insp_body", imgui.ImVec2(0, 0))
        try:
            self._draw_form()
        finally:
            imgui.end_child()

    def _draw_form(self) -> None:
        c = self.controller
        if not c.objects:
            imgui.spacing()
            imgui.text_colored(_col(0.5, 0.5, 0.5), "Eleman seçilmedi")
            return

        all_types = {type(o).__name__ for o in c.objects}
        active_type = None

        if len(all_types) > 1:
            active_type = self._draw_type_selector(all_types)
            if active_type is None:
                imgui.text_colored(_col(0.7, 0.7, 0.5), "Tip seçin")
                return

        act = c.objects if active_type is None else [
            o for o in c.objects if type(o).__name__ == active_type
        ]
        if not act:
            return

        t = active_type or next(iter(all_types))
        if len(act) == 1:
            imgui.text_colored(_col(0.8, 0.8, 0.4), t)
        else:
            imgui.text_colored(_col(0.8, 0.8, 0.4), f"{t} × {len(act)}")
        if c.is_dirty():
            imgui.same_line()
            imgui.text_colored(_col(1.0, 0.75, 0.3), "●")
        imgui.separator()

        groups = c.schema()
        if not groups:
            imgui.text_disabled("(şema yok)")
            return

        table_flags = (
            imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.borders_inner_h
            | imgui.TableFlags_.no_saved_settings
        )
        for gi, grp in enumerate(groups):
            if grp.default_open:
                imgui.set_next_item_open(True, imgui.Cond_.once)
            if imgui.collapsing_header(f"{grp.title}##grp_{gi}"):
                if imgui.begin_table(f"##grp_{gi}", 2, table_flags):
                    imgui.table_setup_column("Key", imgui.TableColumnFlags_.width_fixed, 110.0)
                    imgui.table_setup_column("Value", imgui.TableColumnFlags_.width_stretch)
                    try:
                        for f in grp.fields:
                            draw_schema_field(c, f, c.catalog, app=self.app)
                    finally:
                        imgui.end_table()

        self._draw_panel_links(t)

    def _draw_type_selector(self, types: set[str]) -> str | None:
        types_sorted = sorted(types)
        cur = self.controller.active_type
        if cur not in types:
            cur = types_sorted[0]
            self.controller.set_active_type(cur)
        idx = types_sorted.index(cur)
        imgui.set_next_item_width(-1)
        changed, new_idx = imgui.combo("##type_sel", idx, types_sorted)
        if changed and 0 <= new_idx < len(types_sorted):
            new_type = types_sorted[new_idx]
            self.controller.set_active_type(new_type)
            cur = new_type
        return cur

    def _draw_panel_links(self, t: str) -> None:
        links = PANEL_LINKS.get(t)
        if not links:
            return
        imgui.separator()
        imgui.text_disabled("İlgili Paneller")
        for panel_name, label, icon in links:
            kwargs = {}
            if t in ("Polygon", "Area"):
                kwargs = {"polygon_id": self._current_uid()}
            if imgui.button(f"{icon} {label}##lnk_{panel_name}", imgui.ImVec2(-1, 24)):
                self.app.put_command(cmd.OpenPanel(name=panel_name, kwargs=kwargs))

    def _current_uid(self) -> int:
        if not self.controller.objects:
            return 0
        return int(getattr(self.controller.objects[0], "unique_id", 0))