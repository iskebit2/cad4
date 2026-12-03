# app/commands/visibility.py
from __future__ import annotations

from dataclasses import dataclass

from app.commands.base import CommandResult
from app.commands.registry import command
from core.selection_policy import SelectionMode


@dataclass
class Hide:
    uids: list[int] | None = None


@dataclass
class ShowAll:
    pass


@dataclass
class ToggleLoadsVisible:
    enabled: bool | None = None


@dataclass
class ToggleShow:
    key: str = ""
    enabled: bool | None = None


@dataclass
class ShowAllKeys:
    pass


@dataclass
class HideAllKeys:
    keep_core: bool = True


@dataclass
class ToggleScene:
    enabled: bool | None = None


@dataclass
class ToggleGrid:
    enabled: bool | None = None


@dataclass
class TogglePolygon:
    enabled: bool | None = None


@dataclass
class ToggleLines:
    enabled: bool | None = None


@dataclass
class ToggleArea:
    enabled: bool | None = None


@dataclass
class ToggleFrame:
    enabled: bool | None = None


@dataclass
class ToggleLink:
    enabled: bool | None = None


@dataclass
class ToggleNode:
    enabled: bool | None = None


@dataclass
class ToggleRestraint:
    enabled: bool | None = None


@dataclass
class ToggleInteraction:
    enabled: bool | None = None


@dataclass
class ToggleSnap:
    enabled: bool | None = None


@dataclass
class ToggleToolPreview:
    enabled: bool | None = None


@dataclass
class TogglePlanePreview:
    enabled: bool | None = None


@dataclass
class TogglePresentationAny:
    enabled: bool | None = None


@dataclass
class ToggleLoads:
    enabled: bool | None = None


@dataclass
class ToggleZones:
    enabled: bool | None = None


@dataclass
class ToggleWindVector:
    enabled: bool | None = None


@dataclass
class ToggleLabels:
    enabled: bool | None = None


@dataclass
class ToggleGridLabels:
    enabled: bool | None = None


@dataclass
class ToggleSelectedLabels:
    enabled: bool | None = None


@dataclass
class ToggleGlobalAxis:
    enabled: bool | None = None


_VALID_SHOW_KEYS = frozenset({
    "scene", "grid", "polygon", "lines", "area", "frame", "link",
    "node", "restraint", "interaction", "snap", "tool_preview",
    "plane_preview", "presentation_any", "loads", "zones",
    "wind_vector", "labels", "grid_labels", "selected_labels",
    "global_axis", "local_axes",
})


def _apply_show_toggle(app, key: str, enabled: bool | None, label: str = "") -> CommandResult:
    ok, state = app.visibility_service.set_show_key(key, enabled)
    if not ok:
        return CommandResult(handled=False, message=f"'{key}' güncellenemedi.")
    display = label or key
    return CommandResult(handled=True, message=f"{display}: {'Açık' if state else 'Kapalı'}")


@command(Hide)
def _hide(app, cmd: Hide) -> CommandResult:
    uids = cmd.uids
    if not uids and app.engine and app.engine.sel_mgr:
        uids = [
            uid for e in app.engine.sel_mgr.get_selected()
            if (uid := getattr(e, "unique_id", None)) is not None
        ]
    if not uids:
        return CommandResult(handled=False, message="Gizlenecek eleman yok (seçim boş).", level="warn")
    if not app.visibility_service.hide(uids):
        return CommandResult(handled=False, message="Model hazır değil.")
    if app.engine:
        if hasattr(app.engine, "clear_hover"):
            app.engine.clear_hover()
        if app.engine.sel_mgr:
            hidden_set = set(uids)
            remaining = [
                e for e in app.engine.sel_mgr.get_selected()
                if getattr(e, "unique_id", None) not in hidden_set
            ]
            app.engine.sel_mgr.select_multiple(remaining, mode=SelectionMode.REPLACE)
    return CommandResult(handled=True, geometry_dirty=True, message=f"{len(uids)} eleman gizlendi.")


@command(ShowAll)
def _show_all(app, cmd: ShowAll) -> CommandResult:
    app.visibility_service.show_all()
    if app.engine and hasattr(app.engine, "clear_hover"):
        app.engine.clear_hover()
    return CommandResult(handled=True, geometry_dirty=True, message="Tüm elemanlar görünür.")


@command(ToggleLoadsVisible)
def _toggle_loads_visible(app, cmd: ToggleLoadsVisible) -> CommandResult:
    state = app.visibility_service.toggle_loads_visible(cmd.enabled)
    return CommandResult(handled=True, message=f"Yük görünürlüğü: {'Açık' if state else 'Kapalı'}")


@command(ToggleShow)
def _toggle_show(app, cmd: ToggleShow) -> CommandResult:
    key = (cmd.key or "").strip()
    if not key or key not in _VALID_SHOW_KEYS:
        return CommandResult(handled=False, message=f"Geçersiz anahtar: '{key}'", level="warn")
    return _apply_show_toggle(app, key, cmd.enabled)


@command(ShowAllKeys)
def _show_all_keys(app, cmd: ShowAllKeys) -> CommandResult:
    if not app.visibility_service.set_all_keys(True):
        return CommandResult(handled=False, message="Engine hazır değil.")
    return CommandResult(handled=True, message="Tüm görünürlük açıldı.")


@command(HideAllKeys)
def _hide_all_keys(app, cmd: HideAllKeys) -> CommandResult:
    if not app.visibility_service.set_all_keys(False, keep_core=cmd.keep_core):
        return CommandResult(handled=False, message="Engine hazır değil.")
    return CommandResult(handled=True, message="Tüm görünürlük kapatıldı.")


_KEY_SPECS: list[tuple[type, str, str]] = [
    (ToggleScene, "scene", "Sahne"),
    (ToggleGrid, "grid", "Grid"),
    (TogglePolygon, "polygon", "Polygon"),
    (ToggleLines, "lines", "Çizgiler"),
    (ToggleArea, "area", "Area"),
    (ToggleFrame, "frame", "Frame"),
    (ToggleLink, "link", "Link"),
    (ToggleNode, "node", "Node"),
    (ToggleRestraint, "restraint", "Mesnet"),
    (ToggleInteraction, "interaction", "Etkileşim"),
    (ToggleSnap, "snap", "Snap"),
    (ToggleToolPreview, "tool_preview", "Araç Önizleme"),
    (TogglePlanePreview, "plane_preview", "Düzlem Önizleme"),
    (TogglePresentationAny, "presentation_any", "Sunum"),
    (ToggleLoads, "loads", "Yükler"),
    (ToggleZones, "zones", "Zone'lar"),
    (ToggleWindVector, "wind_vector", "Rüzgar Vektörü"),
    (ToggleLabels, "labels", "Etiketler"),
    (ToggleGridLabels, "grid_labels", "Grid Etiketleri"),
    (ToggleSelectedLabels, "selected_labels", "Seçili Etiketler"),
    (ToggleGlobalAxis, "global_axis", "Global Eksen"),
]


def _register_key_command(cmd_cls: type, key: str, label: str) -> None:
    @command(cmd_cls)
    def _handler(app, cmd) -> CommandResult:
        return _apply_show_toggle(app, key, cmd.enabled, label)


for _cls, _key, _lbl in _KEY_SPECS:
    _register_key_command(_cls, _key, _lbl)