# app/commands/edit_controller.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from app.commands.base import BulkPlan, CommandManager, CommandResult, EditAction
from core.selection_policy import SelectionMode
from domain.element import Point


def _copy_inspector_values(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _copy_inspector_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy_inspector_values(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_copy_inspector_values(item) for item in value)
    return value


@dataclass
class EditResult:
    ok: bool
    element: Any = None
    message: str = ""
    created: bool = False


def _add_to_scene(scene: Any, element: Any) -> Any:
    if scene is None:
        return None
    from domain.element import Area, Frame, Link, Node

    if isinstance(element, Node) and hasattr(scene, "add_node"):
        return scene.add_node(element)
    if isinstance(element, Frame) and hasattr(scene, "add_frame"):
        return scene.add_frame(element)
    if isinstance(element, Link) and hasattr(scene, "add_link"):
        return scene.add_link(element)
    if isinstance(element, Area) and hasattr(scene, "add_area"):
        return scene.add_area(element)
    if hasattr(scene, "add_element"):
        return scene.add_element(element)
    return None


def _remove_from_scene(scene: Any, element: Any) -> bool:
    if scene is None or element is None:
        return False
    if hasattr(scene, "remove_element"):
        return bool(scene.remove_element(element))
    uid = getattr(element, "unique_id", None)
    if uid is None:
        return False
    for attr in ("nodes", "frames", "links", "areas", "polygons", "lines"):
        d = getattr(scene, attr, None)
        if isinstance(d, dict) and uid in d:
            d.pop(uid, None)
            return True
    return False


def _restore_to_scene(scene: Any, element: Any) -> None:
    if scene is None or element is None:
        return
    if hasattr(scene, "restore_element"):
        scene.restore_element(element)
        return
    _add_to_scene(scene, element)


class _CreateAction(EditAction):
    def __init__(
        self,
        scene: Any,
        element: Any,
        add_fn: Callable[[Any], Any],
        remove_fn: Callable[[Any], Any],
    ) -> None:
        self.scene = scene
        self.element = element
        self._add_fn = add_fn
        self._remove_fn = remove_fn

    def execute(self) -> CommandResult:
        self._add_fn(self.element)
        return CommandResult(
            geometry_dirty=True,
            message=f"{type(self.element).__name__} eklendi",
        )

    def undo(self) -> None:
        self._remove_fn(self.element)

    def redo(self) -> CommandResult:
        _restore_to_scene(self.scene, self.element)
        return CommandResult(
            geometry_dirty=True,
            message=f"{type(self.element).__name__} yinelendi",
        )


class _UpdateFieldsAction(EditAction):
    def __init__(self, element: Any, before: dict[str, Any], after: dict[str, Any]) -> None:
        self.element = element
        self.before = before
        self.after = after

    def execute(self) -> CommandResult:
        for k, v in self.after.items():
            setattr(self.element, k, v)
        if hasattr(self.element, "mark_dirty"):
            self.element.mark_dirty()
        return CommandResult(geometry_dirty=True, message=f"{len(self.after)} alan güncellendi")

    def undo(self) -> None:
        for k, v in self.before.items():
            setattr(self.element, k, v)
        if hasattr(self.element, "mark_dirty"):
            self.element.mark_dirty()


class _UpdateInspectorValuesAction(EditAction):
    def __init__(
        self,
        element: Any,
        before: dict[str, Any],
        after: dict[str, Any],
        apply_values: Callable[[Any, dict[str, Any]], None],
        changed_count: int,
    ) -> None:
        self.element = element
        self.before = before
        self.after = after
        self.apply_values = apply_values
        self.changed_count = changed_count

    def execute(self) -> CommandResult:
        self.apply_values(self.element, self.after)
        if hasattr(self.element, "mark_dirty"):
            self.element.mark_dirty()
        return CommandResult(
            geometry_dirty=True,
            message=f"{self.changed_count} alan güncellendi",
        )

    def undo(self) -> None:
        self.apply_values(self.element, self.before)
        if hasattr(self.element, "mark_dirty"):
            self.element.mark_dirty()


class _BulkUpdateAction(EditAction):
    def __init__(self, plans: list[BulkPlan], setter: Callable[[Any, str, Any], None], on_change=None) -> None:
        self.plans = plans
        self.setter = setter
        self.on_change = on_change

    def execute(self) -> CommandResult:
        for plan in self.plans:
            for f, v in plan.after.items():
                self.setter(plan.element, f, v)
            if hasattr(plan.element, "mark_dirty"):
                plan.element.mark_dirty()
        if self.on_change:
            self.on_change(self.plans)
        return CommandResult(
            geometry_dirty=bool(self.plans),
            message=f"{len(self.plans)} eleman güncellendi",
        )

    def undo(self) -> None:
        for plan in reversed(self.plans):
            for f in reversed(list(plan.before.keys())):
                self.setter(plan.element, f, plan.before[f])
            if hasattr(plan.element, "mark_dirty"):
                plan.element.mark_dirty()
        if self.on_change:
            self.on_change(self.plans)

class _DeleteAction(EditAction):
    def __init__(self, scene: Any, elements: list[Any]) -> None:
        self.scene = scene
        self.elements = elements
        self.deleted: list[Any] = []
        self.rejected: list[Any] = []

    def execute(self) -> CommandResult:
        self.deleted = []
        self.rejected = []
        for el in self.elements:
            if _remove_from_scene(self.scene, el):
                self.deleted.append(el)
            else:
                self.rejected.append(el)
        msg = f"{len(self.deleted)} silindi"
        if self.rejected:
            msg += f", {len(self.rejected)} reddedildi"
        return CommandResult(
            handled=bool(self.deleted) or bool(self.rejected),
            geometry_dirty=bool(self.deleted),
            message=msg,
            level="success" if self.deleted else "warn",
        )

    def undo(self) -> None:
        for el in reversed(self.deleted):
            _restore_to_scene(self.scene, el)


class _ReplicateAction(EditAction):
    def __init__(
        self,
        scene: Any,
        elements: list[Any],
        dx: float,
        dy: float,
        dz: float,
        count: int,
    ) -> None:
        self.scene = scene
        self.elements = elements
        self.dx = float(dx)
        self.dy = float(dy)
        self.dz = float(dz)
        self.count = max(1, int(count))
        self.created_nodes: list[Any] = []
        self.created_elements: list[Any] = []

    @property
    def all_created(self) -> list[Any]:
        return [*self.created_nodes, *self.created_elements]

    def execute(self) -> CommandResult:
        from domain.element import Area, Frame, Link, Node

        self.created_nodes = []
        self.created_elements = []

        for step in range(1, self.count + 1):
            ox, oy, oz = self.dx * step, self.dy * step, self.dz * step
            node_map: dict[int, Any] = {}

            for el in self.elements:
                if isinstance(el, Node):
                    cloned = Node(point=Point(el.x + ox, el.y + oy, el.z + oz))
                    if _add_to_scene(self.scene, cloned) is not False:
                        node_map[el.unique_id] = cloned
                        self.created_nodes.append(cloned)

            for el in self.elements:
                if isinstance(el, Frame):
                    ni = node_map.get(getattr(el.node_i, "unique_id", None))
                    nj = node_map.get(getattr(el.node_j, "unique_id", None))
                    if ni is not None and nj is not None:
                        cloned = Frame(
                            node_i=ni,
                            node_j=nj,
                            section=getattr(el, "section", None),
                            rotation_deg=float(getattr(el, "rotation_deg", 0.0)),
                        )
                        if _add_to_scene(self.scene, cloned) is not False:
                            self.created_elements.append(cloned)
                elif isinstance(el, Link):
                    ni = node_map.get(getattr(el.node_i, "unique_id", None))
                    nj = node_map.get(getattr(el.node_j, "unique_id", None))
                    if ni is not None and nj is not None:
                        cloned = Link(
                            ni,
                            nj,
                            propname=getattr(el, "propname", "LINK1"),
                        )
                        if _add_to_scene(self.scene, cloned) is not False:
                            self.created_elements.append(cloned)
                elif isinstance(el, Area):
                    mapped = [node_map.get(getattr(n, "unique_id", None)) for n in el.nodes]
                    if all(n is not None for n in mapped):
                        cloned = Area(
                            mapped,
                            thickness=float(getattr(el, "thickness", 0.0)),
                        )
                        if _add_to_scene(self.scene, cloned) is not False:
                            self.created_elements.append(cloned)

        total = len(self.all_created)
        return CommandResult(
            handled=total > 0,
            geometry_dirty=total > 0,
            message=f"{self.count}x çoğaltıldı ({len(self.created_nodes)} node, {len(self.created_elements)} eleman)",
            level="success" if total > 0 else "warn",
        )

    def undo(self) -> None:
        for el in reversed(self.created_elements):
            _remove_from_scene(self.scene, el)
        for n in reversed(self.created_nodes):
            _remove_from_scene(self.scene, n)


class EditController:
    def __init__(self, app: Any) -> None:
        self._app = app
        self.commands = CommandManager(max_history=100)
        self.commands.add_listener(self._on_result)

    def _project(self) -> Any:
        app = self._app
        if app is None:
            return None
        proj = getattr(app, "current_project", None)
        if proj is not None:
            return proj
        ps = getattr(app, "project_service", None)
        return getattr(ps, "project", None) if ps is not None else None

    @property
    def scene(self) -> Any:
        proj = self._project()
        if proj is not None and getattr(proj, "math_model", None) is not None:
            return proj.math_model
        return getattr(self._app, "math_model", None)

    def bind_scene(self, scene: Any) -> None:
        self.commands.clear()

    def _on_result(self, result: CommandResult) -> None:
        sc = self.scene
        if result.geometry_dirty and sc is not None and hasattr(sc, "mark_dirty"):
            sc.mark_dirty()

    def _prune_selection(self) -> None:
        eng = getattr(self._app, "engine", None)
        if eng is None or getattr(eng, "sel_mgr", None) is None or self.scene is None:
            return
        all_elems = getattr(self.scene, "all_elements", {}) or {}
        selected = eng.sel_mgr.get_selected()
        valid = [e for e in selected if getattr(e, "unique_id", None) in all_elems]
        if len(valid) != len(selected):
            from core.selection_policy import SelectionMode

            eng.sel_mgr.select_multiple(valid, mode=SelectionMode.REPLACE)
        if hasattr(eng, "clear_hover"):
            eng.clear_hover()

    def create_element(
        self,
        element: Any,
        add_fn: Callable[[Any], Any],
        remove_fn: Callable[[Any], Any],
    ) -> EditResult:
        action = _CreateAction(self.scene, element, add_fn, remove_fn)
        result = self.commands.execute(action)
        return EditResult(
            result.handled,
            element=element,
            message=result.message,
            created=result.handled,
        )

    def create(self, element_type: str, values: dict[str, Any]) -> EditResult:
        sc = self.scene
        if sc is None:
            return EditResult(False, message="Aktif model yok")

        et = element_type.lower().strip()
        rem_fn = lambda el: _remove_from_scene(sc, el)

        if et == "node":
            from domain.element import Node

            node = Node(
                float(values.get("x", 0.0)),
                float(values.get("y", 0.0)),
                float(values.get("z", 0.0)),
                label=values.get("label") or None,
                restraint=values.get("restraint"),
            )
            add_fn = sc.add_node if hasattr(sc, "add_node") else (lambda el: _add_to_scene(sc, el))
            return self.create_element(node, add_fn, rem_fn)

        if et == "frame":
            from domain.element import Frame

            id_i = int(values.get("node_i_id") or values.get("node_i") or 0)
            id_j = int(values.get("node_j_id") or values.get("node_j") or 0)
            ni = sc.get_element_by_unique_id(id_i)
            nj = sc.get_element_by_unique_id(id_j)
            if ni is None or nj is None:
                return EditResult(False, message="Node bulunamadı")
            sec_name = values.get("section_name", "")
            proj = self._project()
            sections = getattr(proj, "sections", None) or getattr(sc, "sections", {}) or {}
            section = sections.get(sec_name) if sec_name else None
            frame = Frame(
                node_i=ni,
                node_j=nj,
                section=section,
                rotation_deg=float(values.get("rotation_deg", 0.0)),
                label=values.get("label") or None,
            )
            add_fn = sc.add_frame if hasattr(sc, "add_frame") else (lambda el: _add_to_scene(sc, el))
            return self.create_element(frame, add_fn, rem_fn)

        if et == "link":
            from domain.element import Link

            id_i = int(values.get("node_i_id") or values.get("node_i") or 0)
            id_j = int(values.get("node_j_id") or values.get("node_j") or 0)
            ni = sc.get_element_by_unique_id(id_i)
            nj = sc.get_element_by_unique_id(id_j)
            if ni is None or nj is None:
                return EditResult(False, message="Node bulunamadı")
            link = Link(
                ni,
                nj,
                propname=values.get("propname", "LINK1"),
                label=values.get("label") or None,
            )
            add_fn = sc.add_link if hasattr(sc, "add_link") else (lambda el: _add_to_scene(sc, el))
            return self.create_element(link, add_fn, rem_fn)

        if et == "area":
            from domain.element import Area

            nodes = [sc.get_element_by_unique_id(int(u)) for u in values.get("nodes", [])]
            if len(nodes) < 3 or any(n is None for n in nodes):
                return EditResult(False, message="Geçersiz area düğümleri")
            area = Area(
                nodes,
                thickness=float(values.get("thickness", 0.0)),
                label=values.get("label") or None,
            )
            add_fn = sc.add_area if hasattr(sc, "add_area") else (lambda el: _add_to_scene(sc, el))
            return self.create_element(area, add_fn, rem_fn)

        return EditResult(False, message=f"Bilinmeyen tip: {et}")

    def update(self, element: Any, new_values: dict[str, Any]) -> EditResult:
        if element is None:
            return EditResult(False, message="Eleman yok")
        before, after = {}, {}
        for f, raw in new_values.items():
            old = getattr(element, f, None)
            if old != raw:
                before[f] = old
                after[f] = raw
        if not after:
            return EditResult(True, element=element, message="Değişiklik yok")
        result = self.commands.execute(_UpdateFieldsAction(element, before, after))
        return EditResult(result.handled, element=element, message=result.message)

    def update_inspector(self, element: Any, changes: dict[str, Any]) -> EditResult:
        if element is None:
            return EditResult(False, message="Eleman yok")

        from ui.inspector.adapters import element_to_values, values_to_element

        catalog = getattr(getattr(self._app, "project_service", None), "catalog", None)
        before = _copy_inspector_values(
            element_to_values(
                element,
                analysis_data=getattr(element, "analysis_data", None),
                catalog=catalog,
            )
        )
        after = _copy_inspector_values(before)
        after.update(_copy_inspector_values(changes))
        if before == after:
            return EditResult(True, element=element, message="Değişiklik yok")

        def apply_values(target: Any, values: dict[str, Any]) -> None:
            values_to_element(
                target,
                values,
                analysis_data=getattr(target, "analysis_data", None),
                catalog=catalog,
            )

        result = self.commands.execute(
            _UpdateInspectorValuesAction(
                element, before, after, apply_values, changed_count=len(changes)
            )
        )
        return EditResult(result.handled, element=element, message=result.message)

    def delete(self, elements: Any) -> EditResult:
        if not elements:
            return EditResult(False, message="Eleman yok")
        if not isinstance(elements, (list, tuple)):
            elements = [elements]
        action = _DeleteAction(self.scene, list(elements))
        result = self.commands.execute(action)
        if action.deleted:
            self._prune_selection()
        return EditResult(bool(action.deleted), message=result.message)

    def bulk_update(
        self,
        elements: list[Any],
        changes: dict[str, Any],
        setter: Callable[[Any, str, Any], None] | None = None,
    ) -> EditResult:
        if not elements:
            return EditResult(False, message="Eleman yok")
        fn = setter or (lambda el, f, v: setattr(el, f, v))
        plans: list[BulkPlan] = []
        for e in elements:
            before, after = {}, {}
            for f, raw in changes.items():
                old = getattr(e, f, None)
                if old != raw:
                    before[f] = old
                    after[f] = raw
            if after:
                plans.append(BulkPlan(e, before, after))
        if not plans:
            return EditResult(True, message="Değişiklik yok")
        result = self.commands.execute(_BulkUpdateAction(plans, fn))
        return EditResult(result.handled, message=result.message)

    def execute_bulk_plans(self, plans, setter=None):
        if not plans:
            return EditResult(True, message="Değişiklik yok")
        fn = setter or (lambda el, f, v: setattr(el, f, v))
        def _refresh(plans):
            proj = self._project()
            mm = getattr(proj, "math_model", None) if proj else None
            if mm is None:
                return
            for plan in plans:
                el = plan.element
                tname = type(el).__name__
                nd = getattr(el, "structural_node", None) if tname == "Point" else (el if tname == "Node" else None)
                if nd is not None and hasattr(mm, "mark_dirty_from_node"):
                    mm.mark_dirty_from_node(nd)
        result = self.commands.execute(_BulkUpdateAction(plans, fn, on_change=_refresh))
        return EditResult(result.handled, message=result.message)

    def replicate(self, elements, dx, dy, dz, count=1, select_created=True) -> EditResult:
        from .transform_math import translation

        count = max(1, int(count))
        xforms = [translation(dx * k, dy * k, dz * k) for k in range(1, count + 1)]
        return self.copy(elements, xforms, select_created, label=f"{count}x çoğalt")

    def undo(self) -> EditResult:
        result = self.commands.undo()
        if result.handled:
            self._prune_selection()
        return EditResult(result.handled, message=result.message)

    def redo(self) -> EditResult:
        result = self.commands.redo()
        if result.handled:
            self._prune_selection()
        return EditResult(result.handled, message=result.message)

    def transform(self, elements: Any, fn, label: str = "Taşı") -> EditResult:
        from .transform_actions import _MoveNodesAction
        from .transform_math import collect_movables

        if not elements:
            return EditResult(False, message="Seçili eleman yok")
        if not isinstance(elements, (list, tuple)):
            elements = [elements]
        targets = collect_movables(elements)
        if not targets:
            return EditResult(False, message="Dönüştürülecek nokta bulunamadı")
        try:
            action = _MoveNodesAction(self.scene, targets, fn, label)
        except ValueError as exc:
            return EditResult(False, message=str(exc))
        if action.is_noop:
            return EditResult(True, message="Değişiklik yok")
        result = self.commands.execute(action)
        return EditResult(result.handled, element=targets, message=result.message)

    def copy(
        self,
        elements: Any,
        xforms: list,
        select_created: bool = True,
        label: str = "Kopyala",
    ) -> EditResult:
        from .transform_actions import _CloneAction

        if not elements:
            return EditResult(False, message="Seçili eleman yok")
        if not isinstance(elements, (list, tuple)):
            elements = [elements]
        action = _CloneAction(self.scene, list(elements), list(xforms), label)
        result = self.commands.execute(action)
        created = action.all_created
        eng = getattr(self._app, "engine", None)
        if select_created and created and eng is not None and getattr(eng, "sel_mgr", None) is not None:
            eng.sel_mgr.select_multiple(created, mode=SelectionMode.REPLACE)
        return EditResult(result.handled, element=created, message=result.message, created=result.handled)