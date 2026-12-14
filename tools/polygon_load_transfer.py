# tools/polygon_load_transfer.py
from __future__ import annotations
from utils.geometry_utils import calculate_normal

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import numpy as np

from data.enums import DistType, LoadDirection
from domain.definition import AreaUniformLoad, FrameDistributedLoad
from domain.element import Polygon
from tools.sap_frame_load_export import normalize_segments

_EPS = 1e-9
_DEFAULT_STEP = 200.0
_SIMPLIFY_TOLERANCE = 0.01
_MERGE_MODES = ("replace", "add", "delete")

_LOCAL_AXIS_INDEX = {
    LoadDirection.LOCAL_1: 0,
    LoadDirection.LOCAL_2: 1,
    LoadDirection.LOCAL_3: 2,
}

_GLOBAL_DIRECTION_CODES = {
    LoadDirection.GLOBAL_X: "4",
    LoadDirection.GLOBAL_Y: "5",
    LoadDirection.GLOBAL_Z: "6",
    LoadDirection.GRAVITY: "7",
}

Segment = tuple[float, float, float, float]
FrameLoads = dict[int, dict[tuple, FrameDistributedLoad]]


@dataclass(frozen=True, eq=False)
class _Plane:
    origin: np.ndarray
    u: np.ndarray
    v: np.ndarray
    normal: np.ndarray

    @property
    def axes(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return self.u, self.v, self.normal

    def offsets(self, points: np.ndarray) -> np.ndarray:
        return (points - self.origin) @ self.normal

    def project(self, points: np.ndarray) -> np.ndarray:
        delta = points - self.origin
        return np.column_stack((delta @ self.u, delta @ self.v))


@dataclass(frozen=True, eq=False)
class _FrameProjection:
    frame: Any
    frame_id: int
    start: np.ndarray
    end: np.ndarray
    intervals: list[tuple[float, float]]
    full_length: float
    effective_length: float
    midpoint: np.ndarray


@dataclass(frozen=True)
class _LoadSpec:
    pattern_name: str
    direction: LoadDirection
    coordinate_system: str
    value: float


def build_polygon_frame_loads(
    math_model,
    polygon,
    loads=None,
    *,
    analysis_data=None,
    dist_type=None,
    step: float = _DEFAULT_STEP,
    n_bins: int = 12,
    zone_fields: list[tuple[list[tuple[float, float, float]], AreaUniformLoad]] | None = None,
) -> FrameLoads:
    if math_model is None or polygon is None:
        raise ValueError("MathModel ve polygon gereklidir.")
    if len(_polygon_vertices(polygon)) < 3:
        raise ValueError("Yük aktarımı için polygon en az üç nokta içermelidir.")
    if analysis_data is None:
        raise ValueError("PolygonAnalysisData gerekli.")

    area_loads = list(loads if loads is not None else analysis_data.assigned_loads)
    if not area_loads and not zone_fields:
        raise ValueError("Polygon üzerinde aktarılacak alan yükü yok.")

    frames = _resolve_frames(math_model, analysis_data)
    plane, outline = _build_plane(polygon)
    if _polygon_area(outline) <= _EPS:
        raise ValueError("Polygon alanı sıfır veya geçersiz.")

    projections = [
        projection
        for projection in (_project_frame(frame, plane, outline) for frame in frames)
        if projection is not None
    ]
    if not projections:
        raise ValueError("İlişkili frame'lerden hiçbiri polygon düzlemiyle kesişmiyor.")

    distribution = DistType.from_input(
        dist_type if dist_type is not None else analysis_data.transfer_dist_type
    )

    supports = _supporting_projections(projections, distribution)
    if not supports:
        raise ValueError("Seçili dağıtım yönüne uygun taşıyıcı frame bulunamadı.")

    result: FrameLoads = defaultdict(dict)

    if area_loads:
        profiles = _unit_profiles(outline, supports, distribution, step, n_bins)
        for load in area_loads:
            _accumulate(result, _area_load_spec(load), supports, plane, distribution, profiles)

    for spec, layers in _zone_layers(zone_fields or [], plane).items():
        profiles = _grid_profiles(
            outline,
            supports,
            step=step,
            n_bins=n_bins,
            distribution=distribution,
            zone_layers=layers,
        )
        _accumulate(result, spec, supports, plane, distribution, profiles)

    return _finalize(result)


def merge_frame_distributed_loads(
    math_model,
    staged: FrameLoads,
    mode: str,
) -> list[int]:
    mode = str(mode).lower()
    if mode not in _MERGE_MODES:
        raise ValueError(f"Geçersiz aktarım modu: {mode!r}")

    touched: list[int] = []
    for frame_id, load_sets in staged.items():
        frame = math_model.frames.get(int(frame_id))
        if frame is None:
            continue
        changes = [
            _merge_load_set(frame, key, incoming, mode)
            for key, incoming in load_sets.items()
        ]
        if any(changes):
            frame.mark_dirty()
            touched.append(int(frame_id))
    return touched


def _merge_load_set(frame, key, incoming: FrameDistributedLoad, mode: str) -> bool:
    target = key if isinstance(key, tuple) and len(key) == 4 else incoming.key
    stored = frame.dist_load_sets

    if mode == "delete":
        if target in stored:
            del stored[target]
            return True
        related = [k for k in stored if _pattern_of(k) == incoming.pattern_name]
        for k in related:
            del stored[k]
        return bool(related)

    existing = stored.get(target)
    if mode == "replace" or existing is None:
        stored[target] = incoming.copy()
        return True

    for segment in incoming.segments:
        existing.add_segment(segment.x1, segment.x2, segment.q1, segment.q2)
    _assign_segments(existing, normalize_segments(existing.segments))
    return True


def _pattern_of(key) -> str:
    return key[0] if isinstance(key, tuple) else key


def _resolve_frames(math_model, analysis_data) -> list:
    frame_ids = {int(frame_id) for frame_id in analysis_data.associated_frame_ids}
    if not frame_ids:
        raise ValueError("Önce polygon için aktarım hedefi frame'leri seçin.")

    frames = [
        frame for frame in math_model.frames.values()
        if int(frame.unique_id) in frame_ids
    ]
    missing = frame_ids - {int(frame.unique_id) for frame in frames}
    if missing:
        raise ValueError(f"İlişkili frame bulunamadı: {sorted(missing)}")
    return frames


def _area_load_spec(load) -> _LoadSpec:
    if not isinstance(load, AreaUniformLoad):
        raise TypeError("AreaUniformLoad bekleniyor.")
    if not load.pattern_name:
        raise ValueError("Pattern adı boş olamaz.")
    return _LoadSpec(
        pattern_name=load.pattern_name,
        direction=load.direction,
        coordinate_system=load.coordinate_system,
        value=float(load.value),
    )


def _zone_layers(zone_fields, plane: _Plane) -> dict[_LoadSpec, list[tuple[np.ndarray, float]]]:
    grouped: dict[_LoadSpec, list[tuple[np.ndarray, float]]] = defaultdict(list)
    for coords, zone_load in zone_fields:
        points = np.asarray(coords, dtype=float)
        if points.ndim != 2 or points.shape[0] < 3:
            continue
        outline = _clean_ring(plane.project(points))
        if len(outline) < 3:
            continue
        spec = _LoadSpec(
            pattern_name=zone_load.pattern_name,
            direction=zone_load.direction,
            coordinate_system=zone_load.coordinate_system,
            value=1.0,
        )
        grouped[spec].append((outline, float(zone_load.value)))
    return grouped


def _unit_profiles(outline, projections, distribution, step, n_bins) -> dict[int, list[Segment]]:
    if distribution.is_two_way:
        return _grid_profiles(
            outline, projections, step=step, n_bins=n_bins, distribution=distribution
        )

    areas = _tributary_areas(outline, projections, distribution)
    profiles: dict[int, list[Segment]] = {}
    for projection in projections:
        q_line = areas.get(projection.frame_id, 0.0) / projection.effective_length
        if abs(q_line) > _EPS:
            profiles[projection.frame_id] = [
                (start, end, q_line, q_line) for start, end in projection.intervals
            ]
    return profiles


def _accumulate(
    result: FrameLoads,
    spec: _LoadSpec,
    projections: list[_FrameProjection],
    plane: _Plane,
    distribution: DistType,
    profiles: dict[int, list[Segment]],
) -> None:
    dist_label = "two_way" if distribution.is_two_way else "one_way"
    for projection in projections:
        segments = profiles.get(projection.frame_id)
        if not segments:
            continue
        directions = _frame_directions(projection.frame, spec.direction, plane)
        for (coord_sys, load_dir), sign in directions:
            key = (spec.pattern_name, load_dir, coord_sys, "Force")
            frame_sets = result[projection.frame_id]
            load_set = frame_sets.get(key)
            if load_set is None:
                load_set = FrameDistributedLoad(
                    pattern_name=spec.pattern_name,
                    coord_sys=coord_sys,
                    load_dir=load_dir,
                    mode="REPLACE",
                    force_or_moment="Force",
                    direction=spec.direction,
                    coordinate_system=spec.coordinate_system,
                    dist_type=dist_label,
                )
                frame_sets[key] = load_set
            factor = sign * spec.value
            for x1, x2, q1, q2 in segments:
                load_set.add_segment(x1, x2, q1 * factor, q2 * factor)


def _frame_directions(frame, direction: LoadDirection, plane: _Plane) -> list[tuple[tuple[str, str], float]]:
    code = _GLOBAL_DIRECTION_CODES.get(direction)
    if code is not None:
        return [(("Global", code), 1.0)]

    index = _LOCAL_AXIS_INDEX.get(direction)
    if index is None:
        raise ValueError(f"Desteklenmeyen yük yönü: {direction}")

    frame_axes = np.asarray(frame.get_transformation_matrix(), dtype=float)
    components = frame_axes.T @ plane.axes[index]
    return [
        (("Local", str(i + 1)), float(components[i]))
        for i in (1, 2)
        if abs(components[i]) > _EPS
    ]


def _finalize(result: FrameLoads) -> FrameLoads:
    cleaned: FrameLoads = {}
    for frame_id, load_sets in result.items():
        kept = {}
        for key, load_set in load_sets.items():
            segments = normalize_segments(load_set.segments, simplify_rel=_SIMPLIFY_TOLERANCE)
            _assign_segments(load_set, segments)
            if load_set.segments:
                kept[key] = load_set
        if kept:
            cleaned[frame_id] = kept
    return cleaned


def _assign_segments(load_set: FrameDistributedLoad, segments: list[Segment]) -> None:
    load_set.clear()
    for segment in segments:
        load_set.add_segment(*segment)


def _unit_vector(vector: np.ndarray, message: str) -> np.ndarray:
    length = float(np.linalg.norm(vector))
    if not np.isfinite(vector).all() or length <= _EPS:
        raise ValueError(message)
    return vector / length


def _build_plane(polygon) -> tuple[_Plane, np.ndarray]:
    nodes = _polygon_vertices(polygon)
    points = np.asarray([(node.x, node.y, node.z) for node in nodes], dtype=float)
    origin = points.mean(axis=0)

    normal = _unit_vector(
        np.asarray(calculate_normal(nodes), dtype=float),
        "Polygon düzlemi hesaplanamadı.",
    )
    first_edge = points[1] - points[0]
    u = _unit_vector(
        first_edge - normal * float(first_edge @ normal),
        "Polygonun ilk kenarı geçersiz.",
    )
    v = _unit_vector(np.cross(normal, u), "Polygon düzlemi hesaplanamadı.")
    plane = _Plane(origin=origin, u=u, v=v, normal=normal)

    offsets = plane.offsets(points)
    scale = float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))
    deviation = float(np.abs(offsets).max())
    if deviation > max(scale, 1.0) * 1e-6:
        if deviation > scale * 0.05:
            raise ValueError("Polygon düzlemden çok sapıyor.")
        points = points - np.outer(offsets, normal)

    return plane, _clean_ring(plane.project(points))


