# app/services/input_service.py
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterable

from imgui_bundle import imgui

from logging_config import CadLogger

if TYPE_CHECKING:
    from app.cad_app import CadApp
    from viewport.viewport_panel import ViewportPanel

logger = CadLogger.get(__name__)


class InputService:
    """ImGui girdisini engine input sistemine köprüler.

    UIHost yalnızca `forward_viewport_pointer(panels, last_active_name)` çağırır;
    dispatch mantığı burada. Dönen değer güncel aktif viewport adıdır.
    """

    def __init__(self, app: "CadApp") -> None:
        self.app = app

    # ------------------------------------------------------------------
    def set_active_viewport(self, name: str) -> None:
        vm = self.app.viewport_manager
        if vm is not None and vm.get(name) is not None:
            vm.set_active(name)

    # ------------------------------------------------------------------
    def forward_viewport_pointer(
        self,
        panels: Iterable["ViewportPanel"],
        last_active_name: str | None,
    ) -> str | None:
        eng = self.app.engine
        vm = self.app.viewport_manager
        if eng is None or vm is None:
            return last_active_name

        panels = list(panels)
        if not panels:
            return last_active_name

        io = imgui.get_io()
        state = eng.input.state
        state.modifiers = (
            (1 if io.key_shift else 0)
            | (2 if io.key_ctrl else 0)
            | (4 if io.key_alt else 0)
            | (8 if io.key_super else 0)
        )

        target = next((p for p in panels if getattr(p, "_is_hovered", False)), None)
        if target is None and (io.mouse_down[0] or io.mouse_down[1] or io.mouse_down[2]):
            if last_active_name:
                target = next(
                    (p for p in panels if p.viewport_name == last_active_name),
                    None,
                )
        if target is None:
            return last_active_name

        if last_active_name != target.viewport_name:
            self.set_active_viewport(target.viewport_name)
            last_active_name = target.viewport_name

        vp = vm.get(target.viewport_name)
        if vp is None:
            return last_active_name

        mouse = imgui.get_mouse_pos()
        item_min = getattr(target, "_item_min", None)
        if item_min is None:
            return last_active_name
        x_px = int(mouse.x - item_min.x)
        y_px = int(mouse.y - item_min.y)

        state.mouse_pos.x = float(x_px)
        state.mouse_pos.y = float(y_px)
        state.buttons[0] = bool(imgui.is_mouse_down(imgui.MouseButton_.left))
        state.buttons[1] = bool(imgui.is_mouse_down(imgui.MouseButton_.right))
        state.buttons[2] = bool(imgui.is_mouse_down(imgui.MouseButton_.middle))

        hovered = bool(getattr(target, "_is_hovered", False))

        if hovered:
            eng.set_viewport_pointer(vp, x_px, y_px)
            eng.input.dispatch_move(
                x_px, y_px,
                float(io.mouse_delta.x), float(io.mouse_delta.y),
            )

        for btn_id, imgui_btn in (
            (0, imgui.MouseButton_.left),
            (2, imgui.MouseButton_.middle),
            (1, imgui.MouseButton_.right),
        ):
            if hovered and imgui.is_mouse_clicked(imgui_btn):
                eng.input.dispatch_click(x_px, y_px, btn_id)
            if imgui.is_mouse_released(imgui_btn):
                eng.input.dispatch_release(x_px, y_px, btn_id)

        if hovered:
            wheel = float(io.mouse_wheel)
            if wheel != 0.0:
                eng.input.dispatch_scroll(wheel)
                io.mouse_wheel = 0.0

        return last_active_name