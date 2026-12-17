# tools/polygon_loads_to_frame_transfer.py
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
from typing import Any

import numpy as np

from data.enums import DistType, LoadDirection
from domain.definition import AreaUniformLoad, FrameDistributedLoad
from utils.assoc_utils import frame_endpoints, polygon_unit_normal
from utils.geometry_utils import coords, poly_points

_EPS = 1e-9
_DEFAULT_STEP = 200.0
_SIMPLIFY_TOLERANCE = 0.01
_MERGE_MODES = ("replace", "add", "delete")

# Bellek/zaman koruması: matris işlemleri bu eleman sayısını aşmayacak şekilde parçalanır
_CHUNK_ELEMS = 1_000_000
# Izgara hücre sayısı üst sınırı (adım çok küçük/poligon çok büyükse adım otomatik büyütülür)
_MAX_GRID_CELLS = 1_000_000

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


# ============================================================================
# ANA GİRİŞ NOKTALARI
# ============================================================================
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
    split_local_axes: bool = False,
) -> FrameLoads:
    if math_model is None or polygon is None:
        raise ValueError("MathModel ve polygon gereklidir.")
    if len(poly_points(polygon)) < 3:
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
        proj
        for frame in frames
        if (proj := _project_frame(frame, plane, outline)) is not None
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
    direction_cache: dict = {}          # (frame, yön, split) -> eşleme; transformation matrisi bir kez okunur

    if area_loads:
        profiles = _unit_profiles(outline, supports, distribution, step, n_bins)
        for load in area_loads:
            _accumulate(
                result,
                _area_load_spec(load),
                supports,
                plane,
                distribution,
                profiles,
                split_local_axes=split_local_axes,
                direction_cache=direction_cache,
            )

    for spec, layers in _zone_layers(zone_fields or [], plane).items():
        profiles = _grid_profiles(
            outline,
            supports,
            step=step,
            n_bins=n_bins,
            distribution=distribution,
            zone_layers=layers,
        )
        _accumulate(
            result,
            spec,
            supports,
            plane,
            distribution,
            profiles,
            split_local_axes=split_local_axes,
            direction_cache=direction_cache,
        )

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
        # NOT: any(<generator>) ilk True'da durur; kalan yük setleri hiç birleştirilmezdi.
        changed = [_merge_load_set(frame, key, incoming, mode) for key, incoming in load_sets.items()]
        if any(changed):
            frame.mark_dirty()
            touched.append(int(frame_id))
    return touched


# ============================================================================
# BİRLEŞTİRME & SEGMENT NORMALİZASYONU
# ============================================================================
def _merge_load_set(frame, key, incoming: FrameDistributedLoad, mode: str) -> bool:
    target = key if isinstance(key, tuple) and len(key) == 4 else incoming.key
    stored = frame.dist_load_sets

    if mode == "delete":
        if target in stored:
            del stored[target]
            return True
        related = [k for k in stored if (k[0] if isinstance(k, tuple) else k) == incoming.pattern_name]
        for k in related:
            del stored[k]
        return bool(related)

    existing = stored.get(target)
    if mode == "replace" or existing is None:
        stored[target] = incoming.copy()
        return True

    for seg in incoming.segments:
        existing.add_segment(seg.x1, seg.x2, seg.q1, seg.q2)
    merged = normalize_segments(existing.segments)
    if not merged:                      # yükler birbirini götürdü -> boş set bırakma
        del stored[target]
        return True
    _assign_segments(existing, merged)
    return True


