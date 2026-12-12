# geometry/link_builder.py

from __future__ import annotations
import numpy as np
from domain.element import Link
from geometry.base_builder import BaseGeometryBuilder, MESH_STRIDE
from geometry.math_utils import UNIT_X, UNIT_Z, normalize


class LinkBuilder(BaseGeometryBuilder[Link]):
    def __init__(self, thickness: float = 15.0):
        self.thickness = float(thickness)

    def build(self, link: Link) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if link is None or link.node_i is None or link.node_j is None:
            return self.empty_mesh()

        start = np.array([link.node_i.x, link.node_i.y, link.node_i.z], dtype=np.float32)
        end = np.array([link.node_j.x, link.node_j.y, link.node_j.z], dtype=np.float32)
        axis = end - start
        length = float(np.linalg.norm(axis))
        if length < 1e-6:
            return self.empty_mesh()

        direction = axis / length
        if abs(float(np.dot(direction, UNIT_Z))) > 0.99:
            right = UNIT_X.copy()
        else:
            right = normalize(np.cross(UNIT_Z, direction), fallback=UNIT_X)
        up = normalize(np.cross(direction, right), fallback=UNIT_Z)

        t = self.thickness
        # Çapraz iki şerit (her açıdan görünür 8 köşe, 4 üçgen)
        verts = np.array([
            *(start + right * t), *up,
            *(start - right * t), *up,
            *(end - right * t),   *up,
            *(end + right * t),   *up,
            *(start + up * t),    *right,
            *(start - up * t),    *right,
            *(end - up * t),      *right,
            *(end + up * t),      *right,
        ], dtype=np.float32).reshape(8, MESH_STRIDE)

        idxs = np.array([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7], dtype=np.uint32)
        color = np.array([1.0, 0.0, 0.0] if link.is_selected else [0.0, 1.0, 0.0], dtype=np.float32)
        colors = np.tile(color, (8, 1))
        return verts.reshape(-1), colors, idxs

    def build_simple_lines(self, link: Link) -> np.ndarray:
        if link is None or link.node_i is None or link.node_j is None:
            return self.empty_verts()
        start = np.array([link.node_i.x, link.node_i.y, link.node_i.z], dtype=np.float32)
        end = np.array([link.node_j.x, link.node_j.y, link.node_j.z], dtype=np.float32)
        axis = end - start
        length = float(np.linalg.norm(axis))
        if length < 1e-6:
            return self.empty_verts()
        d = axis / length
        return np.array([
            start[0], start[1], start[2], d[0], d[1], d[2],
            end[0],   end[1],   end[2],   d[0], d[1], d[2],
        ], dtype=np.float32)