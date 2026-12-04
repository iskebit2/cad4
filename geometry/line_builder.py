# geometry/line_builder.py
from __future__ import annotations
import numpy as np
from domain.element import Line


class LineBuilder:
    """1B saf geometrik Line için basit segment vertex'leri [x, y, z, nx, ny, nz] üretir."""

    def build_simple_lines(self, line: Line) -> np.ndarray:
        p1, p2 = line.p1, line.p2
        dx = p2.x - p1.x
        dy = p2.y - p1.y
        dz = p2.z - p1.z
        length = float(np.hypot(dx, np.hypot(dy, dz)))
        if length < 1e-9:
            return np.array([], dtype=np.float32)

        nx, ny, nz = dx / length, dy / length, dz / length
        return np.array([
            p1.x, p1.y, p1.z, nx, ny, nz,
            p2.x, p2.y, p2.z, nx, ny, nz,
        ], dtype=np.float32)