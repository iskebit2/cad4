# utils/assoc_utils.py
from __future__ import annotations

from typing import Any

import numpy as np

from app.services.viewport_services import ViewVolume, VolumeClipMode
from data import enums as E
from domain.plane import Plane
from domain.ucs import UCS
from tools.polygon_frame_assoc import (
    passes_direction_filter,
    segment_hits_band_and_box,
)
from utils.geometry_utils import coords, poly_points


def _point_in_poly_2d(
    px: float, py: float, poly: list[tuple[float, float]], tol: float = 1e-6
) -> bool:
    """Konkav poligon içi kontrolü; kenar üstü de 'içeride' sayılır."""
    n = len(poly)
    if n < 3:
        return False
    inside = False
    edge_tol = max(tol, 1e-3)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        if l2 > 0.0:
            t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
            if ((px - (x1 + t * dx)) ** 2 + (py - (y1 + t * dy)) ** 2) ** 0.5 <= edge_tol:
                return True
        if ((y1 > py) != (y2 > py)) and (
            px < (x2 - x1) * (py - y1) / (y2 - y1 + 1e-30) + x1
        ):
            inside = not inside
    return inside


def frame_endpoints(fr: Any) -> tuple[Any | None, Any | None]:
    ni = getattr(fr, "node_i", None)
    nj = getattr(fr, "node_j", None)
    if ni is not None and nj is not None:
        return ni, nj
    line = getattr(fr, "line", None)
    if line is not None:
        return getattr(line, "p1", None), getattr(line, "p2", None)
    return None, None


def polygon_unit_normal(poly: Any) -> np.ndarray:
    pts = poly_points(poly)
    if len(pts) < 3:
        return np.array([0.0, 0.0, 1.0], dtype=np.float64)

    raw = np.array([coords(p) for p in pts], dtype=np.float64)
    normal = np.zeros(3, dtype=np.float64)
    m = len(raw)
    for i in range(m):
        a, b = raw[i], raw[(i + 1) % m]
        normal[0] += (a[1] - b[1]) * (a[2] + b[2])
        normal[1] += (a[2] - b[2]) * (a[0] + b[0])
        normal[2] += (a[0] - b[0]) * (a[1] + b[1])
    n_len = float(np.linalg.norm(normal))
    return normal / n_len if n_len > 1e-12 else np.array([0.0, 0.0, 1.0], dtype=np.float64)


def build_assoc_plane(poly: Any, *, depth: float | None = None) -> Plane:
    pts = poly_points(poly)
    if len(pts) < 3:
        ucs = UCS.from_axes(
            np.zeros(3, dtype=np.float64),
            np.array([1.0, 0.0, 0.0], dtype=np.float64),
            np.array([0.0, 1.0, 0.0], dtype=np.float64),
        )
        return Plane(ucs=ucs, volume=ViewVolume())

    raw = np.array([coords(p) for p in pts], dtype=np.float64)
    origin = raw[0]
    unit_n = polygon_unit_normal(poly)

    u_vec = None
    for p in raw[1:]:
        cand = (p - origin) - unit_n * float(np.dot(p - origin, unit_n))
        c_len = float(np.linalg.norm(cand))
        if c_len > 1e-12:
            u_vec = cand / c_len
            break
    if u_vec is None:
        ref = np.array([0.0, 1.0, 0.0]) if abs(unit_n[0]) > 0.9 else np.array([1.0, 0.0, 0.0])
        u_vec = np.cross(ref, unit_n)
        u_vec /= float(np.linalg.norm(u_vec))
    v_vec = np.cross(unit_n, u_vec)

    ucs = UCS.from_axes(origin, u_vec, v_vec)
    local_uv = np.array([ucs.world_to_local(c)[:2] for c in raw], dtype=np.float64)
    d = abs(float(getattr(poly, "assoc_depth", 500.0)) if depth is None else float(depth))
    is_strict = bool(getattr(poly, "assoc_strict", True))

    vol = ViewVolume(
        u_min=float(local_uv[:, 0].min()),
        u_max=float(local_uv[:, 0].max()),
        v_min=float(local_uv[:, 1].min()),
        v_max=float(local_uv[:, 1].max()),
        depth_minus=d,
        depth_plus=d,
        mode=VolumeClipMode.STRICT if is_strict else VolumeClipMode.INTERSECT,
    )
    return Plane(ucs=ucs, volume=vol)


