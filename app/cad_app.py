# app/cad_app.py
from __future__ import annotations

from queue import Empty, SimpleQueue
from typing import TYPE_CHECKING, Any

import app.commands as cmd
from app.cad_window import NullWindow
from app.commands.base import CommandResult, bind_app
from app.commands.edit_controller import EditController
from app.commands.registry import dispatch
from app.services.analysis_services import AnalysisService
from app.services.draw_service import DrawService
from app.services.input_service import InputService
from app.services.panel_registry import PanelRegistry
from app.services.pick_service import PickService
from app.services.plane_service import PlaneService
from app.services.project_service import ProjectService
from app.services.view_service import ViewService
from app.services.visibility_service import VisibilityService
from app.services.wind_service import WindService
from core.engine import Engine
from core.input_codes import KeyAction
from domain.project import Project
from logging_config import CadLogger
from viewport.viewport_manager import ViewportManager

if TYPE_CHECKING:
    from ui.ui_host import UIHost

logger = CadLogger.get(__name__)


class CadApp:
    def __init__(self, width: int = 1280, height: int = 800) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.running = True
        self.on_quit = None

        self.command_queue: SimpleQueue[Any] = SimpleQueue()
        bind_app(self)

        self.project_service = ProjectService(self)
        self.draw_service = DrawService(self)
        self.input_service = InputService(self)
        self.plane_service = PlaneService(self)
        self.view_service = ViewService(self)
        self.visibility_service = VisibilityService(self)
        self.wind_service = WindService(self)
        self.analysis_service = AnalysisService(self)
        self.pick_service = PickService(self)

        self.engine: Engine | None = None
        self.viewport_manager: ViewportManager | None = None
        self.edit_controller: EditController | None = None
        self.panel_registry = PanelRegistry(self)
        self.ui: UIHost | None = None
        self.window = None

        self._hover_listeners: list[Any] = []
        self._last_mouse_xy: tuple[float, float] | None = None
        self.last_result: CommandResult | None = None

        default_proj = Project.create_default() if hasattr(Project, "create_default") else Project()
        self.project_service.replace(default_proj, path=None, model_text="MODEL: YENİ SAHNE")

    @property
    def _modal(self):
        for svc in (self.pick_service, self.draw_service):
            if svc.is_active:
                return svc
        return None

    @property
    def current_project(self) -> Project | None:
        return self.project_service.project

    @current_project.setter
    def current_project(self, project: Project | None) -> None:
        target = project if project is not None else Project()
        self.project_service.replace(target)

    def init_engine(self, window=None, no_gl: bool = False) -> Engine:
        if window is None and no_gl:
            window = NullWindow(self.width, self.height)
        self.window = window
        if window is not None:
            self.width = max(1, int(window.width))
            self.height = max(1, int(window.height))

        eng = Engine(self.width, self.height, self.command_queue)
        eng.app = self

        if no_gl:
            eng.init_headless()
        else:
            eng.init_gl()

        self.engine = eng

        if not no_gl:
            self.viewport_manager = ViewportManager(eng)
            eng.viewport_manager = self.viewport_manager

        if eng.tools is not None:
            eng.tools.draw_mgr = self.draw_service

        if not no_gl and eng.input is not None:
            eng.input.register(self.draw_service)
            eng.input.register(eng.volume_edit_tool)

        self.edit_controller = (
            eng.tools.edit if eng.tools is not None
            else EditController(eng)
        )

        if eng.input is not None:
            eng.input.register(self.pick_service)

        if eng.hover is not None:
            eng.hover.listeners_present = bool(self._hover_listeners)

        if self.current_project is not None:
            self.project_service._bind_engine_project(self.current_project)

        logger.info("[CadApp] Motor hazır (%s)", "Headless" if no_gl else "OpenGL")
        return eng

    def attach_ui(self, ui_host: "UIHost") -> None:
        self.ui = ui_host

    def tick(self, dt: float = 0.0) -> None:
        self._drain_commands()
        if self.engine is not None:
            self.engine.tick()
        if self.plane_service is not None and hasattr(self.plane_service, "tick"):
            self.plane_service.tick()

    def put_command(self, command: Any) -> None:
        if command is not None:
            logger.debug("[App] %s", command)
            self.command_queue.put(command)

    def execute_command(self, command: Any) -> CommandResult:
        if command is None:
            return CommandResult(handled=False)

        if isinstance(command, cmd.HoverChanged):
            self._notify_hover_listeners(command.pick_id)
            return CommandResult(handled=True)

        result = dispatch(self, command)
        self._process_command_result(result, defer_geometry=False)
        return result

    def _process_command_result(
        self, result: CommandResult, *, defer_geometry: bool = False
    ) -> bool:
        self.last_result = result
        if result.geometry_dirty and not defer_geometry:
            self._sync_geometry()
        if result.project_dirty:
            self.project_service.mark_dirty()
        if result.followup is not None:
            self.put_command(result.followup)
        if result.message and self.ui is not None and hasattr(self.ui, "push_status"):
            self.ui.push_status(result.message, level=result.level)
        return bool(result.geometry_dirty)

    def _drain_commands(self, max_per_frame: int = 64) -> None:
        processed = 0
        geometry_dirty = False

        while processed < max_per_frame:
            try:
                command = self.command_queue.get_nowait()
            except Empty:
                break

            processed += 1
            if isinstance(command, cmd.HoverChanged):
                self._notify_hover_listeners(command.pick_id)
                continue

            result = dispatch(self, command)
            if self._process_command_result(result, defer_geometry=True):
                geometry_dirty = True

        if geometry_dirty:
            self._sync_geometry()

    def notify_project_changed(self, *, applied: bool = True) -> None:
        if applied:
            self._sync_geometry()
            self.project_service.mark_dirty()
        if self.ui is not None and hasattr(self.ui, "on_project_changed"):
            self.ui.on_project_changed()

    def _sync_geometry(self) -> None:
        eng = self.engine
        proj = self.current_project
        if eng is None or proj is None:
            return
        scene = getattr(proj, "scene", None)
        if scene is not None and hasattr(scene, "refresh_bounds"):
            scene.refresh_bounds()
        mm = getattr(proj, "math_model", None)
        if mm is not None and hasattr(mm, "refresh_bounds"):
            mm.refresh_bounds()

        eng.update_geo(proj)

        vm = self.viewport_manager
        if vm is not None:
            vps = vm.viewports
            it = vps.values() if isinstance(vps, dict) else vps
            for vp in it:
                if hasattr(vp, "invalidate"):
                    vp.invalidate()
                if eng.math_model is not None and hasattr(vp, "rebuild_visible_ids"):
                    vp.rebuild_visible_ids(eng.math_model)

    def register_hover_listener(self, listener: Any) -> None:
        if listener not in self._hover_listeners:
            self._hover_listeners.append(listener)
        if self.engine is not None and self.engine.hover is not None:
            self.engine.hover.listeners_present = True

    def unregister_hover_listener(self, listener: Any) -> None:
        if listener in self._hover_listeners:
            self._hover_listeners.remove(listener)
        if self.engine is not None and self.engine.hover is not None:
            self.engine.hover.listeners_present = bool(self._hover_listeners)

    def _notify_hover_listeners(self, pick_id: int) -> None:
        for listener in list(self._hover_listeners):
            if callable(listener):
                listener(pick_id)
            elif hasattr(listener, "on_hover_changed"):
                listener.on_hover_changed(pick_id)

    def resize(self, width: int, height: int) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        if self.engine is not None:
            self.engine.resize(self.width, self.height)

    def render(self) -> None:
        if self.engine is not None and self.viewport_manager is not None:
            self.viewport_manager.render_all()

    def _viewport_at(self, x: float, y: float):
        vm = self.viewport_manager
        if vm is None:
            return None
        if hasattr(vm, "viewport_at"):
            return vm.viewport_at(x, y)
        return getattr(vm, "active", None)

    def on_mouse_move(
        self, x: float, y: float, dx: float | None = None, dy: float | None = None
    ) -> None:
        eng = self.engine
        if eng is None:
            return

        if dx is None or dy is None:
            if self._last_mouse_xy is not None:
                dx = x - self._last_mouse_xy[0]
                dy = y - self._last_mouse_xy[1]
            else:
                dx, dy = 0.0, 0.0
        self._last_mouse_xy = (float(x), float(y))

        vp = self._viewport_at(x, y)
        local_x, local_y = vp.to_local(x, y) if (vp and hasattr(vp, "to_local")) else (x, y)

        modal = self._modal
        if modal is None or not modal.handle_move(local_x, local_y, float(dx), float(dy)):
            if eng.input is not None:
                eng.input.on_mouse_move(local_x, local_y, float(dx), float(dy))

        if vp is not None:
            eng.start_viewport_hover_pick(vp, int(local_x), int(local_y))
        else:
            eng.start_hover_pick(int(x), int(y))

    def on_mouse_button(self, button: int, action: int, mods: int = 0) -> None:
        if self._last_mouse_xy is not None:
            x, y = self._last_mouse_xy
        elif self.engine is not None and self.engine.input is not None:
            mp = self.engine.input.state.mouse_pos
            x, y = float(mp.x), float(mp.y)
        else:
            x, y = 0.0, 0.0

        if action == KeyAction.PRESS:
            self.on_mouse_click(x, y, button, mods)
        elif action == KeyAction.RELEASE:
            self.on_mouse_release(x, y, button, mods)

    def on_mouse_click(self, x: float, y: float, button: int, mods: int = 0) -> None:
        eng = self.engine
        if eng is None:
            return

        vp = self._viewport_at(x, y)
        if vp is not None and self.viewport_manager is not None:
            self.viewport_manager.set_active(vp.name)

        local_x, local_y = vp.to_local(x, y) if (vp and hasattr(vp, "to_local")) else (x, y)

        modal = self._modal
        if modal is not None and modal.handle_click(local_x, local_y, button):
            return
        if eng.input is not None:
            eng.input.on_mouse_button(button, True, mods, local_x, local_y)

    def on_mouse_release(self, x: float, y: float, button: int, mods: int = 0) -> None:
        eng = self.engine
        if eng is None:
            return

        vp = self._viewport_at(x, y)
        local_x, local_y = vp.to_local(x, y) if (vp and hasattr(vp, "to_local")) else (x, y)

        for svc in (self.pick_service, self.draw_service):
            if svc.handle_release(local_x, local_y, button):
                return
        if eng.input is not None:
            eng.input.on_mouse_button(button, False, mods, local_x, local_y)

    def on_mouse_scroll(self, delta_x: float, delta_y: float) -> None:
        eng = self.engine
        if eng is None:
            return
        modal = self._modal
        if modal is not None and modal.handle_scroll(delta_y):
            return
        if eng.input is not None:
            eng.input.on_scroll(delta_x, delta_y)

    def on_key(self, key: int, scancode: int, action: int, mods: int = 0) -> None:
        if action == KeyAction.PRESS:
            self.on_key_press(key, mods)
        elif action == KeyAction.RELEASE:
            self.on_key_release(key, mods)

    def on_key_press(self, key: int, mods: int = 0) -> None:
        modal = self._modal
        if modal is not None and modal.handle_key(key, mods):
            return
        if self.engine is not None and self.engine.input is not None:
            self.engine.input.on_key(key, True, mods)

    def on_key_release(self, key: int, mods: int = 0) -> None:
        if self.engine is not None and self.engine.input is not None:
            self.engine.input.on_key(key, False, mods)

    def request_quit(self) -> None:
        self.running = False
        if callable(self.on_quit):
            self.on_quit()

    def shutdown(self) -> None:
        self.running = False
        if self.pick_service.is_active:
            self.pick_service.cancel(silent=True)
        if self.draw_service.is_active:
            self.draw_service.cancel()
        if self.engine is not None:
            self.engine.cleanup()
            self.engine = None