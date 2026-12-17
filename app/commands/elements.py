# app/commands/elements.py
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from app.commands.base import BulkPlan, CommandMeta, CommandResult
from app.commands.registry import command, factory
from app.settings.categories import Category
from domain.element import Point, Area, Frame, Line, Link, Node, Point, Polygon, Solid
from data.enums import PolygonType


@dataclass
class AddPoint:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    label: str = ""


@dataclass
class AddLine:
    p1: tuple[float, float, float] | Point | int = (0.0, 0.0, 0.0)
    p2: tuple[float, float, float] | Point | int = (0.0, 0.0, 0.0)
    label: str = ""


@dataclass
class AddPolygon:
    points: list[tuple[float, float, float] | Point | int] = field(default_factory=list)
    poly_type: PolygonType | str = PolygonType.GENERIC
    label: str = ""


@dataclass
class AddSolid:
    vertices: list[tuple[float, float, float] | Point | int] = field(default_factory=list)
    faces: list[list[int]] = field(default_factory=list)
    label: str = ""

@dataclass
class AddNode:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    label: str = ""
    restraint: Any = None


@dataclass
class AddFrame:
    node_i_uid: int = 0
    node_j_uid: int = 0
    section_name: str = ""
    rotation_deg: float = 0.0
    label: str = ""


@dataclass
class AddArea:
    node_uids: list[int] = field(default_factory=list)
    thickness: float = 0.0
    label: str = ""


@dataclass
class AddLink:
    node_i_uid: int = 0
    node_j_uid: int = 0
    prop_name: str = "LINK1"
    label: str = ""


@dataclass
class DeleteElements:
    uids: list[int] = field(default_factory=list)


@dataclass
class DeleteSelected:
    pass


@dataclass
class UpdateElementFields:
    element_uid: int = 0
    changes: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReplicateSelected:
    dx: float = 0.0
    dy: float = 0.0
    dz: float = 0.0
    count: int = 1


@dataclass
class BulkUpdate:
    plans: list[BulkPlan] = field(default_factory=list)
    setter: Callable[[Any, str, Any], None] | None = None


@dataclass
class ConvertFramesToLinks:
    link_prop_name: str = "DefaultLink"
    delete_original: bool = True


@dataclass
class Undo:
    pass


@dataclass
class Redo:
    pass


@dataclass
class RefreshGeometry:
    pass

@dataclass
class PropagateGeometryChange:
    node_uids: list[int] = field(default_factory=list)

def _find_node(math_model, ref: Any):
    if ref is None:
        return None
    nodes = getattr(math_model, "nodes", {})
    if isinstance(ref, int):
        return nodes.get(ref)
    if isinstance(ref, str) and ref.lstrip("-").isdigit():
        return nodes.get(int(ref))
    for n in nodes.values():
        if getattr(n, "label", None) == ref or getattr(n, "unique_id", None) == ref:
            return n
    return None


@command(AddNode)
def _add_node(app, cmd: AddNode) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is not None:
        res = ctrl.create("node", {"x": cmd.x, "y": cmd.y, "z": cmd.z, "label": cmd.label, "restraint": cmd.restraint})
        return CommandResult(handled=res.ok, geometry_dirty=res.ok, message=res.message)
    from domain.element import Node

    lbl = cmd.label or ""
    node = Node(point=Point(cmd.x, cmd.y, cmd.z, label=lbl), label=lbl, restraint=cmd.restraint)

    app.current_project.math_model.add_node(node)
    return CommandResult(handled=True, geometry_dirty=True, message=f"Node eklendi: {node.unique_id}")


