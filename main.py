from __future__ import annotations

import time
from core.live_console import LiveConsole
from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from OpenGL.GL import GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT, glClear, glClearColor, glViewport
import app.commands as cmd
from app.cad_app import CadApp
from app.cad_window import CadWindow
from logging_config import CadLogger
from ui.ui_host import UIHost

import argparse

import os
os.environ["CAD_LOG_TO_CONSOLE"] = "0"

CadLogger._configure_root_once()

def parse_args():
    parser = argparse.ArgumentParser(description="CAD4")

    parser.add_argument(
        "project",
        nargs="?",
        help="CD4 proje dosyası"
    )

    parser.add_argument("--noGL", action="store_true")
    parser.add_argument("--analyze", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--export", type=str)

    return parser.parse_args()

def main():
    

    args = parse_args()

    

    window = CadWindow(width=1280, height=800, title="CAD4")
    window.create()

    app = CadApp(window.fb_width, window.fb_height)
    app.init_engine(window = window, no_gl=args.noGL)
    app.on_quit = window.request_close

    ui_host = UIHost(app)
    ui_host.init_context()
    imgui_backend = GlfwRenderer(window.window, attach_callbacks=False)
    app.attach_ui(ui_host)

    live_console = LiveConsole(app, cmd)
    live_console.start()
    
    window.on_key = lambda k, s, a, m: (
        imgui_backend.keyboard_callback(window.window, k, s, a, m),
        ui_host.notify_key(k, a, m),
        app.engine.input.on_key(k, a, m),
    )
    window.on_char = lambda cp: imgui_backend.char_callback(window.window, cp)
    window.on_mouse_move = lambda x, y: (
        imgui_backend.mouse_callback(window.window, x, y),
        app.engine.input.on_mouse_move(x, y),
    )
    window.on_mouse_button = lambda b, a, m: (
        imgui_backend.mouse_button_callback(window.window, b, a, m),
        app.engine.input.on_mouse_button(b, a, m),
    )
    window.on_scroll = lambda xo, yo: (
        imgui_backend.scroll_callback(window.window, xo, yo),
        app.engine.input.on_scroll(yo),
    )
    window.on_resize = lambda w, h: app.resize(w, h)

    target_dt = 1.0 / 60.0
    last_time = time.perf_counter()

    if args.project:
        app.put_command(
            cmd.OpenProject(path=args.project)
        )

    if args.analyze:
        # Analiz komutu
        pass

    if args.report:
        # Rapor komutu
        pass

    while not window.should_close():
        now = time.perf_counter()
        dt = now - last_time
        last_time = now

        window.poll_events()
        app.tick(dt)

        glViewport(0, 0, window.fb_width, window.fb_height)
        glClearColor(0.08, 0.10, 0.14, 1.0)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        if app.viewport_manager is not None:
            app.viewport_manager.render_all()

        imgui_backend.process_inputs()
        imgui.new_frame()
        ui_host.draw_frame(dt)
        imgui.render()
        glViewport(0, 0, window.fb_width, window.fb_height)
        imgui_backend.render(imgui.get_draw_data())

        window.swap_buffers()

        elapsed = time.perf_counter() - now
        if elapsed < target_dt:
            time.sleep(target_dt - elapsed)

    imgui_backend.shutdown()
    app.shutdown()
    window.shutdown()
    if live_console:
        live_console.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())