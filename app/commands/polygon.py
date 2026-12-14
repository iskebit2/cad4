# app/commands/polygon.py
from __future__ import annotations

from dataclasses import dataclass, field

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command
from core.units import Dimension, UnitSystem, convert_value
from data.enums import DistType, LoadDirection, PolygonType
from domain.definition import AreaUniformLoad, FrameDistributedLoad
from domain.element import Point, Polygon
from tools.area_to_frame import AreaToFrame, TransferBatch
from tools.polygon_load_transfer import merge_frame_distributed_loads


# ============================================================================
# YARDIMCILAR
# ============================================================================
def _find_polygon(project, polygon_id: int) -> Polygon | None:
    mm = getattr(project, "math_model", None)
    polys = getattr(mm, "polygons", None) if mm is not None else None
    if isinstance(polys, dict):
        return polys.get(int(polygon_id))
    return None


def _resolve_or_create_point(project, point_id, coords, tol=1e-6):
    mm = getattr(project, "math_model", None)
    scene = getattr(project, "scene", None)
    pools = [
        getattr(c, "points", None)
        for c in (mm, scene)
        if isinstance(getattr(c, "points", None), dict)
    ]

    if point_id:
        pid = int(point_id)
        for pool in pools:
            if pid in pool:
                return pool[pid]

    if coords is None:
        return None

    x, y, z = float(coords[0]), float(coords[1]), float(coords[2])
    for pool in pools:
        for existing in pool.values():
            if (
                abs(existing.x - x) <= tol
                and abs(existing.y - y) <= tol
                and abs(existing.z - z) <= tol
            ):
                return existing

    pt = Point(x, y, z)
    if scene is not None and hasattr(scene, "add_point"):
        scene.add_point(pt)
    elif pools:
        pools[0][pt.unique_id] = pt
    return pt


# ============================================================================
# KOMUT VERİ SINIFLARI
# ============================================================================
@dataclass
class SetPolygonType:
    polygon_ids: list[int] = field(default_factory=list)
    poly_type: PolygonType = PolygonType.GENERIC


@dataclass
class SetPolygonDistType:
    polygon_ids: list[int] = field(default_factory=list)
    dist_type: DistType = DistType.TWO_WAY


@dataclass
class SetPolygonColor:
    polygon_ids: list[int] = field(default_factory=list)
    color: list[float] = field(default_factory=list)


@dataclass
class ApplyPolygonAssoc:
    polygon_id: int = 0
    associated: set[int] = field(default_factory=set)
    excluded: set[int] = field(default_factory=set)
    mode: str = "replace"  # "replace" | "add" | "remove" | "clear"


@dataclass
class AssignPolygonAreaLoad:
    polygon_id: int = 0
    pattern_name: str = ""
    value_kn: float = 0.0
    direction: LoadDirection = LoadDirection.GRAVITY
    source_name: str = ""


@dataclass
class RemovePolygonAreaLoad:
    polygon_id: int = 0
    index: int = 0


@dataclass
class SetTransferGridSettings:
    step: float = 200.0
    n_bins: int = 12


@dataclass
class ResetWindZoneOverride:
    polygon_id: int = 0
    direction_key: str = ""
    zone_index: int = 0


@dataclass
class ApplyFrameTransferAction:
    staged_loads: dict[int, dict[tuple, FrameDistributedLoad]] = field(default_factory=dict)
    mode: str = "replace"


@dataclass
class CommitFrameTransferBatch:
    batch: TransferBatch | None = None


@dataclass
class RefreshPolygonAssoc:
    polygon_ids: list[int] = field(default_factory=list)
    force: bool = False
    strict: bool | None = None
    excluded_override: set[int] | None = None


@dataclass
class SetPolygonAssocSettings:
    polygon_ids: list[int] = field(default_factory=list)
    assoc_auto: bool | None = None
    assoc_depth: float | None = None
    assoc_ignore_bounds: bool | None = None
    assoc_direction_filter: bool | None = None
    assoc_angle_tol_deg: float | None = None
    assoc_strict: bool | None = None


@dataclass
class SetPolygonExcludedFrames:
    polygon_id: int = 0
    frame_ids: set[int] = field(default_factory=set)


@dataclass
class BeginPolygonVertexPick:
    polygon_id: int = 0
    mode: str = "insert"  # "insert" | "replace"
    after_index: int = -1


@dataclass
class InsertPolygonVertex:
    polygon_id: int = 0
    after_index: int = -1
    point_id: int = 0
    coords: tuple[float, float, float] | None = None
    merge_tolerance: float = 1e-6