@command(AddFrame)
def _add_frame(app, cmd: AddFrame) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is not None:
        res = ctrl.create(
            "frame",
            {
                "node_i_id": cmd.node_i_uid,
                "node_j_id": cmd.node_j_uid,
                "section_name": cmd.section_name,
                "rotation_deg": cmd.rotation_deg,
                "label": cmd.label,
            },
        )
        return CommandResult(handled=res.ok, geometry_dirty=res.ok, message=res.message, level="info" if res.ok else "warn")
    model = app.current_project.math_model
    ni = _find_node(model, cmd.node_i_uid)
    nj = _find_node(model, cmd.node_j_uid)
    if ni is None or nj is None:
        return CommandResult(handled=False, message="Node bulunamadı", level="warn")
    from domain.element import Frame
    section = app.current_project.sections.get(cmd.section_name) if cmd.section_name else None
    frame = Frame(
        node_i=ni,
        node_j=nj,
        section=section,
        rotation_deg=cmd.rotation_deg,
        label=cmd.label or None,
    )
    model.add_frame(frame)
    return CommandResult(handled=True, geometry_dirty=True, message="Frame eklendi.")


@command(AddArea)
def _add_area(app, cmd: AddArea) -> CommandResult:
    if len(cmd.node_uids) < 3 or len(set(cmd.node_uids)) != len(cmd.node_uids):
        return CommandResult(handled=False, message="En az 3 farklı node gerekli", level="warn")
    if not math.isfinite(cmd.thickness) or cmd.thickness < 0:
        return CommandResult(handled=False, message="Kalınlık geçersiz", level="warn")
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is not None:
        res = ctrl.create("area", {"nodes": cmd.node_uids, "thickness": cmd.thickness, "label": cmd.label})
        return CommandResult(handled=res.ok, geometry_dirty=res.ok, message=res.message, level="info" if res.ok else "warn")
    model = app.current_project.math_model
    nodes = [_find_node(model, uid) for uid in cmd.node_uids]
    if any(n is None for n in nodes):
        return CommandResult(handled=False, message="Node bulunamadı", level="warn")
    from domain.element import Area
    area = Area(nodes, thickness=cmd.thickness, label=cmd.label or None)
    model.add_area(area)
    return CommandResult(handled=True, geometry_dirty=True, message="Area eklendi.")


@command(AddLink)
def _add_link(app, cmd: AddLink) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is not None:
        res = ctrl.create(
            "link",
            {
                "node_i_id": cmd.node_i_uid,
                "node_j_id": cmd.node_j_uid,
                "propname": cmd.prop_name,
                "label": cmd.label,
            },
        )
        return CommandResult(handled=res.ok, geometry_dirty=res.ok, message=res.message, level="info" if res.ok else "warn")
    model = app.current_project.math_model
    ni = _find_node(model, cmd.node_i_uid)
    nj = _find_node(model, cmd.node_j_uid)
    if ni is None or nj is None:
        return CommandResult(handled=False, message="Node bulunamadı", level="warn")
    from domain.element import Link
    link = Link(ni, nj, propname=cmd.prop_name, label=cmd.label or None)
    model.add_link(link)
    return CommandResult(handled=True, geometry_dirty=True, message="Link eklendi.")


@command(
    DeleteSelected,
    CommandMeta(
        label="Seçilileri Sil",
        icon="delete_selected",
        category=Category.EDIT,
        default_shortcut="Delete",
        quick=True,
        tooltip="Seçili elemanları sil",
        visible_in_ui=True,
    ),
)
def _delete_selected(app, cmd: DeleteSelected) -> CommandResult:
    eng = getattr(app, "engine", None)
    ctrl = getattr(app, "edit_controller", None)
    if eng is None or eng.sel_mgr is None or ctrl is None:
        return CommandResult(handled=False)
    selected = list(eng.sel_mgr.get_selected())
    if not selected:
        return CommandResult(handled=True, message="Seçili eleman yok.", level="warn")
    res = ctrl.delete(selected)
    return CommandResult(
        handled=True,
        geometry_dirty=res.ok,
        message=res.message,
        level="success" if res.ok else "warn",
    )


@command(DeleteElements)
def _delete_elements(app, cmd: DeleteElements) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is None or ctrl.model is None:
        return CommandResult(handled=False)
    elements = [ctrl.model.get_element_by_unique_id(uid) for uid in cmd.uids]
    elements = [e for e in elements if e is not None]
    if not elements:
        return CommandResult(handled=True, message="Silinecek eleman bulunamadı.", level="warn")
    res = ctrl.delete(elements)
    return CommandResult(
        handled=True,
        geometry_dirty=res.ok,
        message=res.message,
        level="success" if res.ok else "warn",
    )


