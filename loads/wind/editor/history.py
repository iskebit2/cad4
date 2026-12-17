# loads/wind/editor/history.py
from dataclasses import dataclass
from loads.wind.zone import Zone


@dataclass
class HistoryEntry:
    description: str
    before: list[Zone]
    after: list[Zone]


class ZoneHistory:
    def __init__(self, max_size: int = 50):
        self._stack: list[HistoryEntry] = []
        self._cursor: int = -1
        self._max_size = max_size

    def push(self, description: str, before: list[Zone], after: list[Zone]) -> None:
        self._stack = self._stack[:self._cursor + 1]
        self._stack.append(HistoryEntry(description, before, after))
        if len(self._stack) > self._max_size:
            self._stack.pop(0)
        self._cursor = len(self._stack) - 1

    def can_undo(self) -> bool:
        return self._cursor > 0

    def can_redo(self) -> bool:
        return self._cursor < len(self._stack) - 1

    def undo(self) -> list[Zone] | None:
        if not self.can_undo():
            return None
        self._cursor -= 1
        return self._stack[self._cursor].before

    def redo(self) -> list[Zone] | None:
        if not self.can_redo():
            return None
        self._cursor += 1
        return self._stack[self._cursor].after

    def clear(self) -> None:
        self._stack.clear()
        self._cursor = -1