def normalize_segments(
    segments,
    *,
    eps_x: float = 1e-9,
    eps_q_rel: float = 1e-9,
    simplify_rel: float = 0.0,
    decimals: int = 6,
) -> list[Segment]:
    raw: list[Segment] = []
    for s in segments:
        x1, x2, q1, q2 = (
            (float(s[0]), float(s[1]), float(s[2]), float(s[3]))
            if isinstance(s, (tuple, list))
            else (float(s.x1), float(s.x2), float(s.q1), float(s.q2))
        )
        if x2 < x1:
            x1, x2, q1, q2 = x2, x1, q2, q1
        if x2 - x1 <= eps_x:
            continue
        lo, hi = max(0.0, x1), min(1.0, x2)
        if hi - lo <= eps_x:
            continue
        slope = (q2 - q1) / (x2 - x1)
        raw.append((lo, hi, q1 + slope * (lo - x1), q1 + slope * (hi - x1)))
    if not raw:
        return []

    qmax = max(max(abs(r[2]), abs(r[3])) for r in raw)
    if qmax <= 0.0:
        return []
    eps_q = qmax * eps_q_rel

    xs = sorted({v for r in raw for v in (r[0], r[1])})
    pts = [xs[0]]
    for x in xs[1:]:
        if x - pts[-1] > eps_x:
            pts.append(x)
    if len(pts) < 2:
        return []

    lo = np.array([r[0] for r in raw])
    hi = np.array([r[1] for r in raw])
    q_lo = np.array([r[2] for r in raw])
    q_hi = np.array([r[3] for r in raw])
    slope = (q_hi - q_lo) / (hi - lo)
    base = q_lo - slope * lo                       # q(x) = base + slope * x

    edges = np.asarray(pts)
    a_all, b_all = edges[:-1], edges[1:]
    mid_all = 0.5 * (a_all + b_all)
    n_pieces = len(a_all)
    qa_all = np.empty(n_pieces)
    qb_all = np.empty(n_pieces)
    covered_all = np.empty(n_pieces, dtype=bool)

    block = max(1, _CHUNK_ELEMS // max(len(raw), 1))
    for i0 in range(0, n_pieces, block):
        sl = slice(i0, i0 + block)
        a, b, m = a_all[sl, None], b_all[sl, None], mid_all[sl, None]
        cover = (lo[None, :] <= m) & (m <= hi[None, :])
        qa_all[sl] = np.where(cover, base[None, :] + slope[None, :] * a, 0.0).sum(axis=1)
        qb_all[sl] = np.where(cover, base[None, :] + slope[None, :] * b, 0.0).sum(axis=1)
        covered_all[sl] = cover.any(axis=1)

    pieces: list[Segment] = []
    for k in np.flatnonzero(covered_all):
        a_r, b_r = round(float(a_all[k]), decimals), round(float(b_all[k]), decimals)
        qa, qb = float(qa_all[k]), float(qb_all[k])
        if b_r <= a_r or (abs(qa) <= eps_q and abs(qb) <= eps_q):
            continue
        pieces.append((a_r, b_r, qa, qb))

    eps_s = max(eps_q, simplify_rel * qmax)
    out: list[Segment] = []
    run: list[Segment] = []

    def _flush() -> None:
        if not run:
            return
        arr = np.asarray(run)
        ra, rb, rqa, rqb = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]

        def _fits(i: int, j: int) -> bool:
            a0, q0 = ra[i], rqa[i]
            b1, q1 = rb[j], rqb[j]
            if b1 <= a0:
                return False
            line_slope = (q1 - q0) / (b1 - a0)
            sl = slice(i, j + 1)
            return bool(
                np.all(np.abs(rqa[sl] - (q0 + line_slope * (ra[sl] - a0))) <= eps_s)
                and np.all(np.abs(rqb[sl] - (q0 + line_slope * (rb[sl] - a0))) <= eps_s)
            )

        i = 0
        while i < len(run):
            j = i
            while j + 1 < len(run) and _fits(i, j + 1):
                j += 1
            out.append((run[i][0], run[j][1], run[i][2], run[j][3]))
            i = j + 1
        run.clear()

    for p in pieces:
        if run and abs(run[-1][1] - p[0]) > 0.0:
            _flush()
        run.append(p)
    _flush()
    return out


def _assign_segments(load_set: FrameDistributedLoad, segments: list[Segment]) -> None:
    load_set.clear()
    for seg in segments:
        load_set.add_segment(*seg)


def _segments_integral(segments) -> float:
    return sum((b - a) * 0.5 * (qa + qb) for a, b, qa, qb in segments)


def _simplify_preserving_integral(segments) -> list[Segment]:
    """%1 toleranslı sadeleştirme; toplam yük (integral) korunacak şekilde ölçeklenir.

    Sadeleştirme (kiriş doğrusuna oturtma) alanı bir miktar değiştirir; aktarılan
    toplam kuvvet poligon alanı x basınç ile tutarlı kalsın diye düzeltilir.
    """
    exact = normalize_segments(segments)
    simple = normalize_segments(exact, simplify_rel=_SIMPLIFY_TOLERANCE)
    if len(simple) == len(exact) or not simple:
        return simple
    before, after = _segments_integral(exact), _segments_integral(simple)
    if abs(after) <= _EPS or abs(before) <= _EPS:
        return simple
    factor = before / after
    if not math.isfinite(factor) or not (0.5 <= factor <= 2.0):
        return simple                       # işaret karışık/aşırı durum: dokunma
    return [(a, b, qa * factor, qb * factor) for a, b, qa, qb in simple]