@command(UpdateElementFields)
def _update_element_fields(app, cmd: UpdateElementFields) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is None or ctrl.model is None:
        return CommandResult(handled=False)
    el = ctrl.model.get_element_by_unique_id(cmd.element_uid)
    if el is None:
        return CommandResult(handled=False, message="Eleman bulunamadı", level="warn")
    res = ctrl.update_inspector(el, cmd.changes)
    return CommandResult(handled=res.ok, geometry_dirty=res.ok, message=res.message)


@command(
    ReplicateSelected,
    CommandMeta(
        label="Replicate",
        icon="rep",
        category=Category.EDIT,
        tooltip="Seçili elemanları doğrusal çoğalt",
        visible_in_ui=True,
    ),
)
def _replicate_selected(app, cmd: ReplicateSelected) -> CommandResult:
    eng = getattr(app, "engine", None)
    ctrl = getattr(app, "edit_controller", None)
    if eng is None or eng.sel_mgr is None or ctrl is None:
        return CommandResult(handled=False)
    selected = list(eng.sel_mgr.get_selected())
    if not selected:
        return CommandResult(handled=True, message="Seçili eleman yok.", level="warn")
    res = ctrl.replicate(selected, dx=cmd.dx, dy=cmd.dy, dz=cmd.dz, count=cmd.count)
    return CommandResult(
        handled=True,
        geometry_dirty=res.ok,
        message=res.message,
        level="success" if res.ok else "warn",
    )


@command(BulkUpdate)
def _bulk_update(app, cmd: BulkUpdate) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is None:
        return CommandResult(handled=False)
    res = ctrl.execute_bulk_plans(cmd.plans, setter=cmd.setter)

    proj = getattr(app, "current_project", None)
    math_model = getattr(proj, "math_model", None) if proj is not None else None
    if res.ok and math_model is not None and hasattr(math_model, "mark_dirty_from_node"):
        for plan in cmd.plans:
            el = plan.element
            tname = type(el).__name__
            nd = (
                getattr(el, "structural_node", None)
                if tname == "Point"
                else (el if tname == "Node" else None)
            )
            if nd is not None:
                math_model.mark_dirty_from_node(nd)

    return CommandResult(handled=res.ok, geometry_dirty=res.ok, message=res.message)


@command(
    ConvertFramesToLinks,
    CommandMeta(
        label="Çubukları Link'e Dönüştür",
        icon="convert_frames_to_links",
        category=Category.CONVERT,
        tooltip="Seçili frame elemanlarını link elemanına dönüştür",
        visible_in_ui=True,
    ),
)
def _convert_frames_to_links(app, cmd: ConvertFramesToLinks) -> CommandResult:
    from domain.element import Frame
    from tools import frame_to_link

    eng = getattr(app, "engine", None)
    ctrl = getattr(app, "edit_controller", None)
    if eng is None or eng.math_model is None or ctrl is None:
        return CommandResult(handled=False)
    frames = [e for e in ctrl.model.get_selected() if isinstance(e, Frame)]
    if not frames:
        return CommandResult(handled=True, message="Seçili Frame yok", level="warn")
    report = frame_to_link.convert_frames_to_links(
        math_model=ctrl.model,
        project=app.project_service.project,
        frames=frames,
        link_prop_name=cmd.link_prop_name,
        delete_original=cmd.delete_original,
    )
    if app.visibility_service.show_only_ids is not None:
        removed = {f.unique_id for f in frames}
        app.visibility_service.show_only_ids -= removed
        app.visibility_service.show_only_ids.update(
            link.unique_id for link in report["new_links"]
        )
    if eng.sel_mgr:
        eng.sel_mgr.clear()
    n = len(report.get("new_links", []))
    return CommandResult(
        geometry_dirty=True,
        handled=True,
        message=f"{n} link oluşturuldu",
        level="success",
    )