def _project_frame(frame, plane: _Plane, outline: np.ndarray) -> _FrameProjection | None:
    node_i, node_j = _frame_endpoints(frame)
    if node_i is None or node_j is None:
        return None

    points = np.asarray(
        [(node_i.x, node_i.y, node_i.z), (node_j.x, node_j.y, node_j.z)],
        dtype=float,
    )
    if not np.isfinite(points).all():
        return None

    full_length = float(np.linalg.norm(points[1] - points[0]))
    if full_length <= _EPS:
        return None

    scale = float(np.linalg.norm(outline.max(axis=0) - outline.min(axis=0)))
    tolerance = max(full_length, scale, 1.0) * 1e-5
    offsets = plane.offsets(points)
    distance = float(np.abs(offsets).max())
    if distance > tolerance:
        return None
    if distance > tolerance * 0.01:
        points = points - np.outer(offsets, plane.normal)

    start, end = plane.project(points)
    intervals = _segment_polygon_intervals(start, end, outline)
    if not intervals:
        return None

    fraction = sum(t1 - t0 for t0, t1 in intervals)
    effective_length = full_length * fraction
    if effective_length <= _EPS:
        return None

    midpoint = sum(
        (t1 - t0) * (start + (end - start) * 0.5 * (t0 + t1)) for t0, t1 in intervals
    ) / fraction

    return _FrameProjection(
        frame=frame,
        frame_id=int(frame.unique_id),
        start=start,
        end=end,
        intervals=intervals,
        full_length=full_length,
        effective_length=effective_length,
        midpoint=midpoint,
    )