@dataclass
class ReplacePolygonVertex:
    polygon_id: int = 0
    index: int = 0
    point_id: int = 0
    coords: tuple[float, float, float] | None = None
    merge_tolerance: float = 1e-6


# ============================================================================
# HANDLER'LAR
# ============================================================================
@command(BeginPolygonVertexPick, CommandMeta(label="Köşe Seç", category="Polygon", visible_in_ui=False))
def _begin_polygon_vertex_pick(app, cmd: BeginPolygonVertexPick) -> CommandResult:
    project = app.current_project
    if _find_polygon(project, cmd.polygon_id) is None:
        return CommandResult(handled=False, message="Polygon yok.", level="warn")

    pick = getattr(app, "pick_service", None)
    if pick is None:
        return CommandResult(handled=False, message="PickService yok.", level="warn")

    from app.services.pick_service import PickStep

    def _done(ctx) -> None:
        pt = ctx.points[0] if ctx.points else None
        if pt is None:
            return
        src_elem = ctx.elements[0] if ctx.elements else None
        pid = int(getattr(src_elem, "unique_id", 0)) if src_elem is not None else 0
        coords = None if pid else (float(pt.x), float(pt.y), float(pt.z))

        if cmd.mode == "replace":
            app.put_command(
                ReplacePolygonVertex(
                    polygon_id=cmd.polygon_id,
                    index=max(0, cmd.after_index),
                    point_id=pid,
                    coords=coords,
                )
            )
        else:
            app.put_command(
                InsertPolygonVertex(
                    polygon_id=cmd.polygon_id,
                    after_index=cmd.after_index,
                    point_id=pid,
                    coords=coords,
                )
            )

    title = "Köşe Değiştir" if cmd.mode == "replace" else "Köşe Ekle"
    pick.pick_workflow(
        steps=[PickStep(kind="point", prompt="Köşe konumunu seç")],
        on_done=_done,
        title=title,
    )
    return CommandResult(handled=True, message=f"{title} modu aktif.", level="info")


@command(InsertPolygonVertex, CommandMeta(label="Köşe Ekle", category="Polygon", visible_in_ui=False))
def _insert_polygon_vertex(app, cmd: InsertPolygonVertex) -> CommandResult:
    project = app.current_project
    poly = _find_polygon(project, cmd.polygon_id)
    if poly is None:
        return CommandResult(handled=False, message="Polygon yok.", level="warn")

    pt = _resolve_or_create_point(project, cmd.point_id, cmd.coords, cmd.merge_tolerance)
    if pt is None:
        return CommandResult(handled=False, message="Point çözümlenemedi.", level="warn")

    pts = list(poly.points)
    idx = len(pts) if cmd.after_index < 0 else max(0, min(len(pts), cmd.after_index + 1))
    pts.insert(idx, pt)
    poly.set_points(pts)
    project.math_model.mark_dirty()
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"Köşe eklendi (idx={idx}).",
        level="success",
    )


@command(ReplacePolygonVertex, CommandMeta(label="Köşe Değiştir", category="Polygon", visible_in_ui=False))
def _replace_polygon_vertex(app, cmd: ReplacePolygonVertex) -> CommandResult:
    project = app.current_project
    poly = _find_polygon(project, cmd.polygon_id)
    if poly is None:
        return CommandResult(handled=False, message="Polygon yok.", level="warn")

    pts = list(poly.points)
    if not (0 <= cmd.index < len(pts)):
        return CommandResult(handled=False, message="Geçersiz köşe indeksi.", level="warn")

    pt = _resolve_or_create_point(project, cmd.point_id, cmd.coords, cmd.merge_tolerance)
    if pt is None:
        return CommandResult(handled=False, message="Point çözümlenemedi.", level="warn")

    pts[cmd.index] = pt
    poly.set_points(pts)
    project.math_model.mark_dirty()
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"Köşe güncellendi (idx={cmd.index}).",
        level="success",
    )


@command(RefreshPolygonAssoc, CommandMeta(label="Assoc Yenile", category="Polygon", visible_in_ui=False))
def _refresh_polygon_assoc(app, cmd: RefreshPolygonAssoc) -> CommandResult:
    from app.services.polygon_service import PolygonAssocService

    project = app.current_project
    svc = PolygonAssocService(project)
    touched = 0
    total_frames = 0
    for pid in cmd.polygon_ids or []:
        poly = _find_polygon(project, int(pid))
        if poly is None:
            continue
        res = svc.refresh(poly, force=bool(cmd.force), write=True,
                          excluded_override=cmd.excluded_override, strict=cmd.strict)
        touched += 1
        total_frames += len(res)
    project.math_model.mark_dirty()
    return CommandResult(handled=True, geometry_dirty=True,
                         message=f"{touched} polygon, {total_frames} frame assoc.",
                         level="success")


