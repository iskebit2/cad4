# app/cad_window.py
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from core.input_codes import key_name as _fallback_key_name
from logging_config import CadLogger

logger = CadLogger.get(__name__)


@runtime_checkable
class WindowProtocol(Protocol):
    width: int
    height: int
    fb_width: int
    fb_height: int
    title: str

    on_resize: Callable[[int, int], None] | None
    on_key: Callable[[int, int, int, int], None] | None
    on_mouse_button: Callable[[int, int, int], None] | None
    on_mouse_move: Callable[[float, float], None] | None
    on_scroll: Callable[[float, float], None] | None
    on_char: Callable[[int], None] | None
    on_focus: Callable[[bool], None] | None

    def set_title(self, title: str) -> None: ...
    def create(self) -> None: ...
    def poll_events(self) -> None: ...
    def swap_buffers(self) -> None: ...
    def request_close(self) -> None: ...
    def should_close(self) -> bool: ...
    def get_time(self) -> float: ...
    def get_clipboard(self) -> str: ...
    def set_clipboard(self, text: str) -> None: ...
    def get_key_name(self, key: int, scancode: int = 0) -> str: ...
    def shutdown(self) -> None: ...


class NullWindow:
    """noGL / Jupyter / Headless ortamlar için GLFW ve OpenGL bağımsız pencere."""

    def __init__(self, width: int = 1280, height: int = 800, title: str = "CAD4 (noGL)") -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.fb_width = self.width
        self.fb_height = self.height
        self.title = title
        self.window = None

        self._should_close = False
        self._clipboard = ""
        self._t0 = time.perf_counter()

        self.on_resize: Callable[[int, int], None] | None = None
        self.on_key: Callable[[int, int, int, int], None] | None = None
        self.on_mouse_button: Callable[[int, int, int], None] | None = None
        self.on_mouse_move: Callable[[float, float], None] | None = None
        self.on_scroll: Callable[[float, float], None] | None = None
        self.on_char: Callable[[int], None] | None = None
        self.on_focus: Callable[[bool], None] | None = None

    def set_title(self, title: str) -> None:
        self.title = title

    def create(self) -> None:
        logger.info("[NullWindow] noGL pencere hazır: %dx%d", self.fb_width, self.fb_height)

    def resize(self, width: int, height: int) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.fb_width = self.width
        self.fb_height = self.height
        if self.on_resize:
            self.on_resize(self.fb_width, self.fb_height)

    def poll_events(self) -> None:
        pass

    def swap_buffers(self) -> None:
        pass

    def request_close(self) -> None:
        self._should_close = True

    def should_close(self) -> bool:
        return self._should_close

    def get_time(self) -> float:
        return time.perf_counter() - self._t0

    def get_clipboard(self) -> str:
        try:
            from imgui_bundle import imgui
            return imgui.get_clipboard_text() or self._clipboard
        except Exception:
            return self._clipboard

    def set_clipboard(self, text: str) -> None:
        self._clipboard = str(text)
        try:
            from imgui_bundle import imgui
            imgui.set_clipboard_text(self._clipboard)
        except Exception:
            pass

    def get_key_name(self, key: int, scancode: int = 0) -> str:
        return _fallback_key_name(key)

    def shutdown(self) -> None:
        self._should_close = True


