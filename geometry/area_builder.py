# geometry/area_builder.py

from __future__ import annotations

import numpy as np
from domain.element import Area
from geometry.base_builder import BaseGeometryBuilder, MESH_STRIDE
from geometry.math_utils import UNIT_Z, compute_plane_axes
from logging_config import CadLogger

logger = CadLogger.get(__name__)

_QUAD_IDX_OFFSETS = np.array([0, 2, 1, 0, 3, 2], dtype=np.uint32)


class AreaBuilder(BaseGeometryBuilder[Area]):
    def build(self, area: Area) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        import mapbox_earcut as earcut
        raw_nodes = getattr(area, "nodes", None) or []
        n = len(raw_nodes)
        if n < 3:
            return self.empty_mesh()

        points = np.array([[nd.x, nd.y, nd.z] for nd in raw_nodes], dtype=np.float32)
        u, v, normal = compute_plane_axes(points)

        thick = float(getattr(area, "thickness", 0.0) or 0.0) * 0.5
        up = points + normal * thick
        down = points - normal * thick

        center = points.mean(axis=0)
        rel = points - center
        pts_2d = np.ascontiguousarray(np.column_stack((rel @ u, rel @ v)), dtype=np.float32)
        tri = earcut.triangulate_float32(pts_2d, np.array([n], dtype=np.uint32))

        num_tri = len(tri) // 3
        side_verts = 4 * n
        total_verts = side_verts + 2 * n
        total_indices = 6 * n + 6 * num_tri

        verts = np.empty((total_verts, MESH_STRIDE), dtype=np.float32)
        idxs = np.empty(total_indices, dtype=np.uint32)

        # Yan yüzeyler (vektörize)
        next_idx = (np.arange(n) + 1) % n
        v0, v1_pt, v2_pt, v3 = up, up[next_idx], down[next_idx], down

        cross = np.cross(v2_pt - v0, v1_pt - v0)
        norms_len = np.linalg.norm(cross, axis=1, keepdims=True)
        face_normals = np.where(norms_len < 1e-10, UNIT_Z, cross / np.maximum(norms_len, 1e-10))

        side_view = verts[:side_verts].reshape(n, 4, MESH_STRIDE)
        side_view[:, 0, :3] = v0
        side_view[:, 1, :3] = v1_pt
        side_view[:, 2, :3] = v2_pt
        side_view[:, 3, :3] = v3
        side_view[:, :, 3:] = face_normals[:, None, :]

        quad_bases = (np.arange(n, dtype=np.uint32) * 4)[:, None]
        idxs[:6 * n] = (quad_bases + _QUAD_IDX_OFFSETS[None, :]).reshape(-1)

        # Üst yüzey
        top_base = side_verts
        verts[top_base:top_base + n, :3] = up
        verts[top_base:top_base + n, 3:] = normal
        top_idx_start = 6 * n
        idxs[top_idx_start:top_idx_start + num_tri * 3] = top_base + tri

        # Alt yüzey
        bot_base = top_base + n
        verts[bot_base:bot_base + n, :3] = down
        verts[bot_base:bot_base + n, 3:] = -normal
        alt_tri = tri.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1)
        idxs[top_idx_start + num_tri * 3:] = bot_base + alt_tri

        color = np.array([1.0, 1.0, 0.0] if area.is_selected else [0.5, 0.8, 1.0], dtype=np.float32)
        colors = np.tile(color, (total_verts, 1))

        return verts.reshape(-1), colors, idxs

    def build_simple(self, area: Area) -> np.ndarray:
        raw_nodes = getattr(area, "nodes", None) or []
        n = len(raw_nodes)
        if n < 3:
            return self.empty_verts()

        points = np.array([[nd.x, nd.y, nd.z] for nd in raw_nodes], dtype=np.float32)
        _, _, normal = compute_plane_axes(points)
        center = points.mean(axis=0)
        next_idx = (np.arange(n) + 1) % n

        tris = np.empty((n, 3, MESH_STRIDE), dtype=np.float32)
        tris[:, 0, :3] = center
        tris[:, 1, :3] = points
        tris[:, 2, :3] = points[next_idx]
        tris[:, :, 3:] = normal
        return tris.reshape(-1)