def _finalize(result: FrameLoads) -> FrameLoads:
    cleaned: FrameLoads = {}
    for frame_id, load_sets in result.items():
        kept = {}
        for key, load_set in load_sets.items():
            segs = _simplify_preserving_integral(load_set.segments)
            _assign_segments(load_set, segs)
            if load_set.segments:
                kept[key] = load_set
        if kept:
            cleaned[frame_id] = kept
    return cleaned


# ============================================================================
# YÖN & YÜK BİRİKİMİ (LOCAL 2 / LOCAL 3 DÜZELTMESİ)
# ============================================================================
def _resolve_frames(math_model, analysis_data) -> list:
    frame_ids = {int(fid) for fid in analysis_data.associated_frame_ids}
    if not frame_ids:
        raise ValueError("Önce polygon için aktarım hedefi frame'leri seçin.")

    frames = [
        fr for fr in math_model.frames.values()
        if int(fr.unique_id) in frame_ids
    ]
    missing = frame_ids - {int(fr.unique_id) for fr in frames}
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
    for raw_coords, zone_load in zone_fields:
        points = np.asarray(raw_coords, dtype=float)
        if points.ndim != 2 or points.shape[0] < 3 or points.shape[1] != 3:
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


def _frame_directions(
    frame,
    direction: LoadDirection,
    plane: _Plane,
    *,
    split_local_axes: bool = False,
) -> list[tuple[tuple[str, str], float]]:
    """
    Poligon yük yönünü çubuk yük yönüne eşler:
    - Global / Gravity: doğrudan global eksen kodu döner.
    - Local (LOCAL_1 / LOCAL_2 / LOCAL_3):
      * split_local_axes=False (varsayılan): Çubuğun kesit düzlemindeki en yakın
        yerel eksene (Local 2 veya Local 3) tek yön olarak aktarır; küçük eğim/rotasyon
        farklarından dolayı aynı anda hem Local 2 hem Local 3 yüklemesi yapmaz.
      * split_local_axes=True: Gerçek vektör bileşenlerini sin(1°) eşiğiyle ayırır.
    """
    code = _GLOBAL_DIRECTION_CODES.get(direction)
    if code is not None:
        return [(("Global", code), 1.0)]

    index = _LOCAL_AXIS_INDEX.get(direction)
    if index is None:
        raise ValueError(f"Desteklenmeyen yük yönü: {direction}")

    target_vec = plane.axes[index]
    # Frame yerel eksenleri: satır bazlı R = [e1; e2; e3]
    R = np.asarray(frame.get_transformation_matrix(), dtype=float)
    if R.shape != (3, 3):
        R = R[:3, :3]

    # Çubuk yerel eksenlerinin hedef vektör üzerindeki izdüşümleri
    c2 = float(R[1] @ target_vec)
    c3 = float(R[2] @ target_vec)

    if not split_local_axes:
        if abs(c2) <= _EPS and abs(c3) <= _EPS:
            return []
        if abs(c3) >= abs(c2):
            return [(("Local", "3"), math.copysign(1.0, c3))]
        return [(("Local", "2"), math.copysign(1.0, c2))]

    # Ayrıştırma isteniyorsa 1 dereceden (~0.0175) küçük parazit bileşenleri yoksay
    min_comp = 0.0175
    out: list[tuple[tuple[str, str], float]] = []
    if abs(c2) > min_comp:
        out.append((("Local", "2"), c2))
    if abs(c3) > min_comp:
        out.append((("Local", "3"), c3))
    return out


def _accumulate(
    result: FrameLoads,
    spec: _LoadSpec,
    projections: list[_FrameProjection],
    plane: _Plane,
    distribution: DistType,
    profiles: dict[int, list[Segment]],
    *,
    split_local_axes: bool = False,
    direction_cache: dict | None = None,
) -> None:
    dist_label = "two_way" if distribution.is_two_way else "one_way"
    for projection in projections:
        segments = profiles.get(projection.frame_id)
        if not segments:
            continue
        cache_key = (projection.frame_id, spec.direction, split_local_axes)
        if direction_cache is not None and cache_key in direction_cache:
            directions = direction_cache[cache_key]
        else:
            directions = _frame_directions(
                projection.frame,
                spec.direction,
                plane,
                split_local_axes=split_local_axes,
            )
            if direction_cache is not None:
                direction_cache[cache_key] = directions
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


# ============================================================================
# DÜZLEM & İZDÜŞÜM GEOMETRİSİ
# ============================================================================
def _unit_vector(vector: np.ndarray, message: str) -> np.ndarray:
    length = float(np.linalg.norm(vector))
    if not np.isfinite(vector).all() or length <= _EPS:
        raise ValueError(message)
    return vector / length


