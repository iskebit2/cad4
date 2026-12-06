# app/commands/registry.py
from __future__ import annotations

import dataclasses
import importlib
import pkgutil
import re
import types
from typing import Any, Callable, Union, get_args, get_origin, get_type_hints

from app.commands.base import CommandMeta, CommandResult
from logging_config import CadLogger

logger = CadLogger.get(__name__)


_BOOL_TRUE = {"1", "true", "yes", "on", "evet", "e"}
_BOOL_FALSE = {"0", "false", "no", "off", "hayir", "hayır", "h"}
_SNAKE_RE = re.compile(r"(?<!^)(?=[A-Z])")


def _unwrap_optional(target: Any) -> Any:
    origin = get_origin(target)
    if origin in (Union, types.UnionType):
        args = [arg for arg in get_args(target) if arg is not type(None)]
        if len(args) == 1:
            return args[0]
    return target

CommandHandler = Callable[[Any, Any], CommandResult]
CommandFactory = Callable[[list[str]], Any | None]


def _snake(name: str) -> str:
    return _SNAKE_RE.sub("_", name).lower()


def _can_parse_scalar(raw: str, target: Any) -> bool:
    target = _unwrap_optional(target)
    raw = raw.strip()
    if target is bool:
        return raw.lower() in _BOOL_TRUE or raw.lower() in _BOOL_FALSE
    if target is int:
        try:
            int(raw, 10)
            return True
        except (TypeError, ValueError):
            return False
    if target is float:
        normalized = raw.replace(",", ".")
        try:
            float(normalized)
            return True
        except (TypeError, ValueError):
            return False
    if target is str:
        return True
    origin = get_origin(target)
    if origin is list:
        args = get_args(target)
        inner = args[0] if args else str
        items = [x.strip() for x in raw.split(",") if x.strip()]
        return all(_can_parse_scalar(x, inner) for x in items)
    return True


def _parse_scalar(raw: str, target: Any) -> Any:
    target = _unwrap_optional(target)
    if target is bool:
        return raw.lower() in _BOOL_TRUE
    if target is int:
        return int(raw)
    if target is float:
        return float(raw.strip().replace(",", "."))
    if target is str:
        return raw
    origin = get_origin(target)
    if origin is list:
        args = get_args(target)
        inner = args[0] if args else str
        return [_parse_scalar(x.strip(), inner) for x in raw.split(",") if x.strip()]
    return raw


def _build_auto_factory(cmd_type: type) -> CommandFactory:
    if not dataclasses.is_dataclass(cmd_type):
        return lambda args: None if args else cmd_type()

    fields = dataclasses.fields(cmd_type)
    hints = get_type_hints(cmd_type)

    def build(args: list[str]) -> Any | None:
        if len(args) > len(fields):
            return None
        kwargs: dict[str, Any] = {}
        for idx, f in enumerate(fields):
            if idx >= len(args):
                if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
                    return None
                break
            target_t = hints.get(f.name, str)
            if not _can_parse_scalar(args[idx], target_t):
                return None
            kwargs[f.name] = _parse_scalar(args[idx], target_t)
        return cmd_type(**kwargs)

    return build


def _usage_for(cmd_type: type) -> str:
    if not dataclasses.is_dataclass(cmd_type):
        return ""
    hints = get_type_hints(cmd_type)
    parts: list[str] = []
    for f in dataclasses.fields(cmd_type):
        has_default = (
            f.default is not dataclasses.MISSING
            or f.default_factory is not dataclasses.MISSING
        )
        t = _unwrap_optional(hints.get(f.name, str))
        name = getattr(t, "__name__", "str")
        parts.append(f"[{f.name}:{name}]" if has_default else f"<{f.name}:{name}>")
    return " ".join(parts)


