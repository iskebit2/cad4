# app/commands/definitions.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.commands.base import CommandResult
from app.commands.registry import command


@dataclass
class AddDefinition:
    container_attr: str = ""
    name: str = ""
    obj: Any = None


@dataclass
class RemoveDefinition:
    container_attr: str = ""
    name: str = ""


@dataclass
class RenameDefinition:
    container_attr: str = ""
    old_name: str = ""
    new_name: str = ""


@dataclass
class UpdateDefinition:
    container_attr: str = ""
    name: str = ""
    changes: dict[str, Any] = field(default_factory=dict)
    new_name: str | None = None


@command(AddDefinition)
def _add_definition(app, cmd: AddDefinition) -> CommandResult:
    container = getattr(app.current_project, cmd.container_attr, None)
    if container is None:
        return CommandResult(handled=False, message="Container yok", level="warn")
    container[cmd.name] = cmd.obj
    return CommandResult(handled=True, project_dirty=True, message=f"{cmd.name} eklendi")


@command(RemoveDefinition)
def _remove_definition(app, cmd: RemoveDefinition) -> CommandResult:
    container = getattr(app.current_project, cmd.container_attr, None)
    if container is None or cmd.name not in container:
        return CommandResult(handled=False, message="Bulunamadı", level="warn")
    container.pop(cmd.name)
    return CommandResult(handled=True, project_dirty=True, message=f"{cmd.name} silindi")


@command(RenameDefinition)
def _rename_definition(app, cmd: RenameDefinition) -> CommandResult:
    container = getattr(app.current_project, cmd.container_attr, None)
    if container is None or cmd.old_name not in container:
        return CommandResult(handled=False, message="Bulunamadı", level="warn")
    if cmd.new_name in container:
        return CommandResult(handled=False, message=f"{cmd.new_name} zaten var", level="warn")
    container[cmd.new_name] = container.pop(cmd.old_name)
    return CommandResult(handled=True, project_dirty=True, message=f"{cmd.old_name} → {cmd.new_name}")


@command(UpdateDefinition)
def _update_definition(app, cmd: UpdateDefinition) -> CommandResult:
    container = getattr(app.current_project, cmd.container_attr, None)
    if container is None or cmd.name not in container:
        return CommandResult(handled=False, message="Bulunamadı", level="warn")
    if cmd.new_name is not None and cmd.new_name != cmd.name and cmd.new_name in container:
        return CommandResult(handled=False, message=f"{cmd.new_name} zaten var", level="warn")
    obj = container[cmd.name]
    for key, value in cmd.changes.items():
        setattr(obj, key, value)
    if cmd.new_name is not None and cmd.new_name != cmd.name:
        container[cmd.new_name] = container.pop(cmd.name)
    return CommandResult(handled=True, project_dirty=True, message=f"{cmd.name} güncellendi")