def assoc_tolerance(pl: Plane, world_pts: list[np.ndarray] | np.ndarray) -> float:
    vol = pl.volume
    pts_arr = np.asarray(world_pts, dtype=np.float64)
    world = max(1.0, float(np.max(np.abs(pts_arr)))) if pts_arr.size else 1.0
    scale = max(
        1.0,
        abs(float(vol.u_min or 0.0)),
        abs(float(vol.u_max or 0.0)),
        abs(float(vol.v_min or 0.0)),
        abs(float(vol.v_max or 0.0)),
        float(vol.depth_minus or 0.0),
        float(vol.depth_plus or 0.0),
        world,
    )
    return max(scale * 1e-9, world * 32.0 * np.finfo(float).eps)


def _finalize_assoc(poly: Any, result: set[int], write: bool) -> set[int]:
    if write:
        poly.associated = result
        poly.association_revision = int(getattr(poly, "association_revision", 0)) + 1
    return result


def refresh_polygon_assoc(
    poly: Any,
    math_model: Any,
    *,
    force: bool = False,
    write: bool = True,
    excluded_override: set[int] | None = None,
    strict: bool | None = None,
) -> set[int]:
    if not force and not getattr(poly, "assoc_auto", True):
        return set(getattr(poly, "associated", ()) or ())

    pts = poly_points(poly)
    if len(pts) < 3 or math_model is None:
        return set()

    frames = getattr(math_model, "frames", None) or {}
    if not frames:
        return _finalize_assoc(poly, set(), write)

    excluded = (
        {int(x) for x in (getattr(poly, "excluded", ()) or ())}
        if excluded_override is None
        else {int(x) for x in excluded_override}
    )
    valid_items = [
        (int(uid), *endpoints)
        for uid, fr in frames.items()
        if int(uid) not in excluded and all(endpoints := frame_endpoints(fr))
    ]
    if not valid_items:
        return _finalize_assoc(poly, set(), write)

    is_strict = bool(getattr(poly, "assoc_strict", True)) if strict is None else bool(strict)
    ignore_bounds = bool(getattr(poly, "assoc_ignore_bounds", False))
    dist_type = getattr(poly, "dist_type", E.DistType.TWO_WAY)
    apply_direction = (
        bool(getattr(poly, "assoc_direction_filter", True))
        and dist_type != E.DistType.TWO_WAY
    )
    angle_tol = float(getattr(poly, "assoc_angle_tol_deg", 10.0))

    pl = build_assoc_plane(poly)
    ucs, vol = pl.ucs, pl.volume
    d_minus, d_plus = float(vol.depth_minus or 0.0), float(vol.depth_plus or 0.0)
    u_min, u_max = float(vol.u_min or 0.0), float(vol.u_max or 0.0)
    v_min, v_max = float(vol.v_min or 0.0), float(vol.v_max or 0.0)

    world_pts = np.array([coords(n) for n in pts], dtype=np.float64)
    tol = assoc_tolerance(pl, world_pts)

    uids = np.array([item[0] for item in valid_items], dtype=np.int64)
    p1_world = np.array([coords(ni) for _, ni, _ in valid_items], dtype=np.float64)
    p2_world = np.array([coords(nj) for _, _, nj in valid_items], dtype=np.float64)

    origin = np.asarray(ucs.origin, dtype=np.float64)
    u_axis = np.asarray(ucs.u, dtype=np.float64)
    v_axis = np.asarray(ucs.v, dtype=np.float64)
    basis = np.vstack((u_axis, v_axis, np.asarray(ucs.normal, dtype=np.float64)))

    a_loc = (p1_world - origin) @ basis.T
    b_loc = (p2_world - origin) @ basis.T

    z_min, z_max = -d_minus - tol, d_plus + tol
    u_min_t, u_max_t = u_min - tol, u_max + tol
    v_min_t, v_max_t = v_min - tol, v_max + tol

    if is_strict:
        mask = (
            (a_loc[:, 2] >= z_min) & (a_loc[:, 2] <= z_max)
            & (b_loc[:, 2] >= z_min) & (b_loc[:, 2] <= z_max)
        )
        if not ignore_bounds:
            mask &= (
                (a_loc[:, 0] >= u_min_t) & (a_loc[:, 0] <= u_max_t)
                & (a_loc[:, 1] >= v_min_t) & (a_loc[:, 1] <= v_max_t)
                & (b_loc[:, 0] >= u_min_t) & (b_loc[:, 0] <= u_max_t)
                & (b_loc[:, 1] >= v_min_t) & (b_loc[:, 1] <= v_max_t)
            )
    else:
        mask = ~(
            ((a_loc[:, 2] < z_min) & (b_loc[:, 2] < z_min))
            | ((a_loc[:, 2] > z_max) & (b_loc[:, 2] > z_max))
        )
        if not ignore_bounds:
            mask &= ~(
                ((a_loc[:, 0] < u_min_t) & (b_loc[:, 0] < u_min_t))
                | ((a_loc[:, 0] > u_max_t) & (b_loc[:, 0] > u_max_t))
                | ((a_loc[:, 1] < v_min_t) & (b_loc[:, 1] < v_min_t))
                | ((a_loc[:, 1] > v_max_t) & (b_loc[:, 1] > v_max_t))
            )

    cand_indices = np.nonzero(mask)[0]
    if len(cand_indices) == 0:
        return _finalize_assoc(poly, set(), write)

    lower = np.array((u_min, v_min, -d_minus), dtype=np.float64)
    upper = np.array((u_max, v_max, d_plus), dtype=np.float64)
    poly_2d = [(float(loc[0]), float(loc[1])) for loc in ((world_pts - origin) @ basis.T)]

    associated: set[int] = set()
    for idx in cand_indices:
        a, b = a_loc[idx], b_loc[idx]
        if is_strict:
            if not ignore_bounds and not (
                _point_in_poly_2d(a[0], a[1], poly_2d, tol)
                and _point_in_poly_2d(b[0], b[1], poly_2d, tol)
            ):
                continue
        elif not segment_hits_band_and_box(a, b, lower, upper, ignore_bounds=ignore_bounds, tol=tol):
            continue

        if apply_direction and not passes_direction_filter(
            p2_world[idx] - p1_world[idx], u_axis, v_axis, dist_type, angle_tol
        ):
            continue

        associated.add(int(uids[idx]))

    return _finalize_assoc(poly, associated, write)


