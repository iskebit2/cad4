# app/commands/s2k.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.commands.base import CommandMeta, CommandResult
from app.commands.panels import OpenPanel
from app.commands.registry import command, factory
from app.services.s2k_service import S2KService
from app.settings.categories import Category


@dataclass
class ImportS2K:
    path: str = ""
    selected_tables: tuple[str, ...] | list[str] | None = None
    parser: Any = None
    tables: dict[str, Any] | None = None


@dataclass
class ExportS2K:
    path: str = ""
    scope: str = "all"
    text: str | None = None


def _get_s2k_service(app) -> S2KService:
    svc = getattr(app, "s2k_service", None)
    return svc if svc is not None else S2KService(app)


@command(
    ImportS2K,
    CommandMeta(
        label="S2K İçe Aktar...",
        icon="log-in",
        category=Category.FILE,
        default_shortcut="F11",
        quick=True,
        tooltip="SAP2000 (.s2k) modelini içe aktar",
        visible_in_ui=True,
    ),
)
def _import_s2k(app, cmd: ImportS2K) -> CommandResult:
    if not cmd.path and cmd.parser is None:
        return CommandResult(
            handled=True,
            followup=OpenPanel("s2k_panel"),
            message="S2K panelinden içe alın.",
        )

    svc = _get_s2k_service(app)
    try:
        report = svc.build_project(
            cmd.path,
            parser=cmd.parser,
            tables=cmd.tables,
            selected_tables=cmd.selected_tables,
        )
    except Exception as exc:
        return CommandResult(
            handled=False,
            message=f"S2K import hatası: {exc}",
            level="error",
        )

    app.project_service.replace(report.project, path=None, model_text=report.label)
    return CommandResult(
        handled=True,
        project_dirty=True,
        message=f"S2K içe aktarıldı ({report.summary}).",
    )


@command(
    ExportS2K,
    CommandMeta(
        label="S2K Dışa Aktar...",
        icon="log-out",
        category=Category.FILE,
        quick=False,
        tooltip="Aktif modeli SAP2000 (.s2k) olarak dışa aktar",
        visible_in_ui=True,
    ),
)
def _export_s2k(app, cmd: ExportS2K) -> CommandResult:
    if not cmd.path:
        return CommandResult(
            handled=True,
            followup=OpenPanel("s2k_panel"),
            message="S2K panelinden dışa verin.",
        )

    svc = _get_s2k_service(app)
    try:
        saved = svc.export_to_file(cmd.path, scope=cmd.scope, text=cmd.text)
    except Exception as exc:
        return CommandResult(
            handled=False,
            message=f"S2K export hatası: {exc}",
            level="error",
        )

    return CommandResult(
        handled=True,
        message=f"S2K dışa aktarıldı: {saved}",
    )


@factory("import_s2k")
def _f_import_s2k(args: list[str]):
    return ImportS2K(" ".join(args) if args else "")


@factory("export_s2k")
def _f_export_s2k(args: list[str]):
    return ExportS2K(" ".join(args) if args else "")