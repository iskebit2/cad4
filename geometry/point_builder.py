# geometry/point_builder.py
from __future__ import annotations
import numpy as np
from domain.element import Point


class PointBuilder:
    """0B saf geometrik Point için vertex [x, y, z, nx, ny, nz, cx, cy, cz] üretir."""

    def build_simple_points(self, point: Point) -> np.ndarray:
        return np.array([
            point.x, point.y, point.z,
            0.0, 0.0, 1.0,
            point.x, point.y, point.z,
        ], dtype=np.float32)