@command(
    Undo,
    CommandMeta(
        label="Geri Al",
        icon="undo",
        category=Category.EDIT,
        default_shortcut="Ctrl+Z",
        quick=True,
        tooltip="Son işlemi geri al",
        visible_in_ui=True,
    ),
)
def _undo(app, cmd: Undo) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is None:
        return CommandResult(handled=False)
    r = ctrl.undo()
    return CommandResult(
        geometry_dirty=r.ok,
        handled=True,
        message=r.message,
        level="info" if r.ok else "warn",
    )


@command(
    Redo,
    CommandMeta(
        label="Yinele",
        icon="redo",
        category=Category.EDIT,
        default_shortcut="Ctrl+Y",
        quick=True,
        tooltip="Geri alınan işlemi yinele",
        visible_in_ui=True,
    ),
)
def _redo(app, cmd: Redo) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is None:
        return CommandResult(handled=False)
    r = ctrl.redo()
    return CommandResult(
        geometry_dirty=r.ok,
        handled=True,
        message=r.message,
        level="info" if r.ok else "warn",
    )


@command(RefreshGeometry)
def _refresh_geometry(app, cmd: RefreshGeometry) -> CommandResult:
    project = app.current_project
    for el in getattr(project.math_model, "all_elements", {}).values():
        if hasattr(el, "mark_dirty"):
            el.mark_dirty()
    project.math_model.mark_dirty()
    project.math_model.refresh_bounds()
    if getattr(project, "math_model", None):
        project.math_model.mark_dirty()
        project.math_model.refresh_bounds()
    return CommandResult(geometry_dirty=True, handled=True)


@command(PropagateGeometryChange)
def _propagate_geometry(app, cmd: PropagateGeometryChange) -> CommandResult:
    model = app.engine.math_model if app.engine else None
    if model is None:
        return CommandResult(handled=False)
    nodes = [n for uid in cmd.node_uids if (n := _find_node(model, uid)) is not None]
    if not nodes:
        model.mark_dirty()
        return CommandResult(geometry_dirty=True, handled=True)
    cascade = getattr(model, "invalidate_dependents_of_nodes", None)
    count = cascade(nodes) if callable(cascade) else 0
    model.mark_dirty()
    return CommandResult(
        geometry_dirty=count > 0,
        handled=True,
        message=f"{count} bağlı eleman güncellendi" if count else "",
    )


@factory("replicate")
def _f_replicate(args: list[str]):
    if len(args) < 3 or len(args) > 4:
        return None
    from app.commands.registry import _can_parse_scalar
    if not all(_can_parse_scalar(a, float) for a in args[:3]):
        return None
    if len(args) == 4 and not _can_parse_scalar(args[3], int):
        return None
    count = int(args[3]) if len(args) == 4 else 1
    if count < 1:
        return None
    return ReplicateSelected(dx=float(args[0]), dy=float(args[1]), dz=float(args[2]), count=count)

# ============================================================================
# ETKİLEŞİMLİ TRANSFORM / REPLICATE / MOVE / MIRROR KOMUTLARI
# ============================================================================
@dataclass
class InteractiveReplicate:
    count: int = 1


@dataclass
class MoveElements:
    dx: float | None = None
    dy: float | None = None
    dz: float | None = None


@dataclass
class MirrorElements:
    copy: bool = True


def _resolve_selected_elements(app) -> list[Any]:
    eng = getattr(app, "engine", None)
    sel_mgr = getattr(eng, "sel_mgr", None) if eng is not None else None
    if sel_mgr is None:
        return []
    return list(sel_mgr.get_selected())


