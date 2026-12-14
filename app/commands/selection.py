# app/commands/selection.py
from __future__ import annotations

from dataclasses import dataclass, field

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, factory


@dataclass
class ClearSelection:
    pass


@dataclass
class SelectElements:
    uids: list[int] = field(default_factory=list)
    tokens: list[str] = field(default_factory=list)
    mode: str = "replace"  # "replace" | "add" | "remove" | "toggle"


@dataclass
class SelectByIdPrompt:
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

@dataclass
class GetSelected:
    pass


@command(GetSelected)
def _get_selected(app, cmd: GetSelected) -> CommandResult:
    sel_mgr = _get_sel_mgr(app)
    if sel_mgr is None:
        return CommandResult(handled=False, message="SelectionManager yok.", level="warn")
    items = list(sel_mgr.get_selected())
    if not items:
        return CommandResult(handled=True, message="Seçili nesne yok (0).", level="info")
    summary = ", ".join(
        f"{type(e).__name__}#{getattr(e, 'unique_id', '?')}" for e in items[:30]
    )
    if len(items) > 30:
        summary += f" ... (+{len(items) - 30} daha)"
    return CommandResult(
        handled=True,
        message=f"{len(items)} seçili: {summary}",
        level="info",
    )


@factory("selected")
def _f_selected(_args: list[str]):
    return GetSelected()


@factory("get_selected")
def _f_get_selected(_args: list[str]):
    return GetSelected()

def _get_sel_mgr(app):
    sel_mgr = getattr(app, "sel_mgr", None)
    if sel_mgr is not None:
        return sel_mgr
    eng = getattr(app, "engine", None)
    return getattr(eng, "sel_mgr", None) if eng is not None else None


def _resolve_tokens_to_elements(sel_mgr, proj, uids: list[int], tokens: list[str]) -> list:
    found = []
    seen: set[int] = set()

    def _push(el) -> None:
        if el is None:
            return
        uid = int(getattr(el, "unique_id", id(el)))
        if uid not in seen:
            seen.add(uid)
            found.append(el)

    for u in uids:
        _push(sel_mgr.find_element_by_id(int(u)))

    if tokens:
        label_map: dict[str, list] = {}
        for container in (getattr(proj, "math_model", None), getattr(proj, "scene", None)):
            if container is None:
                continue
            for coll_name in ("nodes", "frames", "areas", "links", "points", "lines", "polygons", "solids"):
                coll = getattr(container, coll_name, None)
                if isinstance(coll, dict):
                    for el in coll.values():
                        lbl = str(getattr(el, "label", "") or "").strip()
                        if lbl:
                            label_map.setdefault(lbl.lower(), []).append(el)

        for raw in tokens:
            tok = raw.strip()
            if not tok:
                continue
            # Aralık desteği: "10-15"
            if "-" in tok and not tok.startswith("-"):
                parts = tok.split("-", 1)
                if parts[0].isdigit() and parts[1].isdigit():
                    a, b = int(parts[0]), int(parts[1])
                    step = 1 if b >= a else -1
                    for u in range(a, b + step, step):
                        _push(sel_mgr.find_element_by_id(u))
                    continue
            if tok.lstrip("-").isdigit():
                _push(sel_mgr.find_element_by_id(int(tok)))
            else:
                for el in label_map.get(tok.lower(), ()):
                    _push(el)

    return found


@command(ClearSelection, CommandMeta(label="Seçimi Temizle", category="Seçim"))
def _clear_selection(app, cmd: ClearSelection) -> CommandResult:
    sel_mgr = _get_sel_mgr(app)
    if sel_mgr is not None:
        sel_mgr.clear()
    return CommandResult(handled=True)


@command(
    SelectByIdPrompt,
    CommandMeta(label="ID / Etiket ile Seç...", category="Seçim"),
)
def _select_by_id_prompt(app, cmd: SelectByIdPrompt) -> CommandResult:
    from app.commands.panels import OpenPanel

    app.put_command(
        OpenPanel(
            name="command_panel",
            kwargs={"prefill": "select ", "focus_input": True},
        )
    )
    return CommandResult(
        handled=True,
        message="Seçilecek ID, aralık (10-20) veya etiket girin (örn: select 12, 15, F3)",
        level="info",
    )


