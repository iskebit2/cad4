# ui/helpers/panel_actions.py
from __future__ import annotations

from collections.abc import Callable

from imgui_bundle import imgui


def draw_apply_bar(
    dirty: bool,
    on_apply: Callable[[], None],
    on_reset: Callable[[], None],
) -> None:
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(6, 4))
    color = (1.0, 0.75, 0.3, 1.0) if dirty else (0.6, 0.6, 0.6, 1.0)
    imgui.push_style_color(imgui.Col_.text, imgui.ImVec4(*color))
    imgui.text("● Değişiklik var" if dirty else "○ Değişiklik yok")
    imgui.pop_style_color()
    imgui.same_line()
    available = imgui.get_content_region_avail().x
    button_width = 90.0
    if available > button_width * 2 + 12:
        imgui.set_cursor_pos_x(
            imgui.get_cursor_pos_x() + available - button_width * 2 - 12
        )
    imgui.begin_disabled(not dirty)
    if imgui.button("Apply", imgui.ImVec2(button_width, 0)):
        on_apply()
    imgui.end_disabled()
    imgui.same_line()
    imgui.begin_disabled(not dirty)
    if imgui.button("Reset", imgui.ImVec2(button_width, 0)):
        on_reset()
    imgui.end_disabled()
    imgui.pop_style_var()


def action_button(label: str, width: float = 80, enabled: bool = True) -> bool:
    if not enabled:
        imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(0.3, 0.3, 0.3, 1.0))
    clicked = imgui.button(label, imgui.ImVec2(width, 0))
    if not enabled:
        imgui.pop_style_color()
    return clicked and enabled