def resolve_poly_and_area(
    target: Any = None,
    polygon_id: int = 0,
    area_id: int = 0,
    project: Any = None,
) -> tuple[Any | None, Any | None]:
    items = (
        [] if target is None
        else list(target) if isinstance(target, (list, tuple, set))
        else [target]
    )
    poly = area = None
    for it in items:
        tname = type(it).__name__
        if tname == "Polygon":
            poly = it
            st = getattr(it, "structural_elem", None)
            if type(st).__name__ == "Area":
                area = st
        elif tname == "Area":
            area = it
            poly = getattr(it, "polygon", None)

    containers = [getattr(project, "scene", None), getattr(project, "math_model", None)]
    if poly is None and polygon_id:
        pid = int(polygon_id)
        for c in containers:
            polys = getattr(c, "polygons", None)
            if isinstance(polys, dict) and pid in polys:
                poly = polys[pid]
                break
    if area is None and area_id:
        aid = int(area_id)
        for c in containers:
            areas = getattr(c, "areas", None)
            if isinstance(areas, dict) and aid in areas:
                area = areas[aid]
                break
    if poly is None and area is not None:
        poly = getattr(area, "polygon", None)
    if area is None and poly is not None:
        st = getattr(poly, "structural_elem", None)
        if type(st).__name__ == "Area":
            area = st
    return poly, area