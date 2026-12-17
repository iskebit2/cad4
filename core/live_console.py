# core/live_console.py

from __future__ import annotations

import shlex
import code
import threading

from prompt_toolkit import PromptSession
from prompt_toolkit.patch_stdout import patch_stdout

from app.commands.registry import get_registry


# Sık kullanılan komutlar için kısa adlar.
ALIASES = {
    "2d": "Toggle2D",
    "fit": "FitView",
    "zoom": "ZoomExtents",
    "delete": "DeleteSelected",
    "del": "DeleteSelected",
    "undo": "Undo",
    "redo": "Redo",
    "save": "SaveProject",
    "open": "OpenProject",
    "new": "NewProject",
    "quit": "QuitApp",
    "exit": "QuitApp",
    "q": "QuitApp",
    "refresh": "RefreshGeometry",
}


class LiveConsole:

    def __init__(self, app, cmd):
        self.app = app
        self.cmd = cmd
        self.registry = get_registry()
        self.thread = None
        self._stop_event = threading.Event()
        self._session = None

        self.namespace = {
            "app": app,
            "cmd": cmd,
            "registry": self.registry,
            "project": app.current_project,
            "engine": app.engine,
            "viewport": app.viewport_manager,
        }

        self.names = {}

        # Komut sınıflarını otomatik keşfet.
        for class_name in self.registry.all_types():
            self.names[class_name.lower()] = class_name

        # Factory isimlerini de keşfet.
        for name in self.registry.list_names():
            self.names[name.lower()] = name

        for alias, target in ALIASES.items():
            self.names[alias] = target

    def start(self):
        if self.thread and self.thread.is_alive():
            return

        self._stop_event.clear()

        self.thread = threading.Thread(
            target=self._run,
            name="CAD4-Console",
            daemon=True,
        )
        self.thread.start()

    def _run(self):
        session = PromptSession()
        self._session = session

        print("\nCAD4 Command Line")
        print("Type ? for commands, help <name> for details.")
        print("Python expressions are also supported.\n")

        try:
            with patch_stdout():
                while not self._stop_event.is_set():
                    try:
                        line = session.prompt("CAD4> ").strip()
                    except (EOFError, KeyboardInterrupt):
                        break

                    if self._stop_event.is_set():
                        break

                    if not line:
                        continue

                    try:
                        if not self.execute(line):
                            break
                    except Exception as exc:
                        print(f"ERROR: {exc}")
        finally:
            self._session = None

    def execute(self, line: str) -> bool:
        if line in ("?", "help"):
            self.show_commands()
            return True

        if line == "clear":
            print("\033[2J\033[H", end="")
            return True

        if line.startswith("help "):
            self.show_help(line[5:].strip())
            return True

        try:
            parts = shlex.split(line)
        except ValueError as exc:
            print(f"Syntax error: {exc}")
            return True

        if not parts:
            return True

        name = parts[0].lower()
        args = parts[1:]

        # Önce CAD4 komutlarını ara.
        target = self.names.get(name)

        if target is not None:
            command = self.registry.build(target, args)

            if command is None:
                usage = self.registry.get_usage(target)
                print(f"Usage: {name} {usage}")
                return True

            self.app.put_command(command)
            print(f"OK  {type(command).__name__}")
            return True

        # Komut değilse Python olarak değerlendir.
        try:
            result = eval(line, self.namespace)
            if result is not None:
                print(repr(result))
        except SyntaxError:
            exec(line, self.namespace)
        except Exception as exc:
            print(f"Python error: {exc}")

        return True

    def show_commands(self):
        print("\nCAD4 Commands")
        print("------------------------------")

        for alias, target in sorted(ALIASES.items()):
            print(f"  {alias:<12} {target}")

        print("\nAll registered commands:")
        print("  " + ", ".join(self.registry.list_names()))
        print()

    def show_help(self, name):
        target = self.names.get(name.lower(), name)

        if not self.registry.has(target):
            print(f"Unknown command: {name}")
            return

        usage = self.registry.get_usage(target)
        meta = self.registry.get_meta_by_name(target)

        print(f"\nCommand: {target}")

        if meta:
            print(f"Label:   {meta.label}")
            if meta.tooltip:
                print(f"Info:    {meta.tooltip}")

        if usage:
            print(f"Usage:   {name} {usage}")

        print()

    def stop(self):
        self._stop_event.set()

        # Bekleyen prompt'u da kapat.
        if self._session is not None:
            try:
                if self._session.app.is_running:
                    self._session.app.exit(exception=EOFError)
            except (EOFError, RuntimeError):
                pass

        # Thread'in bitmesini bekle.
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(timeout=2.0)

        if self.thread and not self.thread.is_alive():
            self.thread = None
            self._session = None