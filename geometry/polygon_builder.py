# geometry/polygon_builder.py
from __future__ import annotations

import mapbox_earcut as earcut
import numpy as np

from domain.element import Polygon
from geometry.base_builder import BaseGeometryBuilder, MESH_STRIDE, POINT_STRIDE
from geometry.math_utils import UNIT_Z, compute_plane_axes, normalize


class PolygonBuilder(BaseGeometryBuilder[Polygon]):
    @staticmethod
    def _poly_points(polygon: Polygon) -> list:
        pts = getattr(polygon, "points", None)
        if pts is not None:
            return list(pts)
        return list(getattr(polygon, "nodes", None) or ())

    def build(self, polygon: Polygon) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        poly_pts = self._poly_points(polygon)
        n = len(poly_pts)
        if n < 3:
            return self.empty_mesh()

        points = np.array([[p.x, p.y, p.z] for p in poly_pts], dtype=np.float32)
        u, v, normal = compute_plane_axes(points)

        center = points.mean(axis=0)
        rel = points - center
        pts_2d = np.ascontiguousarray(np.column_stack((rel @ u, rel @ v)), dtype=np.float32)
        tri = earcut.triangulate_float32(pts_2d, np.array([n], dtype=np.uint32))

        verts = np.empty((n, MESH_STRIDE), dtype=np.float32)
        verts[:, :3] = points
        verts[:, 3:] = normal

        if getattr(polygon, "is_selected", False):
            color = np.array([1.0, 0.5, 0.0], dtype=np.float32)
        else:
            base_color = getattr(polygon, "color", (0.8, 0.3, 0.8)) or (0.8, 0.3, 0.8)
            color = np.asarray(base_color[:3], dtype=np.float32)

        colors = np.tile(color, (n, 1))
        return verts.reshape(-1), colors, tri

    def build_simple_lines(self, polygon: Polygon) -> np.ndarray:
        poly_pts = self._poly_points(polygon)
        n = len(poly_pts)
        if n < 2:
            return self.empty_verts()

        points = np.array([[p.x, p.y, p.z] for p in poly_pts], dtype=np.float32)
        if n >= 3:
            _, _, normal = compute_plane_axes(points)
        else:
            normal = normalize(np.cross(points[1] - points[0], UNIT_Z))

        next_idx = (np.arange(n) + 1) % n
        edges = np.empty((n, 2, MESH_STRIDE), dtype=np.float32)
        edges[:, 0, :3] = points
        edges[:, 1, :3] = points[next_idx]
        edges[:, :, 3:] = normal
        return edges.reshape(-1)

    def build_lines(self, polygon: Polygon) -> np.ndarray:
        n = len(self._poly_points(polygon))
        if n < 3:
            return self.empty_indices()
        i = np.arange(n, dtype=np.uint32)
        return np.column_stack((i, (i + 1) % n)).reshape(-1)

    def build_simple_points(self, polygon: Polygon) -> np.ndarray:
        poly_pts = self._poly_points(polygon)
        n = len(poly_pts)
        if n == 0:
            return self.empty_verts()

        points = np.array([[p.x, p.y, p.z] for p in poly_pts], dtype=np.float32)
        verts = np.empty((n, POINT_STRIDE), dtype=np.float32)
        verts[:, :3] = points
        verts[:, 3:6] = UNIT_Z
        verts[:, 6:9] = points
        return verts.reshape(-1)

    def build_simple(self, polygon: Polygon) -> np.ndarray:
        verts, _, idxs = self.build(polygon)
        if len(verts) == 0 or len(idxs) == 0:
            return self.empty_verts()
        return verts.reshape(-1, MESH_STRIDE)[idxs].reshape(-1)