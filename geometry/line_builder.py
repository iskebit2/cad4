# geometry/line_builder.py
from __future__ import annotations
import numpy as np
from domain.element import Line
from geometry.base_builder import BaseGeometryBuilder


class LineBuilder(BaseGeometryBuilder[Line]):
    def build(self, line: Line) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return self.empty_mesh()

    def build_simple_lines(self, line: Line) -> np.ndarray:
        if line is None or line.p1 is None or line.p2 is None:
            return self.empty_verts()
        p1, p2 = line.p1, line.p2
        dx = p2.x - p1.x
        dy = p2.y - p1.y
        dz = p2.z - p1.z
        length = float(np.hypot(dx, np.hypot(dy, dz)))
        if length < 1e-9:
            return self.empty_verts()
        nx, ny, nz = dx / length, dy / length, dz / length
        return np.array([
            p1.x, p1.y, p1.z, nx, ny, nz,
            p2.x, p2.y, p2.z, nx, ny, nz,
        ], dtype=np.float32)