def _build_plane(polygon) -> tuple[_Plane, np.ndarray]:
    nodes = poly_points(polygon)
    points = np.asarray([coords(node) for node in nodes], dtype=float)
    origin = points.mean(axis=0)

    normal = _unit_vector(polygon_unit_normal(polygon), "Polygon düzlemi hesaplanamadı.")
    # Çakışık ardışık noktalar olabilir: düzlemde sıfırdan farklı ilk kenarı kullan
    u = None
    for k in range(len(points)):
        edge = points[(k + 1) % len(points)] - points[k]
        in_plane = edge - normal * float(edge @ normal)
        length = float(np.linalg.norm(in_plane))
        if length > _EPS:
            u = in_plane / length
            break
    if u is None:
        raise ValueError("Polygonun geçerli bir kenarı yok.")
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
    node_i, node_j = frame_endpoints(frame)
    if node_i is None or node_j is None:
        return None

    points = np.asarray([coords(node_i), coords(node_j)], dtype=float)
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
        denom = float(direction[0] * edge[1] - direction[1] * edge[0])
        if abs(denom) <= _EPS:
            continue
        offset = edge_start - start
        t = float(offset[0] * edge[1] - offset[1] * edge[0]) / denom
        s = float(offset[0] * direction[1] - offset[1] * direction[0]) / denom
        if -_EPS <= t <= 1.0 + _EPS and -_EPS <= s <= 1.0 + _EPS:
            breaks.add(min(1.0, max(0.0, t)))

    ordered = sorted({round(v, 12) for v in breaks})
    mids = np.array([start + direction * 0.5 * (t0 + t1) for t0, t1 in zip(ordered, ordered[1:])])
    if len(mids) == 0:
        return []
    inside = _points_in_polygon(mids, polygon)
    merged: list[tuple[float, float]] = []
    for idx, (t0, t1) in enumerate(zip(ordered, ordered[1:])):
        if t1 - t0 <= _EPS or not inside[idx]:
            continue
        if merged and t0 - merged[-1][1] <= _EPS:       # bitişik aralıkları birleştir
            merged[-1] = (merged[-1][0], t1)
        else:
            merged.append((t0, t1))
    return merged


