# loads/wind/editor/operations.py
"""
Zone geometri manipülasyonları — saf fonksiyonlar.
"""
import numpy as np

from loads.wind.geometry import (
    _area2,
    close_polygon,
    make_local_sys,
    open_polygon,
    project_3d_to_local_2d,
    split_by_line_2d,
    unproject_local_2d_to_3d,
    valid_polygon,
)
from loads.wind.zone import Zone


def merge_zones(zones: list[Zone], new_label: str | None = None) -> Zone:
    """İki veya daha fazla zone'u tek zone'a birleştirir (convex hull)."""
    if len(zones) < 2:
        raise ValueError("En az 2 zone gerekli.")

    all_pts = []
    for z in zones:
        pts = open_polygon(np.asarray(z.coords, dtype=float))
        all_pts.extend(pts.tolist())

    unique = []
    for p in all_pts:
        if not any(np.allclose(p, q, atol=1e-6) for q in unique):
            unique.append(p)

    if len(unique) < 3:
        raise ValueError("Birleştirme sonucu geçersiz poligon.")

    hull = _convex_hull_2d(np.asarray(unique))
    ref = zones[0]
    return Zone(
        label=new_label or ref.label,
        coords=close_polygon(hull),
        surface=ref.surface,
        table_type=ref.table_type,
        table_type_dir=ref.table_type_dir,
        pitch=ref.pitch,
        kind=ref.kind,
        index=ref.index,
    )


def _convex_hull_2d(pts: np.ndarray) -> np.ndarray:
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]
    if len(pts) <= 1:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)

    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)

    hull = np.array(lower[:-1] + upper[:-1])
    if _area2(hull) < 0:
        hull = hull[::-1]
    return hull


def move_vertex(zone: Zone, vertex_idx: int, new_pos: np.ndarray) -> Zone:
    """Zone'un bir köşesini taşır."""
    coords = open_polygon(np.asarray(zone.coords, dtype=float))
    if vertex_idx < 0 or vertex_idx >= len(coords):
        raise IndexError(f"Vertex index {vertex_idx} aralık dışı.")
    coords[vertex_idx] = np.asarray(new_pos, dtype=float)
    return Zone(
        label=zone.label,
        coords=close_polygon(coords),
        surface=zone.surface,
        table_type=zone.table_type,
        table_type_dir=zone.table_type_dir,
        pitch=zone.pitch,
        kind=zone.kind,
        index=zone.index,
    )


def change_label(zone: Zone, new_label: str, new_table_type: str | None = None) -> Zone:
    """Zone'un label'ını değiştirir."""
    return Zone(
        label=new_label,
        coords=zone.coords.copy(),
        surface=zone.surface,
        table_type=new_table_type or zone.table_type,
        table_type_dir=zone.table_type_dir,
        pitch=zone.pitch,
        kind=zone.kind,
        index=zone.index,
    )


def split_zone(zone: Zone, line_p1: np.ndarray, line_p2: np.ndarray) -> tuple[Zone, Zone]:
    """Zone'u bir doğru ile ikiye böler."""
    coords = open_polygon(np.asarray(zone.coords, dtype=float))
    local_sys = make_local_sys(close_polygon(coords))
    coords_2d = project_3d_to_local_2d(close_polygon(coords), local_sys)

    p1_local = _to_local(line_p1, local_sys)
    p2_local = _to_local(line_p2, local_sys)

    part1_2d, part2_2d = split_by_line_2d(coords_2d, p1_local, p2_local)
    if not (valid_polygon(part1_2d) and valid_polygon(part2_2d)):
        raise ValueError("Zone bölünemedi — çizgi zone'u kesmiyor.")

    part1_3d = unproject_local_2d_to_3d(part1_2d, local_sys)
    part2_3d = unproject_local_2d_to_3d(part2_2d, local_sys)

    return (
        Zone(
            label=zone.label,
            coords=close_polygon(part1_3d),
            surface=zone.surface,
            table_type=zone.table_type,
            table_type_dir=zone.table_type_dir,
            pitch=zone.pitch,
            kind=zone.kind,
            index=zone.index,
        ),
        Zone(
            label=zone.label,
            coords=close_polygon(part2_3d),
            surface=zone.surface,
            table_type=zone.table_type,
            table_type_dir=zone.table_type_dir,
            pitch=zone.pitch,
            kind=zone.kind,
            index=zone.index,
        ),
    )


def _to_local(pt_3d: np.ndarray, local_sys: dict) -> np.ndarray:
    pt = np.asarray(pt_3d, dtype=float)
    vec = pt - local_sys["origin_3d"]
    return np.array([
        float(np.dot(vec, local_sys["u_dir"])),
        float(np.dot(vec, local_sys["v_dir"])),
    ])