@command(
    InteractiveReplicate,
    CommandMeta(
        label="Çoğalt (Replicate - Etkileşimli)",
        icon="rep",
        category=Category.EDIT,
        tooltip="Seçili elemanları baz ve hedef noktası seçerek çoğaltır",
        visible_in_ui=True,
    ),
)
def _interactive_replicate(app, cmd: InteractiveReplicate) -> CommandResult:
    from app.services.pick_service import (
        PickContext,
        PickStep,
        make_translation_ghost_preview,
    )

    pick = getattr(app, "pick_service", None)
    ctrl = getattr(app, "edit_controller", None)
    if pick is None or ctrl is None:
        return CommandResult(handled=False, message="PickService veya EditController yok.", level="warn")

    count = max(1, int(cmd.count))
    selected = _resolve_selected_elements(app)
    steps: list[PickStep] = []
    if not selected:
        steps.append(PickStep(kind="elements", prompt="Çoğaltılacak elemanları seçin (Onay: Enter/Sağ Tık)"))
    steps.extend([
        PickStep(kind="point", prompt="Baz noktasını (From) seçin"),
        PickStep(kind="point", prompt=f"Hedef noktasını (To) seçin [{count} kopya]"),
    ])

    def _on_done(ctx: PickContext) -> None:
        elems = list(ctx.elements)
        if not elems or len(ctx.points) < 2:
            return
        dx, dy, dz = ctx.vector
        res = ctrl.replicate(elems, dx=dx, dy=dy, dz=dz, count=count, select_created=True)
        if res.ok:
            app.put_command(RefreshGeometry())
        from app.services.pick_service import notify
        notify(app, res.message, "success" if res.ok else "warn")

    pick.pick_workflow(
        steps=steps,
        on_done=_on_done,
        title=f"Replicate ({count}x)",
        initial_elements=selected,
        preview_fn=make_translation_ghost_preview(count=count),
    )
    return CommandResult(handled=True)


@command(
    MoveElements,
    CommandMeta(
        label="Taşı (Move)",
        icon="move",
        category=Category.EDIT,
        default_shortcut="M",
        quick=True,
        tooltip="Seçili elemanları taşır",
        visible_in_ui=True,
    ),
)
def _move_elements(app, cmd: MoveElements) -> CommandResult:
    from app.commands.transform_math import translation
    from app.services.pick_service import (
        PickContext,
        PickStep,
        make_translation_ghost_preview,
    )

    ctrl = getattr(app, "edit_controller", None)
    if ctrl is None:
        return CommandResult(handled=False)

    # Sayısal vektör doğrudan verilmişse (komut satırı / makro) hemen uygula
    if cmd.dx is not None and cmd.dy is not None:
        selected = _resolve_selected_elements(app)
        if not selected:
            return CommandResult(handled=True, message="Seçili eleman yok.", level="warn")
        dz = float(cmd.dz or 0.0)
        res = ctrl.transform(selected, translation(float(cmd.dx), float(cmd.dy), dz), label="Taşı")
        return CommandResult(
            handled=True,
            geometry_dirty=res.ok,
            message=res.message,
            level="success" if res.ok else "warn",
        )

    pick = getattr(app, "pick_service", None)
    if pick is None:
        return CommandResult(handled=False)

    selected = _resolve_selected_elements(app)
    steps: list[PickStep] = []
    if not selected:
        steps.append(PickStep(kind="elements", prompt="Taşınacak elemanları seçin (Onay: Enter/Sağ Tık)"))
    steps.extend([
        PickStep(kind="point", prompt="Baz noktasını (From) seçin"),
        PickStep(kind="point", prompt="Hedef noktasını (To) seçin"),
    ])

    def _on_done(ctx: PickContext) -> None:
        elems = list(ctx.elements)
        if not elems or len(ctx.points) < 2:
            return
        dx, dy, dz = ctx.vector
        res = ctrl.transform(elems, translation(dx, dy, dz), label="Taşı")
        if res.ok:
            app.put_command(RefreshGeometry())
        from app.services.pick_service import notify
        notify(app, res.message, "success" if res.ok else "warn")

    pick.pick_workflow(
        steps=steps,
        on_done=_on_done,
        title="Taşı",
        initial_elements=selected,
        preview_fn=make_translation_ghost_preview(count=1),
    )
    return CommandResult(handled=True)


