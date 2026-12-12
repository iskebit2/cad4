# ui/base/panel_base.py
from __future__ import annotations

from typing import Any, Callable

from imgui_bundle import imgui

from app.settings.categories import Category

_STATUS_COLORS = {
    "info": imgui.ImVec4(0.6, 0.8, 0.6, 1.0),
    "warn": imgui.ImVec4(1.0, 0.6, 0.3, 1.0),
    "error": imgui.ImVec4(1.0, 0.4, 0.4, 1.0),
}
_DEFAULT_STATUS_COLOR = imgui.ImVec4(0.7, 0.7, 0.7, 1.0)


def draw_apply_bar(dirty: bool, on_apply: Callable[[], None], on_reset: Callable[[], None]) -> None:
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(6, 4))
    col = (1.0, 0.75, 0.3, 1.0) if dirty else (0.6, 0.6, 0.6, 1.0)
    imgui.push_style_color(imgui.Col_.text, imgui.ImVec4(*col))
    imgui.text("● Değişiklik var" if dirty else "○ Değişiklik yok")
    imgui.pop_style_color()
    imgui.same_line()
    avail = imgui.get_content_region_avail().x
    btn_w = 90.0
    if avail > btn_w * 2 + 12:
        imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + avail - btn_w * 2 - 12)
    imgui.begin_disabled(not dirty)
    if imgui.button("Apply", imgui.ImVec2(btn_w, 0)):
        on_apply()
    imgui.end_disabled()
    imgui.same_line()
    imgui.begin_disabled(not dirty)
    if imgui.button("Reset", imgui.ImVec2(btn_w, 0)):
        on_reset()
    imgui.end_disabled()
    imgui.pop_style_var()


class PanelBase:
    __abstract__ = True
    panel_name: str | None = None
    title: str = ""
    category: Category = Category.TOOLS
    quick: bool = False
    menu_label: str | None = None
    icon: str | None = None
    shortcut: str | None = None
    context: tuple[str, ...] = ()

    app = None
    visible: bool = False
    width: int = 480
    height: int = 600
    pos_first_use: tuple[float, float] | None = (20.0, 20.0)
    default_pos: tuple[float, float] | None = (20.0, 20.0)

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__dict__.get("panel_name"):
            cls.__abstract__ = False

    def __init__(self, app=None, **overrides):
        self.app = app
        self.visible = False
        for k, v in overrides.items():
            setattr(self, k, v)

    def open(self, **kw) -> None:
        self.visible = True

    def close(self) -> None:
        self.visible = False

    def set_context(self, ctx: dict) -> None:
        for key in self.context:
            if key in ctx:
                setattr(self, key, ctx[key])
        self._on_context_ready()

    def _on_context_ready(self) -> None:
        pass

    def draw(self) -> None:
        if not self.visible:
            return
        imgui.set_next_window_size(imgui.ImVec2(self.width, self.height), imgui.Cond_.first_use_ever)
        if self.pos_first_use:
            imgui.set_next_window_pos(imgui.ImVec2(*self.pos_first_use), imgui.Cond_.first_use_ever)
        expanded, opened = imgui.begin(f"{self.title}###{self.panel_name or id(self)}", True)
        if not opened:
            imgui.end()
            self.close()
            return
        if expanded:
            self.draw_content()
        imgui.end()

    def draw_content(self) -> None:
        pass

    def _resolve_project(self):
        if self.app is None:
            return None
        return getattr(self.app, "draft_project", None) or getattr(self.app, "current_project", None)

    def section_label(self, text: str) -> None:
        imgui.text_colored(imgui.ImVec4(0.7, 0.8, 0.9, 1.0), text)

    def status_line(self, text: str, kind: str = "info") -> None:
        imgui.text_colored(_STATUS_COLORS.get(kind, _DEFAULT_STATUS_COLOR), text)