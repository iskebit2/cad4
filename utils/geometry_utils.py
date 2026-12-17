# utils/geometry_utils.py
from __future__ import annotations

import math
from typing import Any

import numpy as np
from pyglm import glm

from domain.element import Line


def coords(v: Any) -> tuple[float, float, float]:
    return (float(v.x), float(v.y), float(v.z))


def poly_points(obj: Any) -> list[Any]:
    """Polygon, Area veya nokta listesinden köşe nesnelerini döner."""
    if obj is None:
        return []

    if isinstance(obj, (list, tuple)):
        return list(obj)

    pts = getattr(obj, "points", None)
    if pts is not None:
        return list(pts)

    nodes = getattr(obj, "nodes", None)
    return list(nodes) if nodes is not None else []


def centroid(obj: Any) -> tuple[float, float, float]:
    """Geometrik nesnenin merkez koordinatını döner."""

    if obj is None:
        return (0.0, 0.0, 0.0)

    # Line veya Frame
    line = obj if isinstance(obj, Line) else getattr(obj, "line", None)

    if line is not None:
        p1, p2 = line.p1, line.p2
        return (
            (float(p1.x) + float(p2.x)) / 2,
            (float(p1.y) + float(p2.y)) / 2,
            (float(p1.z) + float(p2.z)) / 2,
        )

    # Polygon, Area veya nokta listesi
    pts = poly_points(obj)

    if not pts:
        return (0.0, 0.0, 0.0)

    n = len(pts)

    return (
        sum(float(p.x) for p in pts) / n,
        sum(float(p.y) for p in pts) / n,
        sum(float(p.z) for p in pts) / n,
    )


def calculate_normal(nodes: Any, use_newell: bool = True) -> glm.vec3:
    pts = poly_points(nodes)
    n = glm.vec3(0.0, 0.0, 0.0)
    if use_newell:
        count = len(pts)
        for i in range(count):
            a = coords(pts[i])
            b = coords(pts[(i + 1) % count])
            n.x += (a[1] - b[1]) * (a[2] + b[2])
            n.y += (a[2] - b[2]) * (a[0] + b[0])
            n.z += (a[0] - b[0]) * (a[1] + b[1])
    else:
        if len(pts) < 3:
            return glm.vec3(0.0, 0.0, 1.0)
        a, b, c = coords(pts[0]), coords(pts[1]), coords(pts[2])
        v1 = glm.vec3(b[0] - a[0], b[1] - a[1], b[2] - a[2])
        v2 = glm.vec3(c[0] - a[0], c[1] - a[1], c[2] - a[2])
        n = glm.cross(v1, v2)
    length = glm.length(n)
    return n / length if length > 1e-9 else glm.vec3(0.0, 0.0, 1.0)


def calculate_plane_axes(nodes: Any) -> tuple[glm.vec3, glm.vec3, glm.vec3]:
    pts = poly_points(nodes)
    if len(pts) < 3:
        return glm.vec3(1.0, 0.0, 0.0), glm.vec3(0.0, 1.0, 0.0), glm.vec3(0.0, 0.0, 1.0)
    N = calculate_normal(pts)
    a = coords(pts[0])
    b = coords(pts[1])
    u = glm.vec3(b[0] - a[0], b[1] - a[1], b[2] - a[2])
    u = u - N * glm.dot(u, N)
    if glm.length(u) < 1e-6:
        u = glm.vec3(1.0, 0.0, 0.0) - N * N.x
    u = glm.normalize(u)
    v = glm.normalize(glm.cross(N, u))
    return u, v, N


def get_plane_frame(obj: Any) -> tuple[glm.vec3, glm.vec3, glm.vec3, glm.vec3]:
    """Polygon veya Area için (origin, u, v, normal) döner."""
    pts = poly_points(obj)
    if len(pts) < 3:
        return (
            glm.vec3(0.0),
            glm.vec3(1.0, 0.0, 0.0),
            glm.vec3(0.0, 1.0, 0.0),
            glm.vec3(0.0, 0.0, 1.0),
        )
    u, v, n = calculate_plane_axes(pts)
    cx, cy, cz = centroid(pts)
    return glm.vec3(cx, cy, cz), u, v, n


def frame_transformation_matrix(frame: Any) -> np.ndarray:
    if frame is None or not getattr(frame, "node_i", None) or not getattr(frame, "node_j", None):
        return np.eye(3, dtype=float)
    from analysis.frame_resolver import compute_local_axes
    R, _ = compute_local_axes(
        coords(frame.node_i),
        coords(frame.node_j),
        beta_deg=float(getattr(frame, "rotation_deg", 0.0)),
    )
    return R.T


def frame_local_axes(frame: Any) -> glm.mat3:
    R_col = frame_transformation_matrix(frame)
    return glm.mat3(
        glm.vec3(float(R_col[0, 0]), float(R_col[1, 0]), float(R_col[2, 0])),
        glm.vec3(float(R_col[0, 1]), float(R_col[1, 1]), float(R_col[2, 1])),
        glm.vec3(float(R_col[0, 2]), float(R_col[1, 2]), float(R_col[2, 2])),
    )


def line_direction(p1: Any, p2: Any) -> tuple[float, float, float]:
    dx = float(p2.x) - float(p1.x)
    dy = float(p2.y) - float(p1.y)
    dz = float(p2.z) - float(p1.z)
    length = math.hypot(dx, dy, dz)
    return (1.0, 0.0, 0.0) if length < 1e-9 else (dx / length, dy / length, dz / length)