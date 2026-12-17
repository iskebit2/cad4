# loads/wind/editor/picker.py
"""
Ekran uzayında zone/vertex seçimi.
3D ray-polygon kesişimi + ekran mesafesi ile.
"""
import numpy as np

from loads.wind.geometry import make_local_sys, open_polygon, project_3d_to_local_2d
from loads.wind.zone import Zone


def pick_zone_screen(
    camera,
    zones: list[Zone],
    sx: float, sy: float,
    width: int, height: int,
) -> tuple[int | None, float | None]:
    """
    Ekran koordinatındaki zone'u bulur.
    Önce ekran uzayında poligon içinde mi bakar, sonra depth ile en yakını seçer.
    """
    best_idx = None
    best_depth = None

    for idx, z in enumerate(zones):
        coords = np.asarray(z.coords, dtype=float)
        screen = camera.project(coords, width, height)

        # Ekran uzayında poligon içinde mi?
        if not _point_in_polygon_screen(sx, sy, screen[:, :2]):
            continue

        # Depth (ortalama)
        depth = float(np.mean(screen[:, 2]))
        if best_depth is None or depth < best_depth:
            best_depth = depth
            best_idx = idx

    return best_idx, best_depth


def pick_vertex_screen(
    camera,
    zone: Zone,
    sx: float, sy: float,
    width: int, height: int,
    radius_px: float = 10.0,
) -> int | None:
    """
    Seçili zone'un köşelerinden ekran uzayında en yakın olanı döner.
    """
    coords = open_polygon(np.asarray(zone.coords, dtype=float))
    screen = camera.project(coords, width, height)

    best_idx = None
    best_dist = radius_px

    for idx, (px, py) in enumerate(screen[:, :2]):
        dist = float(np.hypot(px - sx, py - sy))
        if dist < best_dist:
            best_dist = dist
            best_idx = idx

    return best_idx


def _point_in_polygon_screen(x: float, y: float, poly_2d: np.ndarray) -> bool:
    """Ray casting 2D."""
    n = len(poly_2d)
    inside = False
    for i in range(n):
        x1, y1 = poly_2d[i]
        x2, y2 = poly_2d[(i + 1) % n]
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1):
            inside = not inside
    return inside