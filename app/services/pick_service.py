"""Genel amaçlı nokta seçme aracı (Taşı, Kopyala, Döndür, ileride Mirror/Align/Offset).

DrawService ile aynı giriş sözleşmesini (is_active, handle_*, on_*) kullanır; böylece CadApp ve
eng.input.register(...) tarafında aynı şekilde bağlanır.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import glfw

from app.services.snap_query import Point, SnapQueryMixin

logger = logging.getLogger(__name__)


def notify(app: Any, message: str, level: str = "info") -> None:
    ui = getattr(app, "ui", None)
    if ui is not None and hasattr(ui, "push_status"):
        ui.push_status(message, level=level)


@dataclass
class PickTool:
    prompts: list[str]
    on_done: Callable[[list[Point]], None]
    title: str = ""
    on_cancel: Callable[[], None] | None = None
    points: list[Point] = field(default_factory=list)

    @property
    def remaining(self) -> int:
        return len(self.prompts) - len(self.points)

    @property
    def prompt(self) -> str:
        return self.prompts[len(self.points)] if self.remaining > 0 else ""


class PickService(SnapQueryMixin):
    MOVE_THROTTLE = 0.033

    def __init__(self, app: Any = None) -> None:
        self._app = app
        self.tool: PickTool | None = None
        self.hover_node: Point | None = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.mouse_world_pos: Point | None = None
        self._last_move = 0.0
        self._consumed: set[int] = set()

    @property
    def app(self) -> Any:
        return self._app

    @property
    def is_active(self) -> bool:
        return self.tool is not None

    @property
    def points(self) -> list[Point]:
        return self.tool.points if self.tool is not None else []

    def _say(self, message: str, level: str = "info") -> None:
        notify(self._app, message, level)

    def _reset(self) -> PickTool | None:
        tool = self.tool
        self.tool = None
        self.hover_node = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.mouse_world_pos = None
        return tool

    def start(
        self,
        prompts: list[str],
        on_done: Callable[[list[Point]], None],
        title: str = "",
        on_cancel: Callable[[], None] | None = None,
    ) -> None:
        if not prompts:
            raise ValueError("En az bir istem (prompt) gerekli.")
        app = self._app
        draw = getattr(app, "draw_service", None)
        if draw is not None and draw.is_active:
            draw.cancel()
        self._reset()
        self.tool = PickTool(list(prompts), on_done, title=title, on_cancel=on_cancel)
        self._say(f"{title}: {prompts[0]}" if title else prompts[0])

    def cancel(self, silent: bool = False) -> None:
        tool = self._reset()
        if tool is None:
            return
        if tool.on_cancel is not None:
            try:
                tool.on_cancel()
            except Exception:
                logger.exception("[PickService] on_cancel hatası")
        if not silent:
            self._say("İptal edildi.", "warn")

    def feed(self, point: Point) -> bool:
        """Programatik nokta girişi (ileride komut satırından: '10,20,0')."""
        tool = self.tool
        if tool is None:
            return False
        tool.points.append(point)
        if tool.remaining > 0:
            self._say(f"{tool.title}: {tool.prompt}" if tool.title else tool.prompt)
            return True
        done = self._reset()
        try:
            done.on_done(list(done.points))
        except Exception as exc:
            logger.exception("[PickService] on_done hatası")
            self._say(f"{done.title or 'İşlem'} hatası: {exc}", "error")
        return True

    def on_mouse_move(self, x: float, y: float) -> None:
        if self.tool is None:
            return
        now = time.perf_counter()
        if now - self._last_move < self.MOVE_THROTTLE:
            return
        self._last_move = now
        vp = self._active_vp()
        target, is_snap, snap_type = self._query_snap(x, y, vp)
        self.hover_node = target
        self.hover_is_snap = is_snap
        self.hover_snap_type = snap_type
        self.mouse_world_pos = self._screen_to_plane_point(x, y, vp)
        eng = self._engine()
        if eng is not None and hasattr(eng, "update_world_pos"):
            eng.update_world_pos(x, y, vp=vp)

    def on_mouse_click(self, x: float, y: float) -> bool:
        if self.tool is None:
            return False
        vp = self._active_vp()
        target, _, _ = self._query_snap(x, y, vp)
        if target is None:
            target = self._screen_to_plane_point(x, y, vp)
        if target is None:
            return True
        self.feed(target)
        return True

    def on_key_press(self, key) -> bool:
        if self.tool is None:
            return False
        if key == glfw.KEY_ESCAPE:
            self.cancel()
            return True
        if key == glfw.KEY_BACKSPACE and self.tool.points:
            self.tool.points.pop()
            self._say(f"{self.tool.title}: {self.tool.prompt}" if self.tool.title else self.tool.prompt)
            return True
        return False

    def preview_endpoint(self) -> Point | None:
        if self.hover_node is not None:
            return self._to_point(self.hover_node)
        return self.mouse_world_pos

    def handle_click(self, x: float, y: float, button: int) -> bool:
        if self.tool is None:
            return False
        if button == 0:
            self._consumed.add(0)
            self.on_mouse_click(x, y)
            return True
        if button == 1:
            self._consumed.add(1)
            self.cancel()
            return True
        return False

    def handle_release(self, x: float, y: float, button: int) -> bool:
        if button in self._consumed:
            self._consumed.discard(button)
            return True
        return False

    def handle_move(self, x: float, y: float, dx: float, dy: float) -> bool:
        if self.tool is None:
            return False
        if self._navigation_gesture_active():
            return False
        self.on_mouse_move(x, y)
        return True

    def handle_key(self, key, mods) -> bool:
        if mods:
            return False
        return self.on_key_press(key)

    def handle_scroll(self, delta) -> bool:
        return False