@command(
    MirrorElements,
    CommandMeta(
        label="Aynala (Mirror)",
        icon="mirror",
        category=Category.EDIT,
        tooltip="Seçili elemanları seçilen iki nokta eksenine göre aynalar",
        visible_in_ui=True,
    ),
)
def _mirror_elements(app, cmd: MirrorElements) -> CommandResult:
    import numpy as np
    from app.services.pick_service import (
        PickContext,
        PickStep,
        make_mirror_ghost_preview,
    )

    pick = getattr(app, "pick_service", None)
    ctrl = getattr(app, "edit_controller", None)
    if pick is None or ctrl is None:
        return CommandResult(handled=False)

    selected = _resolve_selected_elements(app)
    steps: list[PickStep] = []
    if not selected:
        steps.append(PickStep(kind="elements", prompt="Aynalanacak elemanları seçin (Onay: Enter/Sağ Tık)"))
    steps.extend([
        PickStep(kind="point", prompt="Ayna ekseni 1. noktasını seçin"),
        PickStep(kind="point", prompt="Ayna ekseni 2. noktasını seçin"),
    ])

    def _on_done(ctx: PickContext) -> None:
        elems = list(ctx.elements)
        if not elems or len(ctx.points) < 2:
            return
        p0 = np.array([ctx.points[0].x, ctx.points[0].y, ctx.points[0].z], dtype=float)
        p1 = np.array([ctx.points[1].x, ctx.points[1].y, ctx.points[1].z], dtype=float)
        axis = p1 - p0
        norm = float(np.linalg.norm(axis))
        if norm < 1e-6:
            return
        u = axis / norm
        up = np.array([0.0, 0.0, 1.0]) if abs(u[2]) < 0.99 else np.array([1.0, 0.0, 0.0])
        n = np.cross(u, up)
        n /= float(np.linalg.norm(n))

        def _mirror_fn(pt):
            v = np.array([float(pt.x), float(pt.y), float(pt.z)], dtype=float) - p0
            r = np.array([float(pt.x), float(pt.y), float(pt.z)], dtype=float) - 2.0 * float(np.dot(v, n)) * n
            return (float(r[0]), float(r[1]), float(r[2]))

        if cmd.copy:
            res = ctrl.copy(elems, [_mirror_fn], select_created=True, label="Aynala")
        else:
            res = ctrl.transform(elems, _mirror_fn, label="Aynala")
        if res.ok:
            app.put_command(RefreshGeometry())
        from app.services.pick_service import notify
        notify(app, res.message, "success" if res.ok else "warn")

    pick.pick_workflow(
        steps=steps,
        on_done=_on_done,
        title="Aynala",
        initial_elements=selected,
        preview_fn=make_mirror_ghost_preview(copy=cmd.copy),
    )
    return CommandResult(handled=True)


@factory("move")
def _f_move(args: list[str]):
    if not args:
        return MoveElements()
    if len(args) in (2, 3):
        from app.commands.registry import _can_parse_scalar
        if all(_can_parse_scalar(a, float) for a in args):
            return MoveElements(
                dx=float(args[0]),
                dy=float(args[1]),
                dz=float(args[2]) if len(args) == 3 else 0.0,
            )
    return None


@factory("mirror")
def _f_mirror(args: list[str]):
    keep = True
    if args and args[0].lower() in ("move", "false", "0"):
        keep = False
    return MirrorElements(copy=keep)

def _resolve_or_create_point(model, item, created_pts: list[Point]) -> Point | None:
    # 1) Doğrudan Point verilmişse
    if isinstance(item, Point):
        pts = getattr(model, "points", {})
        if getattr(item, "unique_id", None) not in pts and hasattr(model, "add_point"):
            model.add_point(item)
            created_pts.append(item)
        return item

    # 2) Node verilmişse arkasındaki Point'i al
    if isinstance(item, Node):
        pt = getattr(item, "point", None)
        if isinstance(pt, Point):
            return _resolve_or_create_point(model, pt, created_pts)
        return None

    # 3) unique_id (int) verilmişse
    if isinstance(item, int):
        el = model.get_element_by_unique_id(int(item)) if hasattr(model, "get_element_by_unique_id") else None
        if isinstance(el, Point):
            return el
        if isinstance(el, Node):
            return el.point
        return None

    # 4) (x, y, z) koordinat tuple/list verilmişse
    if isinstance(item, (tuple, list)) and len(item) >= 2:
        x = float(item[0])
        y = float(item[1])
        z = float(item[2]) if len(item) > 2 else 0.0
        pt = Point(x=x, y=y, z=z)
        if hasattr(model, "add_point"):
            model.add_point(pt)
            created_pts.append(pt)
        return pt

    return None

