# ui/helpers/buffer.py
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from ui.helpers.path_access import read_path, write_path


@dataclass
class FieldChange:
    targets: list[Any]
    key: str
    value: Any
    field: Any = None
    immediate: bool = False


class WritePolicy(Protocol):
    def write(self, change: FieldChange) -> None: ...


def _snapshot(val: Any) -> Any:
    if isinstance(val, (int, float, str, bool, type(None))):
        return val
    try:
        return copy.deepcopy(val)
    except Exception:
        return val


def _apply_one(target: Any, key: str, value: Any, field: Any = None) -> None:
    if field is not None and getattr(field, "setter", None) is not None:
        field.setter(target, value)
        if hasattr(target, "mark_dirty"):
            target.mark_dirty()
        return
    write_path(target, key, value)


class ImmediatePolicy:
    """Değişikliği beklemeden anında hedef nesneye uygular (mode='immediate' alanlar için)."""

    def __init__(self, app: Any = None) -> None:
        self.app = app

    def write(self, change: FieldChange) -> None:
        for target in change.targets:
            _apply_one(target, change.key, change.value, change.field)


class BufferedWritePolicy:
    """Panel değişikliklerini Apply basılana kadar RAM'de tutar; O(1) hızındadır."""

    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        self._on_change = on_change
        # (obj_id, key) -> (target_ref, key, new_value, field)
        self._entries: dict[tuple[int, str], tuple[Any, str, Any, Any]] = {}

    def is_empty(self) -> bool:
        return not self._entries

    def count(self) -> int:
        return len(self._entries)

    def clear(self) -> None:
        had = bool(self._entries)
        self._entries.clear()
        if had and self._on_change is not None:
            self._on_change()

    def read_override(self, targets: list[Any], key: str, field: Any = None) -> tuple[bool, Any]:
        if not targets or not self._entries:
            return False, None
        hit = self._entries.get((id(targets[0]), key))
        if hit is None:
            return False, None
        return True, hit[2]

    def write(self, change: FieldChange) -> None:
        for target in change.targets:
            self._entries[(id(target), change.key)] = (
                target,
                change.key,
                change.value,
                change.field,
            )
        if self._on_change is not None:
            self._on_change()

    def apply(self, app: Any = None) -> bool:
        if not self._entries:
            return False

        entries = list(self._entries.values())
        self._entries.clear()

        # Model elemanları (unique_id olanlar) vs Proxy/Ayar nesneleri ayrımı
        model_groups: dict[int, tuple[Any, dict[str, Any], dict[str, Any], dict[str, Any]]] = {}
        direct_entries: list[tuple[Any, str, Any, Any]] = []

        for target, key, new_val, field in entries:
            tname = type(target).__name__
            is_proxy = tname.startswith("Viewport") or tname.endswith("Proxy")
            if hasattr(target, "unique_id") and not is_proxy and "." not in key and getattr(field, "setter", None) is None:
                uid = int(getattr(target, "unique_id"))
                if uid not in model_groups:
                    model_groups[uid] = (target, {}, {}, {})
                _, before, after, fields_map = model_groups[uid]
                if key not in before:
                    old_val = (
                        field.getter(target)
                        if (field is not None and getattr(field, "getter", None) is not None)
                        else read_path(target, key)
                    )
                    before[key] = _snapshot(old_val)
                after[key] = _snapshot(new_val)
                fields_map[key] = field
            else:
                direct_entries.append((target, key, new_val, field))

        # 1. Proxy / Viewport / alt-yol değişikliklerini doğrudan uygula
        for target, key, new_val, field in direct_entries:
            _apply_one(target, key, new_val, field)

        # 2. Model elemanlarını varsa BulkUpdate (Ctrl+Z Undo destekli) ile uygula
        if model_groups:
            if app is not None and hasattr(app, "put_command"):
                try:
                    from app.commands.base import BulkPlan
                    from app.commands.elements import BulkUpdate

                    plans = [
                        BulkPlan(element=el, before=bef, after=aft)
                        for el, bef, aft, _ in model_groups.values()
                        if aft
                    ]
                    if plans:
                        app.put_command(BulkUpdate(plans=plans, setter=_apply_one))
                except Exception:
                    for el, _, aft, fmap in model_groups.values():
                        for k, v in aft.items():
                            _apply_one(el, k, v, fmap.get(k))
            else:
                for el, _, aft, fmap in model_groups.values():
                    for k, v in aft.items():
                        _apply_one(el, k, v, fmap.get(k))

        if self._on_change is not None:
            self._on_change()
        return True