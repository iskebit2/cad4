"""Dönüşüm tabanlı EditAction'lar: yerinde dönüştür (Taşı/Döndür) ve dönüştürerek kopyala.

Node/Frame/Link/Area ve scene yardımcıları edit_controller'dan alınır (aynı import yolları).
"""
from __future__ import annotations

import copy
import math
from typing import Any

from app.commands.base import CommandResult, EditAction
from domain.element import Point, Line, Polygon, Solid ,Area, Frame, Link, Node
from app.commands.edit_controller import (
    _add_to_scene,
    _remove_from_scene,
    _restore_to_scene,
)
from app.commands.transform_math import Vec3, Xform, collect_movables


def _xyz(obj: Any) -> Vec3:
    return (float(obj.x), float(obj.y), float(obj.z))


def _set_xyz(obj: Any, p: Vec3) -> None:
    setter = getattr(obj, "set_position", None)
    if callable(setter):
        setter(*p)
    else:
        obj.x, obj.y, obj.z = p


class _MoveNodesAction(EditAction):
    """Noktaları (Node/Point) fn ile yerinde dönüştürür. Taşı, Döndür vb. için ortak."""

    def __init__(self, scene: Any, targets: list[Any], fn: Xform, label: str = "Taşı") -> None:
        self.scene = scene
        self.targets = list(targets)
        self._label = label
        self.before: list[Vec3] = [_xyz(t) for t in self.targets]
        self.after: list[Vec3] = [tuple(float(c) for c in fn(p)) for p in self.before]  # type: ignore[misc]
        if not all(math.isfinite(c) for p in self.after for c in p):
            raise ValueError("Dönüşüm geçersiz koordinat üretti.")

    @property
    def name(self) -> str:
        return self._label

    @property
    def is_noop(self) -> bool:
        return all(
            max(abs(a - b) for a, b in zip(p, q)) < 1e-12
            for p, q in zip(self.before, self.after)
        )

    def execute(self) -> CommandResult:
        self._apply(self.after)
        return CommandResult(
            geometry_dirty=True,
            project_dirty=True,
            message=f"{len(self.targets)} nokta: {self._label}",
            level="success",
        )

    def undo(self) -> None:
        self._apply(self.before)

    def _apply(self, coords: list[Vec3]) -> None:
        for t, p in zip(self.targets, coords):
            _set_xyz(t, p)
            if hasattr(t, "mark_dirty"):
                t.mark_dirty()
        nodes = [t for t in self.targets if isinstance(t, Node)]
        cascade = getattr(self.scene, "invalidate_dependents_of_nodes", None)
        if nodes and callable(cascade):
            cascade(nodes)


def _clone_member(el: Any, node_map: dict[Any, Any]) -> Any | None:
    """Frame/Link/Area'yı node_map'teki yeni node'larla klonlar. Eksik node varsa None.

    Elemanda `clone_with_nodes(...)` varsa (release, offset, yük vb. taşımak için) o kullanılır.
    """
    if isinstance(el, (Frame, Link)):
        ni = node_map.get(getattr(el.node_i, "unique_id", None))
        nj = node_map.get(getattr(el.node_j, "unique_id", None))
        if ni is None or nj is None:
            return None
        hook = getattr(el, "clone_with_nodes", None)
        if callable(hook):
            return hook(ni, nj)
        if isinstance(el, Frame):
            return Frame(
                node_i=ni,
                node_j=nj,
                section=getattr(el, "section", None),
                rotation_deg=float(getattr(el, "rotation_deg", 0.0)),
            )
        return Link(ni, nj, propname=getattr(el, "propname", "LINK1"))
    if isinstance(el, Area):
        mapped = [node_map.get(getattr(n, "unique_id", None)) for n in el.nodes]
        if any(n is None for n in mapped):
            return None
        hook = getattr(el, "clone_with_nodes", None)
        if callable(hook):
            return hook(mapped)
        return Area(mapped, thickness=float(getattr(el, "thickness", 0.0)))
    return None


class _CloneAction(EditAction):
    """Seçimi her xform için bir kez klonlar (Kopyala, Çoğalt, Döndür+Kopyala, Dizi).

    Fark (eski _ReplicateAction'a göre): yalnızca Frame/Area seçiliyse bile uç node'ları
    otomatik toplanır, node restraint'i kopyalanır, redo aynı nesneleri geri koyar.
    """

    def __init__(self, scene: Any, elements: list[Any], xforms: list[Xform], label: str = "Kopyala") -> None:
        self.scene = scene
        self.elements = list(elements)
        self.xforms = list(xforms)
        self._label = label
        self.created_nodes: list[Any] = []
        self.created_elements: list[Any] = []
        self.skipped = 0

    @property
    def name(self) -> str:
        return self._label

    @property
    def all_created(self) -> list[Any]:
        return [*self.created_nodes, *self.created_elements]

    def execute(self) -> CommandResult:
        self.created_nodes = []
        self.created_elements = []
        members = [e for e in self.elements if isinstance(e, (Frame, Link, Area))]
        nodes = [n for n in collect_movables(self.elements) if isinstance(n, Node)]
        self.skipped = sum(1 for e in self.elements if not isinstance(e, (Node, Frame, Link, Area)))
        for fn in self.xforms:
            node_map: dict[Any, Any] = {}
            for n in nodes:
                x, y, z = fn((float(n.x), float(n.y), float(n.z)))
                cloned = Node(point=Point(x, y, z), restraint=copy.copy(getattr(n, "restraint", None)))
                if _add_to_model(self.math_model, cloned) is not False:
                    node_map[n.unique_id] = cloned
                    self.created_nodes.append(cloned)
            for el in members:
                cloned = _clone_member(el, node_map)
                if cloned is not None and _add_to_model(self.math_model, cloned) is not False:
                    self.created_elements.append(cloned)
        total = len(self.all_created)
        msg = (
            f"{self._label}: {len(self.xforms)}x "
            f"({len(self.created_nodes)} node, {len(self.created_elements)} eleman)"
        )
        if self.skipped:
            msg += f", {self.skipped} eleman atlandı"
        return CommandResult(
            handled=total > 0,
            geometry_dirty=total > 0,
            project_dirty=total > 0,
            message=msg,
            level="success" if total > 0 else "warn",
        )

    def undo(self) -> None:
        for el in reversed(self.created_elements):
            _remove_from_model(self.math_model, el)
        for n in reversed(self.created_nodes):
            _remove_from_model(self.math_model, n)

    def redo(self) -> CommandResult:
        for n in self.created_nodes:
            _restore_to_scene(self.scene, n)
        for el in self.created_elements:
            _restore_to_scene(self.scene, el)
        return CommandResult(
            geometry_dirty=True,
            project_dirty=True,
            message=f"{self._label}: yinelendi",
        )
