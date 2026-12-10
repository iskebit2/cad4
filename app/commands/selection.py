# app/commands/selection.py
from __future__ import annotations

from dataclasses import dataclass, field

from app.commands.base import CommandResult
from app.commands.registry import command, factory


@dataclass
class ClearSelection:
    pass


@dataclass
class SelectElements:
    uids: list[int] = field(default_factory=list)
    mode: str = "replace"


@dataclass
class ShowOnly:
    uids: list[int] | None = None


@dataclass
class HideElements:
    uids: list[int] = field(default_factory=list)


@dataclass
class ShowEntireModel:
    pass


def _get_sel_mgr(app):
    sel_mgr = getattr(app, "sel_mgr", None)
    if sel_mgr is not None:
        return sel_mgr
    eng = getattr(app, "engine", None)
    return getattr(eng, "sel_mgr", None) if eng is not None else None


@command(ClearSelection)
def _clear_selection(app, cmd: ClearSelection) -> CommandResult:
    sel_mgr = _get_sel_mgr(app)
    if sel_mgr is not None:
        sel_mgr.clear()
    return CommandResult(handled=True)


@command(SelectElements)
def _select_elements(app, cmd: SelectElements) -> CommandResult:
    sel_mgr = _get_sel_mgr(app)
    proj = getattr(app, "current_project", None)
    if sel_mgr is None or proj is None:
        return CommandResult(handled=False)

    from core.selection_policy import SelectionMode
    if hasattr(sel_mgr, "bind_model"):
        sel_mgr.bind_model(proj.math_model, proj.scene)

    els = [sel_mgr.find_element_by_id(u) for u in cmd.uids]
    els = [e for e in els if e is not None]
    if cmd.mode == "replace":
        sel_mgr.select_multiple(els, mode=SelectionMode.REPLACE)
    elif cmd.mode == "add":
        for e in els:
            sel_mgr.select(e, additive=True)
    else:
        for e in els:
            if sel_mgr.is_selected(e):
                sel_mgr.select(e, additive=True)
    return CommandResult(handled=True, message=f"{len(els)} seçildi")


@command(ShowOnly)
def _show_only(app, cmd: ShowOnly) -> CommandResult:
    uids = cmd.uids
    if uids is None and app.engine and app.engine.sel_mgr:
        uids = [getattr(e, "unique_id", None) for e in app.engine.sel_mgr.get_selected()]
        uids = [u for u in uids if u is not None]
    if not uids:
        return CommandResult(handled=True, message="Gösterilecek eleman yok", level="warn")
    if not app.visibility_service.show_only(uids):
        return CommandResult(handled=True, message="Güncellenemedi", level="warn")
    if app.engine:
        app.engine.clear_hover()
    return CommandResult(handled=True, geometry_dirty=True, message=f"{len(uids)} izole edildi")


@command(HideElements)
def _hide_elements(app, cmd: HideElements) -> CommandResult:
    if not cmd.uids:
        return CommandResult(handled=True, message="Gizlenecek eleman yok", level="warn")
    if not app.visibility_service.hide(cmd.uids):
        return CommandResult(handled=True, message="Gizlenemedi", level="warn")
    if app.engine:
        app.engine.clear_hover()
    return CommandResult(handled=True, geometry_dirty=True, message=f"{len(cmd.uids)} gizlendi")


@command(ShowEntireModel)
def _show_entire_model(app, cmd: ShowEntireModel) -> CommandResult:
    app.visibility_service.show_all()
    if app.engine:
        app.engine.clear_hover()
    return CommandResult(handled=True, geometry_dirty=True, message="Tüm model görünür")


def _parse_int_list(args: list[str]) -> list[int] | None:
    if not args:
        return None
    tokens: list[str] = []
    for a in args:
        tokens.extend(x.strip() for x in a.split(",") if x.strip())
    if not tokens or not all(t.lstrip("-").isdigit() for t in tokens):
        return None
    return [int(t) for t in tokens]


@factory("select")
def _f_select(args: list[str]):
    uids = _parse_int_list(args)
    return SelectElements(uids=uids) if uids is not None else None


@factory("hide")
def _f_hide(args: list[str]):
    uids = _parse_int_list(args)
    return HideElements(uids=uids) if uids is not None else None