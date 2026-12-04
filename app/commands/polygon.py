# app/commands/polygon.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command
from core.units import Dimension, UnitSystem, convert_value
from data.enums import DistType, LoadDirection, PolygonType
from domain.definition import AreaUniformLoad, FrameDistributedLoad

from tools.area_to_frame import AreaToFrame, TransferBatch
from tools.polygon_load_transfer import merge_frame_distributed_loads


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
    staged_loads: dict[int, dict[str, FrameDistributedLoad]] = field(default_factory=dict)
    mode: str = "replace"


@dataclass
class CommitFrameTransferBatch:
    batch: TransferBatch | None = None


@command(SetPolygonType, CommandMeta(label="Polygon Tipi", category="Polygon", visible_in_ui=False))
def _set_polygon_type(app, cmd: SetPolygonType) -> CommandResult:
    project = app.current_project
    for pid in cmd.polygon_ids or []:
        poly = project.math_model.polygons.get(int(pid))
        if poly is not None:
            poly.poly_type = cmd.poly_type
            poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(handled=True, geometry_dirty=True)


@command(SetPolygonDistType, CommandMeta(label="Yük Dağıtım Yönü", category="Polygon", visible_in_ui=False))
def _set_polygon_dist_type(app, cmd: SetPolygonDistType) -> CommandResult:
    project = app.current_project
    for pid in cmd.polygon_ids or []:
        poly = project.math_model.polygons.get(int(pid))
        if poly is not None:
            poly.set_dist_type(cmd.dist_type)
            poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(handled=True, geometry_dirty=True)


@command(SetPolygonColor, CommandMeta(label="Polygon Rengi", category="Polygon", visible_in_ui=False))
def _set_polygon_color(app, cmd: SetPolygonColor) -> CommandResult:
    project = app.current_project
    for pid in cmd.polygon_ids or []:
        poly = project.math_model.polygons.get(int(pid))
        if poly is not None:
            poly.color = list(cmd.color)
            poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(handled=True, geometry_dirty=True)


@command(ApplyPolygonAssoc, CommandMeta(label="Frame Assoc Uygula", category="Polygon", visible_in_ui=False))
def _apply_polygon_assoc(app, cmd: ApplyPolygonAssoc) -> CommandResult:
    project = app.current_project
    poly = project.math_model.polygons.get(int(cmd.polygon_id))
    if poly is None:
        return CommandResult(handled=False, message="Polygon yok.", level="warn")
    ad = project.polygon_analysis_data(poly)
    poly.associated = set(cmd.associated or ())
    poly.excluded = set(cmd.excluded or ())
    poly.association_revision += 1
    ad.associated_frame_ids = sorted(poly.associated)
    poly.mark_dirty()
    project.math_model.mark_dirty()
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"{len(poly.associated)} frame assoc uygulandı.",
        level="success",
    )


@command(AssignPolygonAreaLoad, CommandMeta(label="Alan Yükü Ata", category="Polygon", visible_in_ui=False))
def _assign_polygon_area_load(app, cmd: AssignPolygonAreaLoad) -> CommandResult:
    project = app.current_project
    poly = project.math_model.polygons.get(int(cmd.polygon_id))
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
    poly = project.math_model.polygons.get(int(cmd.polygon_id))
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
    poly = project.math_model.polygons.get(int(cmd.polygon_id))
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