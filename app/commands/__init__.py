# app/commands/__init__.py
from app.commands.base import (
    BulkPlan,
    CommandManager,
    CommandMeta,
    CommandQueue,
    CommandResult,
    EditAction,
    bind_app,
    get_current_app,
)
from app.commands.registry import build_registry, command, factory, get_registry


def __getattr__(name: str):
    if name.startswith("_"):
        raise AttributeError(f"module 'app.commands' has no attribute {name!r}")
    registry = get_registry()
    cmd_type = registry.get_type(name)
    if cmd_type is not None:
        return cmd_type
    raise AttributeError(f"module 'app.commands' has no attribute {name!r}")


def __dir__() -> list[str]:
    registry = get_registry()
    return sorted(set(__all__) | set(registry.all_types().keys()))


__all__ = [
    "BulkPlan",
    "CommandManager",
    "CommandMeta",
    "CommandQueue",
    "CommandResult",
    "EditAction",
    "bind_app",
    "build_registry",
    "command",
    "factory",
    "get_current_app",
    "get_registry",
]