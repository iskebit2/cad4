# app/commands/plane_commands.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, factory
from app.settings.categories import Category


@dataclass
class CreatePlane:
    name: str = ""
    origin: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    normal: list[float] = field(default_factory=lambda: [0.0, 0.0, 1.0])


@dataclass
class UpdatePlane:
    plane_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class DeletePlane:
    plane_id: str = ""


@dataclass
class SetActiveUCS:
    plane_id: str = ""


@command(
    CreatePlane,
    CommandMeta(
        label="Yeni Düzlem",
        icon="new_plane",
        category=Category.MANAGEMENT,  # Projendeki uygun Category üyesini kullanabilirsin
        quick=True,
        tooltip="Yeni çalışma düzlemi oluştur",
        visible_in_ui=True,
    ),
)
def _create_plane(app, cmd: CreatePlane) -> CommandResult:
    plane = app.plane_service.create_plane(
        name=cmd.name or None,
        origin=cmd.origin,
        normal=cmd.normal,
    )
    return CommandResult(
        handled=True,
        project_dirty=True,
        message=f"Düzlem oluşturuldu: {plane.name}",
    )


@command(
    UpdatePlane,
    CommandMeta(
        label="Düzlemi Güncelle",
        icon="edit_plane",
        category=Category.MANAGEMENT,
        tooltip="Seçili düzlem özelliklerini uygula",
        visible_in_ui=False,  # Panel üzerinden tetiklenir
    ),
)
def _update_plane(app, cmd: UpdatePlane) -> CommandResult:
    if not cmd.plane_id:
        return CommandResult(handled=False, message="Düzlem ID belirtilmedi.", level="warn")

    updated = app.plane_service.update_plane(cmd.plane_id, cmd.payload)
    if not updated:
        return CommandResult(handled=False, message=f"Düzlem bulunamadı: {cmd.plane_id}", level="warn")

    return CommandResult(
        handled=True,
        project_dirty=True,
        message=f"Düzlem güncellendi: {updated.name}",
    )


@command(
    DeletePlane,
    CommandMeta(
        label="Düzlemi Sil",
        icon="delete_plane",
        category=Category.MANAGEMENT,
        tooltip="Seçili düzlemi sil",
        visible_in_ui=False,
    ),
)
def _delete_plane(app, cmd: DeletePlane) -> CommandResult:
    if not cmd.plane_id:
        return CommandResult(handled=False, message="Silinecek düzlem seçilmedi.", level="warn")

    removed = app.plane_service.delete_plane(cmd.plane_id)
    if not removed:
        return CommandResult(handled=False, message=f"Düzlem bulunamadı: {cmd.plane_id}", level="warn")

    return CommandResult(
        handled=True,
        project_dirty=True,
        message=f"Düzlem silindi: {removed.name}",
    )


@command(
    SetActiveUCS,
    CommandMeta(
        label="Aktif UCS Yap",
        icon="set_ucs",
        category=Category.MANAGEMENT,
        tooltip="Seçili düzlemi aktif UCS olarak ata",
        visible_in_ui=False,
    ),
)
def _set_active_ucs(app, cmd: SetActiveUCS) -> CommandResult:
    if not cmd.plane_id:
        return CommandResult(handled=False, message="UCS atanacak düzlem seçilmedi.", level="warn")

    ok = app.plane_service.set_active_ucs(cmd.plane_id)
    if not ok:
        return CommandResult(handled=False, message=f"UCS atanamadı: {cmd.plane_id}", level="warn")

    return CommandResult(
        handled=True,
        project_dirty=True,
        message=f"Aktif UCS güncellendi.",
    )


@factory("create_plane")
def _f_create_plane(args: list[str]):
    return CreatePlane(name=" ".join(args) if args else "")


@factory("delete_plane")
def _f_delete_plane(args: list[str]):
    return DeletePlane(plane_id=args[0]) if args else None


@factory("set_ucs")
def _f_set_active_ucs(args: list[str]):
    return SetActiveUCS(plane_id=args[0]) if args else None