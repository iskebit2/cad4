# app/commands/project_commands.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, factory
from app.settings.categories import Category
from core.units import UnitSystem
from domain.project import Project


@dataclass
class NewProject:
    pass


@dataclass
class OpenProject:
    path: str = ""


@dataclass
class SaveProject:
    path: str | None = None


@dataclass
class SaveProjectAs:
    path: str = ""


@dataclass
class CloseProject:
    pass


@dataclass
class SetUnitSystem:
    unit_system: Any = None
    reason: str = "ui"


@dataclass
class ReplaceProject:
    project: Any = None
    path: str | None = None
    label: str = ""


@dataclass
class QuitApp:
    pass


def _resolve_unit_system(raw: Any) -> UnitSystem | None:
    if isinstance(raw, UnitSystem):
        return raw
    if not isinstance(raw, str):
        return None
    token = raw.strip()
    if not token:
        return None
    key = token.upper().replace("/", "_").replace(",", "_").replace(" ", "")
    if key in UnitSystem.__members__:
        return UnitSystem[key]
    for member in UnitSystem:
        if member.value.lower() == token.lower():
            return member
    if hasattr(UnitSystem, "from_sap"):
        return UnitSystem.from_sap(token)
    return None


@command(
    NewProject,
    CommandMeta(
        label="Yeni Proje",
        icon="new_project",
        category=Category.FILE,
        default_shortcut="Ctrl+N",
        quick=True,
        tooltip="Yeni boş proje oluştur",
        visible_in_ui=True,
    ),
)
def _new_project(app, cmd: NewProject) -> CommandResult:
    app.project_service.replace(Project(), path=None, model_text="MODEL: YENİ SAHNE")
    return CommandResult(handled=True, project_dirty=False, message="Yeni proje oluşturuldu.")


@command(
    OpenProject,
    CommandMeta(
        label="Proje Aç...",
        icon="open_project",
        category=Category.FILE,
        default_shortcut="Ctrl+O",
        quick=True,
        tooltip="Kayıtlı .cd4 projesini aç",
        visible_in_ui=True,
    ),
)
def _open_project(app, cmd: OpenProject) -> CommandResult:
    if not cmd.path:
        ui = getattr(app, "ui", None)
        if ui is not None and hasattr(ui, "open_open_dialog"):
            ui.open_open_dialog(lambda p: app.put_command(OpenProject(p)) if p else None)
            return CommandResult(handled=True)
        return CommandResult(handled=False, message="Dosya yolu belirtilmedi.", level="warn")
    try:
        app.project_service.load(cmd.path)
    except (OSError, ValueError, KeyError) as exc:
        return CommandResult(handled=False, message=f"Proje açılamadı: {exc}", level="error")
    return CommandResult(handled=True, project_dirty=False, message=f"Proje açıldı: {cmd.path}")


@command(
    SaveProject,
    CommandMeta(
        label="Kaydet",
        icon="save_project",
        category=Category.FILE,
        default_shortcut="Ctrl+S",
        quick=True,
        tooltip="Mevcut projeyi kaydet",
        visible_in_ui=True,
    ),
)
def _save_project(app, cmd: SaveProject) -> CommandResult:
    svc = app.project_service
    if cmd.path:
        saved = svc.save(cmd.path)
        return CommandResult(handled=True, project_dirty=False, message=f"Kaydedildi: {saved}")
    if svc.save_current():
        return CommandResult(handled=True, project_dirty=False, message="Proje kaydedildi.")
    ui = getattr(app, "ui", None)
    if ui is not None and hasattr(ui, "open_save_dialog"):
        ui.open_save_dialog(lambda p: app.put_command(SaveProjectAs(p)))
        return CommandResult(handled=True)
    return CommandResult(handled=False, message="Kayıt yolu yok.", level="warn")


@command(
    SaveProjectAs,
    CommandMeta(
        label="Farklı Kaydet...",
        icon="save_project_as",
        category=Category.FILE,
        default_shortcut="Ctrl+Shift+S",
        quick=False,
        tooltip="Projeyi yeni dosya adıyla kaydet",
        visible_in_ui=True,
    ),
)
def _save_project_as(app, cmd: SaveProjectAs) -> CommandResult:
    if not cmd.path:
        ui = getattr(app, "ui", None)
        if ui is not None and hasattr(ui, "open_save_dialog"):
            ui.open_save_dialog(lambda p: app.put_command(OpenProject(p)) if p else None)
            return CommandResult(handled=True)
        return CommandResult(handled=False, message="Kayıt yolu yok.", level="warn")
    saved = app.project_service.save(cmd.path)
    return CommandResult(handled=True, project_dirty=False, message=f"Farklı kaydedildi: {saved}")


@command(
    CloseProject,
    CommandMeta(
        label="Projeyi Kapat",
        icon="close_project",
        category=Category.FILE,
        default_shortcut="Ctrl+W",
        quick=False,
        tooltip="Aktif projeyi kapat ve sahneyi sıfırla",
        visible_in_ui=True,
    ),
)
def _close_project(app, cmd: CloseProject) -> CommandResult:
    app.project_service.replace(Project(), path=None, model_text="MODEL: BOŞ SAHNE")
    return CommandResult(handled=True, project_dirty=False, message="Proje kapatıldı.")


@command(
    QuitApp,
    CommandMeta(
        label="Çıkış",
        icon="power",
        category=Category.FILE,
        default_shortcut="Alt+F4",
        quick=False,
        tooltip="Uygulamadan çık",
        visible_in_ui=True,
    ),
)
def _quit_app(app, cmd: QuitApp) -> CommandResult:
    if hasattr(app, "request_quit") and callable(app.request_quit):
        app.request_quit()
    else:
        app.running = False
        on_quit = getattr(app, "on_quit", None)
        if callable(on_quit):
            on_quit()
    return CommandResult(handled=True)


@command(ReplaceProject)
def _replace_project(app, cmd: ReplaceProject) -> CommandResult:
    if cmd.project is None:
        return CommandResult(handled=False, message="Proje nesnesi yok.", level="warn")
    if cmd.label:
        app.project_service.replace(cmd.project, path=cmd.path or None, model_text=cmd.label)
    else:
        app.project_service.replace(cmd.project, path=cmd.path or None)
    return CommandResult(handled=True, project_dirty=True, message="Proje güncellendi.")


@command(
    SetUnitSystem,
    CommandMeta(
        label="Birim Sistemi",
        icon="set_unit",
        category=Category.SETTINGS,
        tooltip="Birim sistemini değiştir",
        visible_in_ui=True,
    ),
)
def _set_unit_system(app, cmd: SetUnitSystem) -> CommandResult:
    resolved = _resolve_unit_system(cmd.unit_system)
    if resolved is None:
        return CommandResult(handled=False, message=f"Geçersiz birim: {cmd.unit_system}", level="warn")
    changed = app.project_service.set_unit_system(resolved, reason=cmd.reason)
    return CommandResult(
        handled=True,
        project_dirty=changed,
        message=f"Birim: {resolved.value}" if changed else f"Birim zaten {resolved.value}",
    )


@factory("set_unit")
def _f_set_unit(args: list[str]):
    if not args:
        return None
    resolved = _resolve_unit_system(" ".join(args))
    return SetUnitSystem(resolved) if resolved is not None else None


@factory("open_project")
def _f_open_project(args: list[str]):
    return OpenProject(" ".join(args) if args else "")


@factory("save_project")
def _f_save_project(args: list[str]):
    return SaveProject(" ".join(args) if args else None)


@factory("save_project_as")
def _f_save_project_as(args: list[str]):
    return SaveProjectAs(" ".join(args) if args else "")