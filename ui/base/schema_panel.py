# ui/panels/schema_panel.py
from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from app.settings.categories import Category
from ui.base.panel_base import PanelBase
from ui.helpers.schemas import schema_for_object
from ui.helpers.schemas.base_schema import Group, generic_schema_for


class SchemaPanel(PanelBase):
    panel_name = "schema_panel"
    title = "Özellikler"
    category = Category.TOOLS
    uses_draft = True
    show_apply_bar = True

    def __init__(self, app: Any = None, **overrides: Any) -> None:
        super().__init__(app=app, **overrides)
        self.target: Any = None
        self.groups: list[Group] = []

    def open(self, target: Any = None, groups: list[Group] | None = None, title: str | None = None, **kw: Any) -> None:
        super().open(**kw)
        if target is not None:
            self.target = target
            self.groups = groups or schema_for_object(target) or generic_schema_for(target)
        if title:
            self.title = title

    def draw_content(self) -> None:
        if self.target is None:
            imgui.text_disabled("Hedef nesne yok")
            return
        self._render_schema(self.target, self.groups)