@command(SetPolygonAssocSettings, CommandMeta(label="Assoc Ayarları", category="Polygon", visible_in_ui=False))
def _set_polygon_assoc_settings(app, cmd: SetPolygonAssocSettings) -> CommandResult:
    project = app.current_project
    n = 0
    for pid in cmd.polygon_ids or []:
        poly = _find_polygon(project, int(pid))
        if poly is None:
            continue
        for field_name in (
            "assoc_auto",
            "assoc_ignore_bounds",
            "assoc_direction_filter",
            "assoc_strict",
        ):
            v = getattr(cmd, field_name)
            if v is not None:
                setattr(poly, field_name, bool(v))
        if cmd.assoc_depth is not None:
            poly.assoc_depth = float(cmd.assoc_depth)
        if cmd.assoc_angle_tol_deg is not None:
            poly.assoc_angle_tol_deg = float(cmd.assoc_angle_tol_deg)
        poly.mark_dirty()
        n += 1
    project.math_model.mark_dirty()
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"{n} polygon ayarı güncellendi.",
        level="info",
    )


@command(SetPolygonExcludedFrames, CommandMeta(label="Hariç Tutulan Frame'ler", category="Polygon", visible_in_ui=False))
def _set_polygon_excluded_frames(app, cmd: SetPolygonExcludedFrames) -> CommandResult:
    project = app.current_project
    poly = _find_polygon(project, cmd.polygon_id)
    if poly is None:
        return CommandResult(handled=False, message="Polygon yok.", level="warn")
    poly.excluded = {int(x) for x in (cmd.frame_ids or ())}
    poly.association_revision += 1
    poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(
        handled=True,
        message=f"{len(poly.excluded)} frame hariç tutuldu.",
        level="success",
    )


@command(SetPolygonType, CommandMeta(label="Polygon Tipi", category="Polygon", visible_in_ui=False))
def _set_polygon_type(app, cmd: SetPolygonType) -> CommandResult:
    project = app.current_project
    for pid in cmd.polygon_ids or []:
        poly = _find_polygon(project, int(pid))
        if poly is not None:
            poly.poly_type = cmd.poly_type
            poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(handled=True, geometry_dirty=True)


@command(SetPolygonDistType, CommandMeta(label="Yük Dağıtım Yönü", category="Polygon", visible_in_ui=False))
def _set_polygon_dist_type(app, cmd: SetPolygonDistType) -> CommandResult:
    project = app.current_project
    for pid in cmd.polygon_ids or []:
        poly = _find_polygon(project, int(pid))
        if poly is not None:
            poly.set_dist_type(cmd.dist_type)
    project.math_model.mark_dirty()
    return CommandResult(handled=True, geometry_dirty=True)


@command(SetPolygonColor, CommandMeta(label="Polygon Rengi", category="Polygon", visible_in_ui=False))
def _set_polygon_color(app, cmd: SetPolygonColor) -> CommandResult:
    project = app.current_project
    for pid in cmd.polygon_ids or []:
        poly = _find_polygon(project, int(pid))
        if poly is not None:
            poly.color = list(cmd.color)
            poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(handled=True, geometry_dirty=True)


@command(ApplyPolygonAssoc, CommandMeta(label="Frame Assoc Uygula", category="Polygon", visible_in_ui=False))
def _apply_polygon_assoc(app, cmd: ApplyPolygonAssoc) -> CommandResult:
    project = app.current_project
    poly = _find_polygon(project, cmd.polygon_id)
    if poly is None:
        return CommandResult(handled=False, message="Polygon yok.", level="warn")

    assoc = set(poly.associated)
    excl = set(poly.excluded)
    ad = project.polygon_analysis_data(poly)
    ad.associated_frame_ids = sorted(poly.associated)
    if cmd.mode == "replace":
        assoc = set(cmd.associated or ())
        excl = set(cmd.excluded or ())
    elif cmd.mode == "add":
        added = set(cmd.associated or ())
        removed = set(cmd.excluded or ())
        assoc = (assoc | added) - removed
        excl = (excl | removed) - added
    elif cmd.mode == "remove":
        assoc -= set(cmd.associated or ())
        excl -= set(cmd.excluded or ())
    elif cmd.mode == "clear":
        assoc.clear()
        excl.clear()
    else:
        return CommandResult(handled=False, message=f"Bilinmeyen mod: {cmd.mode}", level="warn")

    poly.associated = assoc
    poly.excluded = excl
    poly.association_revision += 1
    poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"Assoc: {len(assoc)} bağlı, {len(excl)} hariç ({cmd.mode}).",
        level="success",
    )


