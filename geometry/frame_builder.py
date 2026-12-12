# geometry/frame_builder.py

from __future__ import annotations
import mapbox_earcut as earcut
import numpy as np
from domain.element import Frame
from geometry.base_builder import BaseGeometryBuilder, MESH_STRIDE
from geometry.math_utils import UNIT_X, UNIT_Y, UNIT_Z, normalize
from geometry.profile_generator import ProfileGenerator

_QUAD_IDX_OFFSETS = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)


class FrameBuilder(BaseGeometryBuilder[Frame]):
    def __init__(self):
        self.profile_gen = ProfileGenerator()
        self._profile_cache: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}

    @staticmethod
    def _ensure_closed_cw(profile: np.ndarray) -> np.ndarray:
        if len(profile) < 3:
            return profile
        x, y = profile[:, 0], profile[:, 1]
        signed_area = float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
        return profile[::-1].copy() if signed_area > 0.0 else profile

    def _get_cached_profile(self, section) -> tuple[np.ndarray, np.ndarray]:
        sd = getattr(section, "sd_section", None)
        raw_params = section.profile_params or {}
        cache_key = (
            section.profile_type,
            tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in raw_params.items())),
            id(sd) if sd is not None else 0,
        )
        cached = self._profile_cache.get(cache_key)
        if cached is not None:
            return cached

        params = dict(raw_params)
        if sd is not None:
            params["sd_section"] = sd

        profile = self._ensure_closed_cw(self.profile_gen.get_profile(section.profile_type, params))
        n = len(profile)
        if n >= 3:
            tri = earcut.triangulate_float32(
                np.ascontiguousarray(profile[:, :2], dtype=np.float32),
                np.array([n], dtype=np.uint32),
            )
        else:
            tri = np.empty(0, dtype=np.uint32)

        result = (profile, tri)
        self._profile_cache[cache_key] = result
        return result

    def _prepare_geometry(self, frame: Frame | None) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        empty_2d = np.empty((0, 2), dtype=np.float32)
        empty_3d = np.empty((0, 3), dtype=np.float32)
        empty_tri = np.empty(0, dtype=np.uint32)

        if frame is None or frame.node_i is None or frame.node_j is None or frame.section is None:
            return empty_2d, empty_3d, empty_3d, empty_tri

        profile, tri = self._get_cached_profile(frame.section)
        if len(profile) == 0:
            return empty_2d, empty_3d, empty_3d, empty_tri

        if frame.rotation_deg != 0.0:
            angle = np.radians(frame.rotation_deg)
            c, s = float(np.cos(angle)), float(np.sin(angle))
            r2 = np.array([[c, -s], [s, c]], dtype=np.float32)
            rotated = profile @ r2.T
        else:
            rotated = profile

        start = np.array([frame.node_i.x, frame.node_i.y, frame.node_i.z], dtype=np.float32)
        end = np.array([frame.node_j.x, frame.node_j.y, frame.node_j.z], dtype=np.float32)
        axis = end - start
        length = float(np.linalg.norm(axis))
        if length < 1e-6:
            return empty_2d, empty_3d, empty_3d, empty_tri

        v1 = axis / length
        if abs(float(np.dot(v1, UNIT_Z))) > 0.99:
            v2 = UNIT_Y.copy()
            v3 = -UNIT_X if v1[2] > 0.0 else UNIT_X.copy()
        else:
            v2 = normalize(np.cross(UNIT_Z, v1), fallback=UNIT_Y)
            v3 = normalize(np.cross(v1, v2), fallback=UNIT_Z)

        local = np.zeros((len(rotated), 3), dtype=np.float32)
        local[:, 1] = rotated[:, 0]
        local[:, 2] = rotated[:, 1]

        rot_t = np.vstack((v1, v2, v3))  # R.T
        offset_ring = local @ rot_t
        return profile, start + offset_ring, end + offset_ring, tri

    def build(self, frame: Frame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        profile, start_ring, end_ring, tri = self._prepare_geometry(frame)
        n = len(start_ring)
        if n == 0:
            return self.empty_mesh()

        has_caps = n >= 3 and len(tri) > 0
        side_verts_count = 4 * n
        total_verts = side_verts_count + (2 * n if has_caps else 0)
        total_idxs = 6 * n + (2 * len(tri) if has_caps else 0)

        verts = np.empty((total_verts, MESH_STRIDE), dtype=np.float32)
        idxs = np.empty(total_idxs, dtype=np.uint32)

        # Yan yüzeyler (vektörize)
        next_idx = (np.arange(n) + 1) % n
        v0 = start_ring
        v1 = start_ring[next_idx]
        v2 = end_ring[next_idx]
        v3 = end_ring

        cross = np.cross(v1 - v0, v2 - v0)
        norms_len = np.linalg.norm(cross, axis=1, keepdims=True)
        normals = np.where(norms_len < 1e-10, UNIT_Z, cross / np.maximum(norms_len, 1e-10))

        side_view = verts[:side_verts_count].reshape(n, 4, MESH_STRIDE)
        side_view[:, 0, :3] = v0
        side_view[:, 1, :3] = v1
        side_view[:, 2, :3] = v2
        side_view[:, 3, :3] = v3
        side_view[:, :, 3:] = normals[:, None, :]

        quad_bases = (np.arange(n, dtype=np.uint32) * 4)[:, None]
        idxs[:6 * n] = (quad_bases + _QUAD_IDX_OFFSETS[None, :]).reshape(-1)

        # Başlangıç ve bitiş kapakları
        if has_caps:
            axis_dir = normalize(end_ring[0] - start_ring[0])
            cap_offset = 6 * n
            tri_len = len(tri)

            # Start cap (ters sarım)
            s_base = side_verts_count
            verts[s_base:s_base + n, :3] = start_ring
            verts[s_base:s_base + n, 3:] = -axis_dir
            idxs[cap_offset:cap_offset + tri_len] = s_base + tri.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1)

            # End cap
            e_base = s_base + n
            verts[e_base:e_base + n, :3] = end_ring
            verts[e_base:e_base + n, 3:] = axis_dir
            idxs[cap_offset + tri_len:] = e_base + tri

        if frame.is_selected:
            color = np.array([0.2, 1.0, 0.2], dtype=np.float32)
        else:
            raw_color = getattr(frame.section, "color", (0.5, 0.5, 0.5)) or (0.5, 0.5, 0.5)
            color = np.asarray(raw_color[:3], dtype=np.float32)

        colors = np.tile(color, (total_verts, 1))
        return verts.reshape(-1), colors, idxs

    def build_lines(self, frame: Frame) -> np.ndarray:
        _, start_ring, end_ring, _ = self._prepare_geometry(frame)
        n = len(start_ring)
        if n == 0:
            return self.empty_indices()

        i = np.arange(n, dtype=np.uint32)
        j = (i + 1) % n
        base = 4 * i
        start_cap = 4 * n
        end_cap = 5 * n

        edges = np.column_stack((
            base, base + 3,
            base, base + 1,
            base + 1, base + 2,
            base + 2, base + 3,
            base + 3, base,
            start_cap + i, start_cap + j,
            end_cap + i, end_cap + j,
        )).reshape(-1)
        return edges

    def build_simple_lines(self, frame: Frame) -> np.ndarray:
        if frame is None or frame.node_i is None or frame.node_j is None:
            return self.empty_verts()
        start = np.array([frame.node_i.x, frame.node_i.y, frame.node_i.z], dtype=np.float32)
        end = np.array([frame.node_j.x, frame.node_j.y, frame.node_j.z], dtype=np.float32)
        axis = end - start
        length = float(np.linalg.norm(axis))
        if length < 1e-6:
            return self.empty_verts()
        d = axis / length
        return np.array([
            start[0], start[1], start[2], d[0], d[1], d[2],
            end[0], end[1], end[2], d[0], d[1], d[2],
        ], dtype=np.float32)