def _commit_geom_to_model(app, geom, add_fn, remove_fn) -> CommandResult:
    ctrl = getattr(app, "edit_controller", None)
    if ctrl is not None:
        res = ctrl.create_element(geom, add_fn, remove_fn)
        return CommandResult(
            handled=res.ok,
            geometry_dirty=res.ok,
            project_dirty=res.ok,
            message=res.message,
            level="success" if res.ok else "warn",
        )
    add_fn(geom)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        project_dirty=True,
        message=f"{type(geom).__name__} eklendi",
    )


@command(AddPoint)
def _add_point(app, cmd: AddPoint) -> CommandResult:
    proj = getattr(app, "current_project", None)
    model = getattr(proj, "math_model", None)
    if model is None:
        return CommandResult(handled=False, message="Aktif model yok", level="warn")

    pt = Point(x=float(cmd.x), y=float(cmd.y), z=float(cmd.z), label=cmd.label or "")
    return _commit_geom_to_model(
        app,
        pt,
        add_fn=model.add_point,
        remove_fn=lambda el: getattr(model, "points", {}).pop(el.unique_id, None),
    )


@command(AddLine)
def _add_line(app, cmd: AddLine) -> CommandResult:
    proj = getattr(app, "current_project", None)
    model = getattr(proj, "math_model", None)
    if model is None:
        return CommandResult(handled=False, message="Aktif model yok", level="warn")

    created_pts: list[Point] = []
    p1 = _resolve_or_create_point(model, cmd.p1, created_pts)
    p2 = _resolve_or_create_point(model, cmd.p2, created_pts)
    if p1 is None or p2 is None or p1 is p2:
        for p in created_pts:
            getattr(model, "points", {}).pop(p.unique_id, None)
        return CommandResult(handled=False, message="En az 2 farklı nokta gerekli", level="warn")

    line = Line(p1=p1, p2=p2, label=cmd.label or "")

    def _remove(el):
        getattr(model, "lines", {}).pop(el.unique_id, None)
        for p in created_pts:
            getattr(model, "points", {}).pop(p.unique_id, None)

    return _commit_geom_to_model(app, line, add_fn=model.add_line, remove_fn=_remove)


@command(AddPolygon)
def _add_polygon(app, cmd: AddPolygon) -> CommandResult:
    proj = getattr(app, "current_project", None)
    model = getattr(proj, "math_model", None)
    if model is None:
        return CommandResult(handled=False, message="Aktif sahne yok", level="warn")

    if len(cmd.points) < 3:
        return CommandResult(handled=False, message="En az 3 köşe noktası gerekli", level="warn")

    created_pts: list[Point] = []
    pts: list[Point] = []
    for item in cmd.points:
        pt = _resolve_or_create_point(model, item, created_pts)
        if pt is None:
            for p in created_pts:
                getattr(model, "points", {}).pop(p.unique_id, None)
            return CommandResult(handled=False, message=f"Geçersiz nokta: {item!r}", level="warn")
        pts.append(pt)

    if len({p.unique_id for p in pts}) < 3:
        for p in created_pts:
            getattr(model, "points", {}).pop(p.unique_id, None)
        return CommandResult(handled=False, message="En az 3 farklı köşe gerekli", level="warn")

    ptype = cmd.poly_type
    if isinstance(ptype, str):
        ptype = PolygonType[ptype.upper()] if ptype.upper() in PolygonType.__members__ else PolygonType.GENERIC

    poly = Polygon(points=pts, poly_type=ptype, label=cmd.label or "")

    def _remove(el):
        getattr(model, "polygons", {}).pop(el.unique_id, None)
        for p in created_pts:
            getattr(model, "points", {}).pop(p.unique_id, None)

    return _commit_geom_to_model(app, poly, add_fn=model.add_polygon, remove_fn=_remove)