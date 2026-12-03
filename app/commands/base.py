# core/commands/base.py
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
import queue
from typing import Any, Callable, Literal


Level = Literal["info", "success", "warn", "error"]
_CURRENT_APP: list[Any] = [None]


def get_current_app() -> Any:
    return _CURRENT_APP[0]


def bind_app(app: Any) -> None:
    _CURRENT_APP[0] = app


@dataclass(frozen=True)
class CommandResult:
    geometry_dirty: bool = False
    project_dirty: bool = False
    handled: bool = True
    message: str = ""
    level: Level = "info"
    followup: Any = None


@dataclass(frozen=True)
class CommandMeta:
    label: str
    icon: str = ""
    category: str = "Tools"
    default_shortcut: str = ""
    tooltip: str = ""
    quick: bool = False
    visible_in_ui: bool = False
    check_state: Callable[[Any], bool] | None = None
    factory: Callable[[list[str]], Any | None] | None = None


@dataclass(frozen=True)
class BulkPlan:
    element: Any
    before: dict[str, Any] = field(default_factory=dict)
    after: dict[str, Any] = field(default_factory=dict)


class EditAction(ABC):
    @abstractmethod
    def execute(self) -> CommandResult: ...

    @abstractmethod
    def undo(self) -> None: ...

    def redo(self) -> CommandResult:
        return self.execute()

    @property
    def name(self) -> str:
        return type(self).__name__


class CommandManager:
    def __init__(self, max_history: int = 100) -> None:
        self._undo: deque[EditAction] = deque(maxlen=max_history)
        self._redo: deque[EditAction] = deque(maxlen=max_history)
        self._listeners: list[Callable[[CommandResult], None]] = []

    def execute(self, action: EditAction) -> CommandResult:
        result = action.execute()
        if result.handled:
            self._undo.append(action)
            self._redo.clear()
        self._notify(result)
        return result

    def undo(self) -> CommandResult:
        if not self._undo:
            return CommandResult(handled=False, message="Geri alınacak işlem yok", level="warn")
        action = self._undo.pop()
        action.undo()
        self._redo.append(action)
        result = CommandResult(geometry_dirty=True, message=f"Geri alındı: {action.name}", level="info")
        self._notify(result)
        return result

    def redo(self) -> CommandResult:
        if not self._redo:
            return CommandResult(handled=False, message="Yinelenecek işlem yok", level="warn")
        action = self._redo.pop()
        result = action.redo()
        self._undo.append(action)
        self._notify(result)
        return result

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()

    def add_listener(self, callback: Callable[[CommandResult], None]) -> None:
        self._listeners.append(callback)

    def _notify(self, result: CommandResult) -> None:
        for cb in self._listeners:
            cb(result)


class CommandQueue:
    def __init__(self) -> None:
        self._q: queue.Queue = queue.Queue()

    def put(self, command: Any) -> None:
        self._q.put(command)

    def drain(self) -> list[Any]:
        out: list[Any] = []
        while not self._q.empty():
            out.append(self._q.get_nowait())
        return out