# utils/assoc_utils.py
from __future__ import annotations

from typing import Any

import numpy as np

from data import enums as E
from tools.polygon_frame_assoc import (
    passes_direction_filter,
    segment_hits_band_and_box,
)
from utils.geometry_utils import coords, poly_points


def build_assoc_plane(poly: Any, *, depth: float | None = None):
    from domain.plane import Plane
    pl = Plane.from_polygon(poly)
    d = float(getattr(poly, "assoc_depth", 500.0)) if depth is None else float(depth)
    pl.depth_minus = pl.depth_plus = d
    pts = poly_points(poly)
    us = [pl.to_2d(coords(n))[0] for n in pts]
    vs = [pl.to_2d(coords(n))[1] for n in pts]
    if us and vs:
        pl.set_bounds(min(us), max(us), min(vs), max(vs), recenter=False)
    return pl


def assoc_tolerance(pl: Any, world_pts: list[np.ndarray]) -> float:
    scale = max(
        1.0,
        abs(pl.u_min),
        abs(pl.u_max),
        abs(pl.v_min),
        abs(pl.v_max),
        pl.depth_minus,
        pl.depth_plus,
    )
    world = max(1.0, max(float(np.max(np.abs(p))) for p in world_pts)) if world_pts else 1.0
    return max(scale * 1e-9, world * 32.0 * np.finfo(float).eps)


def refresh_polygon_assoc(
    poly: Any,
    math_model: Any,
    *,
    force: bool = False,
    write: bool = True,
    excluded_override: set[int] | None = None,
) -> set[int]:
    if not force and not getattr(poly, "assoc_auto", True):
        return set(getattr(poly, "associated", ()) or ())

    excluded = (
        set(getattr(poly, "excluded", ()) or ())
        if excluded_override is None
        else set(excluded_override)
    )
    pl = build_assoc_plane(poly)
    lower = np.array((pl.u_min, pl.v_min, -pl.depth_minus))
    upper = np.array((pl.u_max, pl.v_max, pl.depth_plus))
    pts = poly_points(poly)
    tol = assoc_tolerance(pl, [np.asarray(coords(n), float) for n in pts])

    dist_type = getattr(poly, "dist_type", E.DistType.TWO_WAY)
    apply_direction = bool(getattr(poly, "assoc_direction_filter", True)) and dist_type != E.DistType.TWO_WAY
    angle_tol = float(getattr(poly, "assoc_angle_tol_deg", 10.0))
    ignore_bounds = bool(getattr(poly, "assoc_ignore_bounds", False))

    associated: set[int] = set()
    for uid, fr in (math_model.frames.items() if math_model else ()):
        p1 = np.asarray(coords(fr.node_i), float)
        p2 = np.asarray(coords(fr.node_j), float)
        a = pl.world_to_local(p1)
        b = pl.world_to_local(p2)
        if not segment_hits_band_and_box(a, b, lower, upper, ignore_bounds=ignore_bounds, tol=tol):
            continue
        if apply_direction and not passes_direction_filter(p2 - p1, pl.u, pl.v, dist_type, angle_tol):
            continue
        if int(uid) in excluded:
            continue
        associated.add(int(uid))

    if write:
        poly.associated = associated
        poly.association_revision = int(getattr(poly, "association_revision", 0)) + 1
    return associated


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
    poly = None
    area = None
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