class CadWindow:
    """Saf GLFW + OpenGL penceresi. ImGui, UIHost veya CadApp bilmez."""

    def __init__(self, width: int = 1200, height: int = 800, title: str = "CAD4") -> None:
        self.width = width
        self.height = height
        self.title = title
        self.window = None
        self.fb_width = width
        self.fb_height = height
        self._glfw = None
        self._gl_viewport = None

        self.on_resize: Callable[[int, int], None] | None = None
        self.on_key: Callable[[int, int, int, int], None] | None = None
        self.on_mouse_button: Callable[[int, int, int], None] | None = None
        self.on_mouse_move: Callable[[float, float], None] | None = None
        self.on_scroll: Callable[[float, float], None] | None = None
        self.on_char: Callable[[int], None] | None = None
        self.on_focus: Callable[[bool], None] | None = None

    @staticmethod
    def build(
        width: int = 1280,
        height: int = 800,
        title: str = "CAD4",
        *,
        no_gl: bool = False,
    ) -> WindowProtocol:
        if no_gl:
            return NullWindow(width=width, height=height, title=title)
        return CadWindow(width=width, height=height, title=title)

    def _ensure_backends(self):
        if self._glfw is None:
            import glfw
            from OpenGL.GL import glViewport
            self._glfw = glfw
            self._gl_viewport = glViewport
        return self._glfw

    def set_title(self, title: str) -> None:
        self.title = title
        if self.window and self._glfw is not None:
            self._glfw.set_window_title(self.window, title)

    def create(self) -> None:
        glfw = self._ensure_backends()
        if not glfw.init():
            raise RuntimeError("GLFW başlatılamadı")

        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.SAMPLES, 4)
        glfw.window_hint(glfw.VISIBLE, glfw.TRUE)
        glfw.window_hint(glfw.FOCUSED, glfw.TRUE)
        glfw.window_hint(glfw.RESIZABLE, glfw.TRUE)

        self.window = glfw.create_window(self.width, self.height, self.title, None, None)
        if not self.window:
            glfw.terminate()
            raise RuntimeError("GLFW penceresi oluşturulamadı")

        glfw.make_context_current(self.window)
        glfw.swap_interval(1)
        glfw.show_window(self.window)
        glfw.focus_window(self.window)

        self._wire_callbacks()
        glfw.poll_events()
        self.fb_width, self.fb_height = glfw.get_framebuffer_size(self.window)
        logger.info("[CadWindow] Hazır: %dx%d", self.fb_width, self.fb_height)

    def _wire_callbacks(self) -> None:
        glfw = self._glfw
        w = self.window
        glfw.set_framebuffer_size_callback(w, self._cb_resize)
        glfw.set_key_callback(w, self._cb_key)
        glfw.set_mouse_button_callback(w, self._cb_mouse_button)
        glfw.set_cursor_pos_callback(w, self._cb_mouse_move)
        glfw.set_scroll_callback(w, self._cb_scroll)
        glfw.set_char_callback(w, self._cb_char)
        glfw.set_window_focus_callback(w, self._cb_focus)

    def _cb_resize(self, win, w: int, h: int) -> None:
        self.fb_width, self.fb_height = w, h
        if self._gl_viewport is not None:
            self._gl_viewport(0, 0, w, h)
        if self.on_resize:
            self.on_resize(w, h)

    def _cb_key(self, win, key: int, scancode: int, action: int, mods: int) -> None:
        if self.on_key:
            self.on_key(key, scancode, action, mods)

    def _cb_mouse_button(self, win, button: int, action: int, mods: int) -> None:
        if self.on_mouse_button:
            self.on_mouse_button(button, action, mods)

    def _cb_mouse_move(self, win, x: float, y: float) -> None:
        if self.on_mouse_move:
            self.on_mouse_move(x, y)

    def _cb_scroll(self, win, xoff: float, yoff: float) -> None:
        if self.on_scroll:
            self.on_scroll(xoff, yoff)

    def _cb_char(self, win, codepoint: int) -> None:
        if self.on_char:
            self.on_char(codepoint)

    def _cb_focus(self, win, focused: bool) -> None:
        if self.on_focus:
            self.on_focus(bool(focused))

    def poll_events(self) -> None:
        if self._glfw is not None:
            self._glfw.poll_events()

    def swap_buffers(self) -> None:
        if self._glfw is not None and self.window is not None:
            self._glfw.swap_buffers(self.window)

    def request_close(self) -> None:
        if self._glfw is not None and self.window is not None:
            self._glfw.set_window_should_close(self.window, True)

    def should_close(self) -> bool:
        if self._glfw is None or self.window is None:
            return True
        return bool(self._glfw.window_should_close(self.window))

    def get_time(self) -> float:
        if self._glfw is not None:
            return float(self._glfw.get_time())
        return time.perf_counter()

    def get_clipboard(self) -> str:
        if self._glfw is not None and self.window is not None:
            val = self._glfw.get_clipboard_string(self.window)
            if isinstance(val, bytes):
                return val.decode("utf-8", errors="replace")
            return val or ""
        return ""

    def set_clipboard(self, text: str) -> None:
        if self._glfw is not None and self.window is not None:
            self._glfw.set_clipboard_string(self.window, str(text))

    def get_key_name(self, key: int, scancode: int = 0) -> str:
        if self._glfw is not None:
            name = self._glfw.get_key_name(key, scancode)
            if name:
                return str(name)
        return _fallback_key_name(key)

    def shutdown(self) -> None:
        if self._glfw is not None:
            if self.window:
                self._glfw.destroy_window(self.window)
                self.window = None
            self._glfw.terminate()