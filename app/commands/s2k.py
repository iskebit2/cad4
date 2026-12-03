# app/commands/s2k.py
from __future__ import annotations

from dataclasses import dataclass

from app.commands.base import CommandResult
from app.commands.panels import OpenPanel
from app.commands.registry import command


@dataclass
class ImportS2K:
    path: str = ""
    mode: str = "import"


@dataclass
class ExportS2K:
    path: str = ""


@command(ImportS2K)
def _import_s2k(app, cmd: ImportS2K) -> CommandResult:
    if cmd.path:
        return CommandResult(handled=False, message="S2K import bağlı değil", level="warn")
    return CommandResult(
        handled=True,
        followup=OpenPanel("s2k_panel"),
        message="S2K panelinden içe alın.",
    )


@command(ExportS2K)
def _export_s2k(app, cmd: ExportS2K) -> CommandResult:
    if cmd.path:
        return CommandResult(handled=False, message="S2K export bağlı değil", level="warn")
    return CommandResult(
        handled=True,
        followup=OpenPanel("s2k_panel"),
        message="S2K panelinden dışa verin.",
    )