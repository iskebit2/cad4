# core/selection_manager.py
from __future__ import annotations

from typing import Any, Callable, Iterable

from app.commands import CommandManager
from core.selection_policy import SelectionMode
from logging_config import CadLogger

logger = CadLogger.get(__name__)


class SelectionManager:

    def __init__(self, math_model=None, scene=None):
        self.math_model = math_model
        self.scene = scene
        self.selected: set[int] = set()
        self.cmd_mgr = CommandManager(max_history=100)
        self.on_selection_changed: Callable[[list], None] | None = None
        self._listeners: list[Callable[[list], None]] = []
        self.named_selections: dict[str, list[int]] = {}

    def bind_model(self, math_model=None, scene=None) -> None:
        """Aktif proje değiştiğinde veri kaynaklarını günceller."""
        self.math_model = math_model
        self.scene = scene

    # ------------------------------------------------------------------
    # Dinleyici (Observer) Yönetimi — Renderer buraya abone olur
    # ------------------------------------------------------------------
    def subscribe(self, fn: Callable[[list], None]) -> None:
        if fn not in self._listeners:
            self._listeners.append(fn)

    def unsubscribe(self, fn: Callable[[list], None]) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _notify(self, items: list) -> None:
        logger.debug(f"_notify: {len(items)} öğe")
        if self.on_selection_changed:
            try:
                self.on_selection_changed(items)
            except Exception:
                logger.exception("on_selection_changed hata")
        for fn in list(self._listeners):
            try:
                fn(items)
            except Exception:
                logger.exception("selection listener hata")

    def _update(self) -> None:
        self._notify(self.get_selected())

    # ------------------------------------------------------------------
    # Eleman Havuzu Çözümleme (MathModel + Scene)
    # ------------------------------------------------------------------
    def _iter_all_elements(self) -> Iterable[Any]:
        seen: set[int] = set()
        if self.math_model is not None:
            for el in getattr(self.math_model, "all_elements", {}).values():
                uid = getattr(el, "unique_id", id(el))
                if uid not in seen:
                    seen.add(uid)
                    yield el
        if self.scene is not None:
            for attr in ("points", "lines", "polygons", "solids"):
                coll = getattr(self.scene, attr, None)
                if isinstance(coll, dict):
                    for el in coll.values():
                        uid = getattr(el, "unique_id", id(el))
                        if uid not in seen:
                            seen.add(uid)
                            yield el

    def _elements_by_id(self) -> dict[int, Any]:
        return {getattr(el, "unique_id", id(el)): el for el in self._iter_all_elements()}

    def _deselect_all(self) -> None:
        for e in self.get_selected():
            e.is_selected = False
        self.selected.clear()

    # ------------------------------------------------------------------
    # Seçim İşlemleri
    # ------------------------------------------------------------------
    def select(self, element, additive: bool = False) -> None:
        if element is None:
            return
        eid = getattr(element, "unique_id", id(element))

        if additive:
            if eid in self.selected:
                self.selected.remove(eid)
                element.is_selected = False
            else:
                self.selected.add(eid)
                element.is_selected = True
        else:
            for e in self.get_selected():
                if getattr(e, "unique_id", id(e)) != eid:
                    e.is_selected = False
            self.selected.clear()
            self.selected.add(eid)
            element.is_selected = True

        self._update()

    def select_multiple(self, elements: list, mode=SelectionMode.REPLACE) -> None:
        if mode == SelectionMode.REPLACE:
            self._deselect_all()
            for e in elements:
                self.selected.add(getattr(e, "unique_id", id(e)))
                e.is_selected = True
        elif mode == SelectionMode.ADD:
            for e in elements:
                eid = getattr(e, "unique_id", id(e))
                if eid not in self.selected:
                    self.selected.add(eid)
                    e.is_selected = True
        elif mode == SelectionMode.TOGGLE:
            for e in elements:
                eid = getattr(e, "unique_id", id(e))
                if eid in self.selected:
                    self.selected.discard(eid)
                    e.is_selected = False
                else:
                    self.selected.add(eid)
                    e.is_selected = True
        self._update()

    def select_only(self, element) -> None:
        if element is None:
            self.clear()
            return
        self.select(element, additive=False)

    def select_all(self) -> None:
        self.select_multiple(list(self._iter_all_elements()), mode=SelectionMode.REPLACE)

    def invert_selection(self) -> None:
        current = self.selected
        new_els = [
            e for e in self._iter_all_elements()
            if getattr(e, "unique_id", id(e)) not in current
        ]
        self.select_multiple(new_els, mode=SelectionMode.REPLACE)

    def expand_to_nodes(self) -> None:
        nodes_by_id: dict[int, object] = {}
        for e in self.get_selected():
            for attr in ("node_i", "node_j", "v1", "v2", "p1", "p2"):
                node = getattr(e, attr, None)
                if node is not None and hasattr(node, "unique_id"):
                    nodes_by_id[node.unique_id] = node
            for list_attr in ("nodes", "points"):
                nodes_list = getattr(e, list_attr, None)
                if nodes_list:
                    for node in nodes_list:
                        if node is not None and hasattr(node, "unique_id"):
                            nodes_by_id[node.unique_id] = node

        if nodes_by_id:
            self.select_multiple(list(nodes_by_id.values()), mode=SelectionMode.ADD)

    def save_selection(self, name: str) -> None:
        if not name.strip():
            return
        self.named_selections[name.strip()] = list(self.selected)

    def load_selection(self, name: str) -> None:
        if name not in self.named_selections:
            return
        ids = self.named_selections[name]
        all_dict = self._elements_by_id()
        elements = [all_dict[uid] for uid in ids if uid in all_dict]
        self.select_multiple(elements, mode=SelectionMode.REPLACE)

    def clear(self) -> None:
        logger.debug("[Selection] clear")
        for e in self.get_selected():
            e.is_selected = False
        self.selected.clear()
        self._notify([])

    def get_selected(self) -> list:
        if not self.selected:
            return []
        return [
            el for el in self._iter_all_elements()
            if getattr(el, "unique_id", id(el)) in self.selected
        ]

    def find_element_by_id(self, unique_id: int):
        return self._elements_by_id().get(unique_id)

    def count(self) -> int:
        return len(self.selected)

    def is_selected(self, e) -> bool:
        return getattr(e, "unique_id", id(e)) in self.selected