@command(AssignPolygonAreaLoad, CommandMeta(label="Alan Yükü Ata", category="Polygon", visible_in_ui=False))
def _assign_polygon_area_load(app, cmd: AssignPolygonAreaLoad) -> CommandResult:
    project = app.current_project
    poly = _find_polygon(project, cmd.polygon_id)
    if poly is None or cmd.pattern_name not in project.load_patterns:
        return CommandResult(handled=False, message="Polygon veya pattern yok.", level="warn")
    direction = LoadDirection[cmd.direction] if isinstance(cmd.direction, str) else cmd.direction
    val = float(
        convert_value(
            Dimension.AREA_LOAD,
            float(cmd.value_kn),
            UnitSystem.KN_M,
            project.unit_system,
        )
    )
    ad = project.polygon_analysis_data(poly)
    ad.assigned_loads.append(
        AreaUniformLoad(
            pattern_name=cmd.pattern_name,
            direction=direction,
            value=val,
            source_name=cmd.source_name,
        )
    )
    project.math_model.mark_dirty()
    return CommandResult(
        handled=True,
        message=f"{cmd.pattern_name} ({cmd.value_kn:.2f} kN/m²) atandı.",
        level="success",
    )


@command(RemovePolygonAreaLoad, CommandMeta(label="Alan Yükü Sil", category="Polygon", visible_in_ui=False))
def _remove_polygon_area_load(app, cmd: RemovePolygonAreaLoad) -> CommandResult:
    project = app.current_project
    poly = _find_polygon(project, cmd.polygon_id)
    if poly is None:
        return CommandResult(handled=False, message="Polygon yok.", level="warn")
    ad = project.polygon_analysis_data(poly)
    if not (0 <= cmd.index < len(ad.assigned_loads)):
        return CommandResult(handled=False, message="Geçersiz index.", level="warn")
    ad.assigned_loads.pop(cmd.index)
    poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(handled=True)


@command(SetTransferGridSettings, CommandMeta(label="Transfer Grid Ayarları", category="Polygon", visible_in_ui=False))
def _set_transfer_grid_settings(app, cmd: SetTransferGridSettings) -> CommandResult:
    AreaToFrame(app.current_project).set_grid_settings(cmd.step, cmd.n_bins)
    return CommandResult(handled=True, message="Grid ayarları güncellendi.", level="info")


@command(ResetWindZoneOverride, CommandMeta(label="Rüzgar Zone Override Sıfırla", category="Polygon", visible_in_ui=False))
def _reset_wind_zone_override(app, cmd: ResetWindZoneOverride) -> CommandResult:
    project = app.current_project
    poly = _find_polygon(project, cmd.polygon_id)
    if poly is None:
        return CommandResult(handled=False, message="Polygon yok.", level="warn")
    zones = (poly.zone_children_by_direction or {}).get(cmd.direction_key, [])
    if not (0 <= cmd.zone_index < len(zones)):
        return CommandResult(handled=False, message="Geçersiz zone index.", level="warn")
    zone = zones[cmd.zone_index]
    zone["cpe10_override"] = None
    zone["cpe1_override"] = None
    poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(handled=True, message="Zone override sıfırlandı.", level="info")


@command(ApplyFrameTransferAction, CommandMeta(label="Frame Yük Aktarımı Uygula", category="Polygon", visible_in_ui=False))
def _apply_frame_transfer(app, cmd: ApplyFrameTransferAction) -> CommandResult:
    project = app.current_project
    if not cmd.staged_loads:
        return CommandResult(handled=False, message="Aktarım verisi yok.", level="warn")
    touched = merge_frame_distributed_loads(project.math_model, cmd.staged_loads, cmd.mode)
    project.math_model.mark_dirty()
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"{len(touched)} frame güncellendi ({cmd.mode}).",
        level="success",
    )


@command(CommitFrameTransferBatch, CommandMeta(label="Frame Yük Aktarımını Uygula", category="Polygon", visible_in_ui=False))
def _commit_frame_transfer_batch(app, cmd: CommitFrameTransferBatch) -> CommandResult:
    project = app.current_project
    if cmd.batch is None:
        return CommandResult(handled=False, message="Aktarım verisi yok.", level="warn")
    touched = AreaToFrame(project).commit_batch(cmd.batch)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"{len(touched)} frame güncellendi ({cmd.batch.mode}).",
        level="success",
    )