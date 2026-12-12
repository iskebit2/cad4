# geometry/point_builder.py
from __future__ import annotations
import numpy as np
from domain.element import Point
from geometry.base_builder import BaseGeometryBuilder


class PointBuilder(BaseGeometryBuilder[Point]):
    def build(self, point: Point) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return self.empty_mesh()

    def build_simple_points(self, point: Point) -> np.ndarray:
        if point is None:
            return self.empty_verts()
        return np.array([
            point.x, point.y, point.z,
            0.0, 0.0, 1.0,
            point.x, point.y, point.z,
        ], dtype=np.float32)