@command(SelectElements)
def _select_elements(app, cmd: SelectElements) -> CommandResult:
    sel_mgr = _get_sel_mgr(app)
    proj = getattr(app, "current_project", None)
    if sel_mgr is None or proj is None:
        return CommandResult(handled=False)

    from core.selection_policy import SelectionMode

    if hasattr(sel_mgr, "bind_model"):
        sel_mgr.bind_model(proj.math_model, proj.scene)

    els = _resolve_tokens_to_elements(sel_mgr, proj, cmd.uids, cmd.tokens)
    if not els:
        return CommandResult(handled=True, message="Eşleşen eleman bulunamadı", level="warn")

    if cmd.mode == "replace":
        sel_mgr.select_multiple(els, mode=SelectionMode.REPLACE)
    elif cmd.mode == "add":
        for e in els:
            sel_mgr.select(e, additive=True)
    elif cmd.mode == "remove":
        for e in els:
            if sel_mgr.is_selected(e):
                sel_mgr.select(e, additive=True)
    else:  # toggle
        for e in els:
            sel_mgr.select(e, additive=True)

    return CommandResult(handled=True, message=f"{len(els)} eleman seçildi", level="success")


@command(ShowOnly, CommandMeta(label="Sadece Seçilileri Göster", category="Görünüm"))
def _show_only(app, cmd: ShowOnly) -> CommandResult:
    uids = cmd.uids
    sel_mgr = _get_sel_mgr(app)
    if uids is None and sel_mgr is not None:
        uids = [getattr(e, "unique_id", None) for e in sel_mgr.get_selected()]
        uids = [u for u in uids if u is not None]
    if not uids:
        return CommandResult(handled=True, message="Gösterilecek eleman yok", level="warn")
    if not app.visibility_service.show_only(uids):
        return CommandResult(handled=True, message="Güncellenemedi", level="warn")
    if app.engine:
        app.engine.clear_hover()
    return CommandResult(handled=True, geometry_dirty=True, message=f"{len(uids)} izole edildi")


@command(HideElements, CommandMeta(label="Seçilileri Gizle", category="Görünüm"))
def _hide_elements(app, cmd: HideElements) -> CommandResult:
    uids = cmd.uids
    sel_mgr = _get_sel_mgr(app)
    if not uids and sel_mgr is not None:
        uids = [getattr(e, "unique_id", None) for e in sel_mgr.get_selected()]
        uids = [u for u in uids if u is not None]
    if not uids:
        return CommandResult(handled=True, message="Gizlenecek eleman yok", level="warn")
    if not app.visibility_service.hide(uids):
        return CommandResult(handled=True, message="Gizlenemedi", level="warn")
    if app.engine:
        app.engine.clear_hover()
    return CommandResult(handled=True, geometry_dirty=True, message=f"{len(uids)} gizlendi")


@command(ShowEntireModel, CommandMeta(label="Tüm Modeli Göster", category="Görünüm"))
def _show_entire_model(app, cmd: ShowEntireModel) -> CommandResult:
    app.visibility_service.show_all()
    if app.engine:
        app.engine.clear_hover()
    return CommandResult(handled=True, geometry_dirty=True, message="Tüm model görünür")


def _split_tokens(args: list[str]) -> list[str]:
    tokens: list[str] = []
    for a in args:
        tokens.extend(x.strip() for x in a.split(",") if x.strip())
    return tokens


def _parse_int_list(args: list[str]) -> list[int] | None:
    tokens = _split_tokens(args)
    if not tokens or not all(t.lstrip("-").isdigit() for t in tokens):
        return None
    return [int(t) for t in tokens]


@factory("select")
def _f_select(args: list[str]):
    tokens = _split_tokens(args)
    if not tokens:
        return SelectByIdPrompt()
    mode = "replace"
    if tokens[0].lower() in ("add", "+"):
        mode, tokens = "add", tokens[1:]
    elif tokens[0].lower() in ("remove", "sub", "-"):
        mode, tokens = "remove", tokens[1:]
    return SelectElements(tokens=tokens, mode=mode) if tokens else None


@factory("hide")
def _f_hide(args: list[str]):
    uids = _parse_int_list(args)
    return HideElements(uids=uids) if uids is not None else None