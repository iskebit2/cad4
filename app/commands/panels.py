# app/commands/panels.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.commands.base import CommandResult
from app.commands.registry import command, factory


@dataclass
class TogglePanel:
    name: str = ""


@dataclass
class OpenPanel:
    name: str = ""
    kwargs: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClosePanel:
    name: str = ""


@dataclass
class OpenInspector:
    pass


@dataclass
class HoverChanged:
    pick_id: int = 0


@dataclass
class ReloadToolbarLayout:
    pass


@dataclass
class ResetToolbarLayout:
    pass


@dataclass
class SaveToolbarLayout:
    pass

@dataclass
class ExecuteAction:
    target: Any
    action_label: str
    payload: Any = None

@command(ExecuteAction)
def _execute_action(app, cmd: ExecuteAction) -> CommandResult:
    print("ExecuteAction def _execute_action yazılacak")

@command(TogglePanel)
def _toggle_panel(app, cmd: TogglePanel) -> CommandResult:
    reg = getattr(app, "panel_registry", None)
    if reg is None:
        return CommandResult(handled=False)
    spec = reg.get(cmd.name)
    if spec is None:
        return CommandResult(handled=True, message=f"Panel bulunamadı: {cmd.name}", level="warn")
    state = reg.toggle(cmd.name)
    if state is None:
        return CommandResult(handled=True, message=f"Panel instance yok: {cmd.name}", level="warn")
    action = "açıldı" if state else "kapatıldı"
    return CommandResult(handled=True, message=f"Panel {action}: {spec.title}")


@command(OpenPanel)
def _open_panel(app, cmd: OpenPanel) -> CommandResult:
    reg = getattr(app, "panel_registry", None)
    if reg is None:
        return CommandResult(handled=False)
    spec = reg.get(cmd.name)
    if spec is None:
        return CommandResult(handled=True, message=f"Panel bulunamadı: {cmd.name}", level="warn")
    try:
        opened = reg.open(cmd.name, **(cmd.kwargs or {}))
    except TypeError as exc:
        return CommandResult(handled=True, message=f"Panel argüman hatası ({cmd.name}): {exc}", level="error")
    if not opened:
        return CommandResult(handled=True, message=f"Panel açılamadı: {cmd.name}", level="warn")
    return CommandResult(handled=True, message=f"Panel açıldı: {spec.title}")


@command(ClosePanel)
def _close_panel(app, cmd: ClosePanel) -> CommandResult:
    reg = getattr(app, "panel_registry", None)
    if reg is None:
        return CommandResult(handled=False)
    if not reg.close(cmd.name):
        return CommandResult(handled=True, message=f"Panel yok: {cmd.name}", level="warn")
    return CommandResult(handled=True, message=f"Panel kapatıldı: {cmd.name}")


@command(OpenInspector)
def _open_inspector(app, cmd: OpenInspector) -> CommandResult:
    ui = getattr(app, "ui", None)
    reg = getattr(app, "panel_registry", None)
    inspector = getattr(ui, "inspector", None) if ui is not None else None
    if inspector is None and reg is not None:
        inspector = reg.instance("inspector_panel")
        if ui is not None and inspector is not None:
            ui.inspector = inspector
    if inspector is None:
        inspector = getattr(app, "inspector", None)
    if inspector is None:
        return CommandResult(handled=False, message="Inspector yok", level="warn")

    if ui is not None and hasattr(ui, "prepare_panel"):
        ui.prepare_panel("inspector_panel", inspector)

    if getattr(app, "engine", None) and getattr(app.engine, "sel_mgr", None):
        inspector.set_selection(list(app.engine.sel_mgr.get_selected()))
    inspector.open()
    return CommandResult(handled=True)


@command(HoverChanged)
def _hover_changed(app, cmd: HoverChanged) -> CommandResult:
    eng = getattr(app, "engine", None)
    reg = getattr(app, "panel_registry", None)
    if eng is None or eng.hover is None or reg is None:
        return CommandResult(handled=True)
    for _spec, panel in reg.visible_instances():
        hook = getattr(panel, "on_hover_changed", None)
        if callable(hook):
            hook(eng.hover.element_id, eng.hover.element)
    return CommandResult(handled=True)


@command(ReloadToolbarLayout)
def _reload_toolbar(app, cmd: ReloadToolbarLayout) -> CommandResult:
    toolbar = getattr(getattr(app, "ui", None), "toolbar", None)
    if toolbar is None:
        return CommandResult(handled=False)
    toolbar.reload_layout()
    return CommandResult(handled=True, message="Toolbar yeniden yüklendi")


@command(ResetToolbarLayout)
def _reset_toolbar(app, cmd: ResetToolbarLayout) -> CommandResult:
    toolbar = getattr(getattr(app, "ui", None), "toolbar", None)
    if toolbar is None:
        return CommandResult(handled=False)
    toolbar.reset_layout()
    return CommandResult(handled=True, message="Toolbar sıfırlandı")


@command(SaveToolbarLayout)
def _save_toolbar(app, cmd: SaveToolbarLayout) -> CommandResult:
    toolbar = getattr(getattr(app, "ui", None), "toolbar", None)
    if toolbar is None:
        return CommandResult(handled=False)
    toolbar.save_layout()
    return CommandResult(handled=True, message="Toolbar kaydedildi")


@factory("panel")
def _f_panel(args: list[str]):
    if len(args) != 1:
        return None
    return TogglePanel(name=args[0].lower())