def _points_in_polygon(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """Nokta-çokgen içinde testi (kenar üstü dahil). Bellek için noktalar parçalanır."""
    n = len(points)
    per_chunk = max(1, _CHUNK_ELEMS // max(len(polygon), 1))
    if n <= per_chunk:
        return _points_in_polygon_block(points, polygon)
    out = np.empty(n, dtype=bool)
    for i0 in range(0, n, per_chunk):
        out[i0:i0 + per_chunk] = _points_in_polygon_block(points[i0:i0 + per_chunk], polygon)
    return out


def _points_in_polygon_block(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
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
    points = np.asarray(points, dtype=float)
    if len(points) == 0:
        return points
    kept = [points[0]]
    for pt in points[1:]:
        if float(np.linalg.norm(pt - kept[-1])) > _EPS:
            kept.append(pt)
    if len(kept) > 1 and float(np.linalg.norm(kept[0] - kept[-1])) <= _EPS:
        kept.pop()
    return np.asarray(kept)


def _polygon_area(points) -> float:
    pts = np.asarray(points, dtype=float)
    if len(pts) < 3:
        return 0.0
    x, y = pts[:, 0], pts[:, 1]
    return abs(float(x @ np.roll(y, -1) - y @ np.roll(x, -1))) / 2.0


# ============================================================================
# YÜK DAĞITIM PROFİLLERİ (ONE-WAY & TWO-WAY / ZONE)
# ============================================================================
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
        proj
        for proj in projections
        if abs(proj.end[axis] - proj.start[axis]) < abs(proj.end[other] - proj.start[other])
    ]


def _unit_profiles(outline, projections, distribution, step, n_bins) -> dict[int, list[Segment]]:
    if distribution.is_two_way:
        return _grid_profiles(
            outline, projections, step=step, n_bins=n_bins, distribution=distribution
        )

    areas = _tributary_areas(outline, projections, distribution)
    profiles: dict[int, list[Segment]] = {}
    for proj in projections:
        q_line = areas.get(proj.frame_id, 0.0) / proj.effective_length
        if abs(q_line) > _EPS:
            profiles[proj.frame_id] = [(s, e, q_line, q_line) for s, e in proj.intervals]
    return profiles


def _tributary_areas(polygon, projections, distribution) -> dict[int, float]:
    axis = _distribution_axis(distribution)
    # Eş doğrultulu kirişleri gruplamak için ölçeğe bağlı tolerans (mutlak 1e-9, mm
    # koordinatlarında yuvarlama hatasından küçük kalıyordu).
    extent = float(np.ptp(np.asarray(polygon, dtype=float), axis=0).max())
    same_line_tol = max(extent, 1.0) * 1e-9
    groups: list[list[_FrameProjection]] = []
    for proj in sorted(projections, key=lambda item: item.midpoint[axis]):
        if groups and abs(proj.midpoint[axis] - groups[-1][0].midpoint[axis]) <= same_line_tol:
            groups[-1].append(proj)
        else:
            groups.append([proj])

    centers = [float(g[0].midpoint[axis]) for g in groups]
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
    if not polygon:
        return []
    clipped = []
    prev = polygon[-1]
    prev_in = float(normal @ prev) <= boundary + _EPS
    for curr in polygon:
        curr_in = float(normal @ curr) <= boundary + _EPS
        if curr_in != prev_in:
            direction = curr - prev
            denom = float(normal @ direction)
            if abs(denom) > _EPS:
                clipped.append(prev + direction * ((boundary - float(normal @ prev)) / denom))
        if curr_in:
            clipped.append(curr)
        prev, prev_in = curr, curr_in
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
    span = np.maximum(upper - lower, _EPS)
    counts = np.maximum(1, np.ceil(span / step).astype(np.int64))
    while int(counts.prod()) > _MAX_GRID_CELLS:      # adım çok küçükse hücre sayısını sınırla
        step *= 1.25
        counts = np.maximum(1, np.ceil(span / step).astype(np.int64))
    du, dv = span[0] / counts[0], span[1] / counts[1]
    us = lower[0] + (np.arange(counts[0]) + 0.5) * du
    vs = lower[1] + (np.arange(counts[1]) + 0.5) * dv
    grid_u, grid_v = np.meshgrid(us, vs, indexing="ij")
    centers = np.column_stack((grid_u.ravel(), grid_v.ravel()))

    pressure = _cell_pressure(centers, outline, zone_layers)
    active = np.abs(pressure) > _EPS
    if not active.any():
        return {}
    centers, pressure = centers[active], pressure[active]
    cell_forces = pressure * du * dv
    cell_step = min(du, dv)

    bins = [_bin_count(proj, cell_step, n_bins) for proj in projections]
    forces = [np.zeros(b) for b in bins]

    # Hücreler parçalar halinde işlenir: bellek (kiriş x hücre) yerine (kiriş x parça)
    block = max(1, _CHUNK_ELEMS // max(len(projections), 1))
    for i0 in range(0, len(centers), block):
        sl = slice(i0, i0 + block)
        weights, params = _nearest_frames(centers[sl], projections, distribution, cell_step)
        chunk_forces = cell_forces[sl]
        for index, proj in enumerate(projections):
            mask = weights[index] > 0.0
            if not mask.any():
                continue
            bin_len = proj.effective_length / bins[index]
            pos = _effective_position(params[index][mask], proj)
            bin_idx = np.clip(np.floor(pos / bin_len).astype(np.int64), 0, bins[index] - 1)
            amounts = weights[index][mask] * chunk_forces[mask]
            forces[index] += np.bincount(bin_idx, weights=amounts, minlength=bins[index])

    profiles: dict[int, list[Segment]] = {}
    for index, proj in enumerate(projections):
        segments = _profile_from_forces(forces[index], proj)
        if segments:
            profiles[proj.frame_id] = segments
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

    for index, proj in enumerate(projections):
        t, distance = _segment_distance(centers, proj.start, proj.end)
        if not distribution.is_two_way:
            foot = proj.start + (proj.end - proj.start) * t[:, None]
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
    t = np.zeros(len(points)) if squared < 1e-12 else np.clip(((points - start) @ direction) / squared, 0.0, 1.0)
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
    mean_q = float(q.mean())
    if abs(mean_q) > _EPS and float(np.max(np.abs(q - mean_q))) <= 0.02 * abs(mean_q):
        return np.full(bins + 1, mean_q)

    nodes = np.empty(bins + 1)
    nodes[1:-1] = 0.5 * (q[:-1] + q[1:])
    nodes[0] = _edge_node(q[0], nodes[1])
    nodes[-1] = _edge_node(q[-1], nodes[-2])

    # Toplam yükü koru. Net toplam ~0 (+/- yükler) iken ölçekleme profili sıfırlardı.
    integral = float((0.5 * (nodes[:-1] + nodes[1:])).sum())
    total = float(q.sum())
    ref = float(np.abs(q).sum())
    if ref > _EPS and abs(integral) > 1e-6 * ref and abs(total) > 1e-6 * ref:
        factor = total / integral
        if math.isfinite(factor) and factor > 0.0:
            nodes *= factor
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