class CommandRegistry:
    def __init__(self) -> None:
        self._handlers: dict[type, CommandHandler] = {}
        self._factories: dict[str, CommandFactory] = {}
        self._types_by_class: dict[str, type] = {}
        self._types_by_cli: dict[str, type] = {}
        self._metas: dict[type, CommandMeta] = {}
        self._usages: dict[str, str] = {}
        self._conflicts: list[str] = []

    def register(
        self,
        cmd_type: type,
        handler: CommandHandler,
        meta: CommandMeta | None = None,
    ) -> None:
        if cmd_type in self._handlers:
            self._conflicts.append(
                f"handler çakışması: {cmd_type.__name__} "
                f"({self._handlers[cmd_type].__module__} vs {handler.__module__})"
            )
        self._handlers[cmd_type] = handler
        class_name = cmd_type.__name__
        cli_name = _snake(class_name)
        meta = meta or CommandMeta(label=class_name)
        self._types_by_class[class_name] = cmd_type
        self._types_by_cli[cli_name] = cmd_type
        if cli_name not in self._factories:
            self._factories[cli_name] = (
                meta.factory if meta.factory is not None else _build_auto_factory(cmd_type)
            )
            self._usages[cli_name] = _usage_for(cmd_type)
        self._metas[cmd_type] = meta

    def register_factory(self, cli_name: str, fn: CommandFactory) -> None:
        if cli_name in self._factories:
            self._conflicts.append(f"factory çakışması: {cli_name}")
        self._factories[cli_name] = fn

    def dispatch(self, app: Any, cmd: Any) -> CommandResult:
        handler = self._handlers.get(type(cmd))
        if handler is None:
            return CommandResult(
                handled=False,
                message=f"Handler bulunamadı: {type(cmd).__name__}",
                level="error",
            )
        try:
            result = handler(app, cmd)
            return result if isinstance(result, CommandResult) else CommandResult(
                handled=False,
                message=f"{type(cmd).__name__}: İşleyici geçersiz CommandResult döndürdü",
                level="error",
            )
        except Exception as exc:
            logger.exception("Komut hatası: %s", type(cmd).__name__)
            return CommandResult(
                handled=False,
                level="error",
                message=f"{type(cmd).__name__}: {exc}",
            )

    def get_type(self, class_name: str) -> type | None:
        return self._types_by_class.get(class_name)

    def all_types(self) -> dict[str, type]:
        return dict(self._types_by_class)

    def has_handler(self, cmd_type: type) -> bool:
        return cmd_type in self._handlers

    def has_factory(self, cli_name: str) -> bool:
        return cli_name in self._factories

    def conflicts(self) -> list[str]:
        return list(self._conflicts)

    def get_meta(self, cmd_type: type) -> CommandMeta | None:
        return self._metas.get(cmd_type)

    def get_meta_by_name(self, name: str) -> CommandMeta | None:
        cmd_type = self._types_by_class.get(name) or self._types_by_cli.get(name)
        return self._metas.get(cmd_type) if cmd_type else None

    def all_meta(self) -> list[tuple[str, type, CommandMeta]]:
        return sorted(
            (
                (name, t, self._metas.get(t, CommandMeta(label=t.__name__)))
                for name, t in self._types_by_class.items()
            ),
            key=lambda x: x[0],
        )

    def build(self, name: str, args: list[str]) -> Any | None:
        factory_fn = self._factories.get(name)
        if factory_fn is None:
            cli_name = _snake(name)
            factory_fn = self._factories.get(cli_name)
        return factory_fn(args) if factory_fn else None

    def build_by_name(self, name: str, args: list[str]) -> Any | None:
        return self.build(name, args)

    def build_instance(self, name: str) -> Any | None:
        return self.build(name, [])

    def get_usage(self, name: str) -> str:
        return self._usages.get(name) or self._usages.get(_snake(name), "")

    def catalog(self) -> list[tuple[str, str]]:
        return [(n, self._usages.get(n, "")) for n in sorted(self._factories)]

    def list_names(self) -> list[str]:
        return sorted(self._factories)

    def has(self, name: str) -> bool:
        return name in self._factories or _snake(name) in self._factories


_PENDING_HANDLERS: list[tuple[type, CommandHandler, CommandMeta | None]] = []
_PENDING_FACTORIES: list[tuple[str, CommandFactory]] = []
_REGISTRY: CommandRegistry | None = None


def command(cmd_type: type, meta: CommandMeta | None = None):
    def decorator(fn: CommandHandler) -> CommandHandler:
        _PENDING_HANDLERS.append((cmd_type, fn, meta))
        if _REGISTRY is not None:
            _REGISTRY.register(cmd_type, fn, meta)
        return fn

    return decorator


def factory(cli_name: str):
    def decorator(fn: CommandFactory) -> CommandFactory:
        _PENDING_FACTORIES.append((cli_name, fn))
        if _REGISTRY is not None:
            _REGISTRY.register_factory(cli_name, fn)
        return fn

    return decorator


_SKIP_MODULES = {"__init__", "base", "registry", "edit_controller",
                 "transform_math", "transform_actions"}


def _discover_package(pkg_name: str = "app.commands") -> None:
    pkg = importlib.import_module(pkg_name)
    for info in pkgutil.iter_modules(pkg.__path__):
        if info.name in _SKIP_MODULES or info.name.startswith("_"):
            continue
        importlib.import_module(f"{pkg_name}.{info.name}")


def build_registry() -> CommandRegistry:
    reg = CommandRegistry()
    _discover_package("app.commands")
    for cli_name, fn in _PENDING_FACTORIES:
        reg.register_factory(cli_name, fn)
    for cmd_type, fn, meta in _PENDING_HANDLERS:
        reg.register(cmd_type, fn, meta)
    return reg


def get_registry() -> CommandRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = build_registry()
    return _REGISTRY

def dispatch(app: Any, cmd: Any) -> CommandResult:
    return get_registry().dispatch(app, cmd)