def _segment_polygon_intervals(start, end, polygon) -> list[tuple[float, float]]:
    direction = end - start
    if float(np.linalg.norm(direction)) <= _EPS:
        return []

    breaks = {0.0, 1.0}
    for index, edge_start in enumerate(polygon):
        edge = polygon[(index + 1) % len(polygon)] - edge_start
        denominator = _cross(direction, edge)
        if abs(denominator) <= _EPS:
            continue
        offset = edge_start - start
        t = _cross(offset, edge) / denominator
        s = _cross(offset, direction) / denominator
        if -_EPS <= t <= 1.0 + _EPS and -_EPS <= s <= 1.0 + _EPS:
            breaks.add(min(1.0, max(0.0, t)))

    ordered = sorted({round(value, 12) for value in breaks})
    return [
        (t0, t1)
        for t0, t1 in zip(ordered, ordered[1:])
        if t1 - t0 > _EPS and _contains(start + direction * 0.5 * (t0 + t1), polygon)
    ]


def _cross(first, second) -> float:
    return float(first[0] * second[1] - first[1] * second[0])


def _contains(point, polygon) -> bool:
    return bool(_points_in_polygon(np.asarray([point], dtype=float), polygon)[0])


def _points_in_polygon(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    x = points[:, 0][:, None]
    y = points[:, 1][:, None]
    ax, ay = polygon[:, 0][None, :], polygon[:, 1][None, :]
    nxt = np.roll(polygon, -1, axis=0)
    bx, by = nxt[:, 0][None, :], nxt[:, 1][None, :]
    ex, ey = bx - ax, by - ay
    ox, oy = x - ax, y - ay
    degenerate = ex * ex + ey * ey <= _EPS

    cross = ex * oy - ey * ox
    dot = ox * ex + oy * ey
    scale = np.maximum(np.hypot(ex, ey), 1.0)
    on_edge = (
        ~degenerate
        & (np.abs(cross) <= _EPS * scale)
        & (dot >= -_EPS)
        & (dot <= ex * ex + ey * ey + _EPS)
    ).any(axis=1)

    straddles = (ay > y) != (by > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        crossing_x = ex * (y - ay) / ey + ax
    crossings = (straddles & (x < crossing_x)).sum(axis=1)
    return (crossings % 2 == 1) | on_edge


def _clean_ring(points: np.ndarray) -> np.ndarray:
    kept = [points[0]]
    for point in points[1:]:
        if float(np.linalg.norm(point - kept[-1])) > _EPS:
            kept.append(point)
    if len(kept) > 1 and float(np.linalg.norm(kept[0] - kept[-1])) <= _EPS:
        kept.pop()
    return np.asarray(kept)


def _polygon_area(points) -> float:
    points = np.asarray(points, dtype=float)
    if len(points) < 3:
        return 0.0
    x, y = points[:, 0], points[:, 1]
    return abs(float(x @ np.roll(y, -1) - y @ np.roll(x, -1))) / 2.0


def _distribution_axis(distribution: DistType) -> int:
    return 1 if distribution in (DistType.ONE_WAY, DistType.ONE_WAY_U1) else 0


def _supporting_projections(
    projections: list[_FrameProjection],
    distribution: DistType,
) -> list[_FrameProjection]:
    if distribution.is_two_way:
        return projections
    axis = _distribution_axis(distribution)
    other = 1 - axis
    return [
        projection
        for projection in projections
        if abs(projection.end[axis] - projection.start[axis])
        < abs(projection.end[other] - projection.start[other])
    ]


def _tributary_areas(polygon, projections, distribution) -> dict[int, float]:
    axis = _distribution_axis(distribution)
    groups: list[list[_FrameProjection]] = []
    for projection in sorted(projections, key=lambda item: item.midpoint[axis]):
        if groups and abs(projection.midpoint[axis] - groups[-1][0].midpoint[axis]) <= _EPS:
            groups[-1].append(projection)
        else:
            groups.append([projection])

    centers = [float(group[0].midpoint[axis]) for group in groups]
    areas: dict[int, float] = defaultdict(float)
    for index, group in enumerate(groups):
        lower = 0.5 * (centers[index - 1] + centers[index]) if index > 0 else None
        upper = 0.5 * (centers[index] + centers[index + 1]) if index + 1 < len(groups) else None
        cell_area = _polygon_area(_clip_axis(polygon, axis, lower, upper))
        total_length = sum(item.effective_length for item in group)
        for item in group:
            areas[item.frame_id] += cell_area * item.effective_length / total_length
    return dict(areas)


def _clip_axis(polygon, axis: int, lower, upper) -> list[np.ndarray]:
    clipped = list(polygon)
    unit = np.eye(2)[axis]
    if lower is not None:
        clipped = _clip_half_plane(clipped, -unit, -float(lower))
    if upper is not None:
        clipped = _clip_half_plane(clipped, unit, float(upper))
    return clipped


def _clip_half_plane(polygon, normal, boundary) -> list[np.ndarray]:
    if len(polygon) == 0:
        return []
    clipped = []
    previous = polygon[-1]
    previous_inside = float(normal @ previous) <= boundary + _EPS
    for current in polygon:
        current_inside = float(normal @ current) <= boundary + _EPS
        if current_inside != previous_inside:
            direction = current - previous
            denominator = float(normal @ direction)
            if abs(denominator) > _EPS:
                clipped.append(previous + direction * ((boundary - float(normal @ previous)) / denominator))
        if current_inside:
            clipped.append(current)
        previous, previous_inside = current, current_inside
    return clipped


def _grid_profiles(
    outline: np.ndarray,
    projections: list[_FrameProjection],
    *,
    step: float,
    n_bins: int,
    distribution: DistType,
    zone_layers: list[tuple[np.ndarray, float]] | None = None,
) -> dict[int, list[Segment]]:
    step = step if step > 0 else _DEFAULT_STEP
    lower = outline.min(axis=0)
    upper = outline.max(axis=0)
    counts = np.maximum(1, np.ceil((upper - lower) / step).astype(int))
    us = lower[0] + (np.arange(counts[0]) + 0.5) * step
    vs = lower[1] + (np.arange(counts[1]) + 0.5) * step
    grid_u, grid_v = np.meshgrid(us, vs, indexing="ij")
    centers = np.column_stack((grid_u.ravel(), grid_v.ravel()))

    pressure = _cell_pressure(centers, outline, zone_layers)
    active = np.abs(pressure) > _EPS
    if not active.any():
        return {}
    centers, pressure = centers[active], pressure[active]

    weights, params = _nearest_frames(centers, projections, distribution, step)
    cell_forces = pressure * step * step

    profiles: dict[int, list[Segment]] = {}
    for index, projection in enumerate(projections):
        mask = weights[index] > 0.0
        if not mask.any():
            continue
        bins = _bin_count(projection, step, n_bins)
        positions = (
            _effective_position(params[index][mask], projection)
            / (projection.effective_length / bins)
            - 0.5
        )
        lower_bin = np.floor(positions).astype(int)
        fraction = positions - lower_bin
        amounts = weights[index][mask] * cell_forces[mask]
        forces = np.zeros(bins)
        np.add.at(forces, np.clip(lower_bin, 0, bins - 1), amounts * (1.0 - fraction))
        np.add.at(forces, np.clip(lower_bin + 1, 0, bins - 1), amounts * fraction)
        segments = _profile_from_forces(forces, projection)
        if segments:
            profiles[projection.frame_id] = segments
    return profiles


def _cell_pressure(centers, outline, zone_layers) -> np.ndarray:
    inside = _points_in_polygon(centers, outline)
    if zone_layers is None:
        return inside.astype(float)
    pressure = np.zeros(len(centers))
    for zone_outline, value in zone_layers:
        pressure += _points_in_polygon(centers, zone_outline) * value
    return pressure * inside


def _nearest_frames(centers, projections, distribution, step) -> tuple[np.ndarray, np.ndarray]:
    axis = _distribution_axis(distribution)
    distances = np.empty((len(projections), len(centers)))
    direct = np.zeros_like(distances)
    params = np.empty_like(distances)

    for index, projection in enumerate(projections):
        t, distance = _segment_distance(centers, projection.start, projection.end)
        if not distribution.is_two_way:
            foot = projection.start + (projection.end - projection.start) * t[:, None]
            direct[index] = distance
            distance = np.abs(centers[:, axis] - foot[:, axis])
        distances[index] = distance
        params[index] = t

    tolerance = step * 1e-6
    winners = distances <= distances.min(axis=0) + tolerance
    if not distribution.is_two_way:
        closest = np.where(winners, direct, np.inf)
        winners = closest <= closest.min(axis=0) + tolerance
    return winners / winners.sum(axis=0), params


def _segment_distance(points, start, end) -> tuple[np.ndarray, np.ndarray]:
    direction = end - start
    squared = float(direction @ direction)
    if squared < 1e-12:
        t = np.zeros(len(points))
    else:
        t = np.clip(((points - start) @ direction) / squared, 0.0, 1.0)
    foot = start + t[:, None] * direction
    return t, np.linalg.norm(points - foot, axis=1)


def _bin_count(projection: _FrameProjection, step: float, n_bins: int) -> int:
    cells_per_bin = max(1, math.ceil(projection.effective_length / (step * n_bins)))
    return max(1, round(projection.effective_length / (step * cells_per_bin)))


def _effective_position(t: np.ndarray, projection: _FrameProjection) -> np.ndarray:
    covered = sum(np.clip(t, t0, t1) - t0 for t0, t1 in projection.intervals)
    return covered * projection.full_length


def _profile_from_forces(forces: np.ndarray, projection: _FrameProjection) -> list[Segment]:
    bins = len(forces)
    q = forces / (projection.effective_length / bins)
    if float(np.abs(q).max()) <= _EPS:
        return []

    nodes = _smooth_nodes(q)
    segments = [(i / bins, (i + 1) / bins, nodes[i], nodes[i + 1]) for i in range(bins)]
    return _effective_to_relative(segments, projection.intervals)


def _smooth_nodes(q: np.ndarray) -> np.ndarray:
    bins = len(q)
    if bins == 1:
        return np.array([q[0], q[0]])

    nodes = np.empty(bins + 1)
    nodes[1:-1] = 0.5 * (q[:-1] + q[1:])
    nodes[0] = _edge_node(q[0], nodes[1])
    nodes[-1] = _edge_node(q[-1], nodes[-2])

    integral = float((0.5 * (nodes[:-1] + nodes[1:])).sum())
    if abs(integral) > _EPS:
        nodes *= float(q.sum()) / integral
    return nodes


def _edge_node(bin_value: float, inner_node: float) -> float:
    value = 2.0 * bin_value - inner_node
    return 0.0 if value * bin_value < 0.0 else value


def _effective_to_relative(segments: list[Segment], intervals: list[tuple[float, float]]) -> list[Segment]:
    total = sum(t1 - t0 for t0, t1 in intervals)
    mapped: list[Segment] = []
    offset = 0.0
    for t0, t1 in intervals:
        width = (t1 - t0) / total
        low, high = offset, offset + width
        for a, b, q1, q2 in segments:
            start, end = max(a, low), min(b, high)
            if end - start <= _EPS:
                continue
            slope = (q2 - q1) / (b - a)
            mapped.append(
                (
                    t0 + (start - low) / width * (t1 - t0),
                    t0 + (end - low) / width * (t1 - t0),
                    q1 + slope * (start - a),
                    q1 + slope * (end - a),
                )
            )
        offset = high
    return mapped

def _polygon_vertices(polygon) -> list:
    pts = getattr(polygon, "points", None)
    if pts is not None:
        return list(pts)
    return list(getattr(polygon, "nodes", None) or ())


def _frame_endpoints(frame) -> tuple[Any, Any]:
    ni = getattr(frame, "node_i", None)
    nj = getattr(frame, "node_j", None)
    if ni is not None and nj is not None:
        return ni, nj
    line = getattr(frame, "line", None)
    if line is not None:
        return getattr(line, "p1", None), getattr(line, "p2", None)
    return None, None
