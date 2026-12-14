# app/services/polygon_service.py
from __future__ import annotations

from typing import Iterable

import numpy as np

from app.services.viewport_services import ViewVolume, VolumeClipMode
from data import enums as E
from domain.element import Polygon
from domain.plane import Plane
from domain.ucs import UCS
from tools.polygon_frame_assoc import (
    passes_direction_filter,
    segment_hits_band_and_box,
)


def _point_in_poly_2d(
    px: float, py: float, poly: list[tuple[float, float]], tol: float = 1e-6
) -> bool:
    """Konkav poligon içi kontrolü; kenar üstü de 'içeride' sayılır."""
    n = len(poly)
    if n < 3:
        return False
    inside = False
    edge_tol = max(tol, 1e-3)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        if l2 > 0.0:
            t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
            proj_x, proj_y = x1 + t * dx, y1 + t * dy
            if ((px - proj_x) ** 2 + (py - proj_y) ** 2) ** 0.5 <= edge_tol:
                return True
        if ((y1 > py) != (y2 > py)) and (
            px < (x2 - x1) * (py - y1) / (y2 - y1 + 1e-30) + x1
        ):
            inside = not inside
    return inside


def _frame_endpoints(fr):
    ni = getattr(fr, "node_i", None)
    nj = getattr(fr, "node_j", None)
    if ni is not None and nj is not None:
        return ni, nj
    line = getattr(fr, "line", None)
    if line is not None:
        return getattr(line, "p1", None), getattr(line, "p2", None)
    return None, None


class PolygonAssocService:
    """Polygon–Frame ilişkilendirme (assoc) hesaplama servisi."""

    def __init__(self, project) -> None:
        self.project = project
        self.model = getattr(project, "math_model", project)

    def build_assoc_plane(self, poly: Polygon, *, depth: float | None = None) -> Plane:
        coords = np.array([(p.x, p.y, p.z) for p in poly.points], dtype=np.float64)
        origin = coords[0]

        # Newell normali
        normal = np.zeros(3, dtype=np.float64)
        m = len(coords)
        for i in range(m):
            a, b = coords[i], coords[(i + 1) % m]
            normal += np.array([
                (a[1] - b[1]) * (a[2] + b[2]),
                (a[2] - b[2]) * (a[0] + b[0]),
                (a[0] - b[0]) * (a[1] + b[1]),
            ])
        n_len = float(np.linalg.norm(normal))
        unit_n = normal / n_len if n_len > 1e-12 else np.array([0.0, 0.0, 1.0])

        u_vec = None
        for p in coords[1:]:
            cand = (p - origin) - unit_n * float(np.dot(p - origin, unit_n))
            c_len = float(np.linalg.norm(cand))
            if c_len > 1e-12:
                u_vec = cand / c_len
                break
        if u_vec is None:
            ref = np.array([0.0, 1.0, 0.0]) if abs(unit_n[0]) > 0.9 else np.array([1.0, 0.0, 0.0])
            u_vec = np.cross(ref, unit_n)
            u_vec /= float(np.linalg.norm(u_vec))
        v_vec = np.cross(unit_n, u_vec)

        ucs = UCS.from_axes(origin, u_vec, v_vec)
        local_uv = np.array([ucs.world_to_local(c)[:2] for c in coords], dtype=np.float64)
        d = abs(poly.assoc_depth if depth is None else float(depth))

        vol = ViewVolume(
            u_min=float(local_uv[:, 0].min()),
            u_max=float(local_uv[:, 0].max()),
            v_min=float(local_uv[:, 1].min()),
            v_max=float(local_uv[:, 1].max()),
            depth_minus=d,
            depth_plus=d,
            mode=VolumeClipMode.STRICT if getattr(poly, "assoc_strict", True) else VolumeClipMode.INTERSECT,
        )
        return Plane(ucs=ucs, volume=vol)

    def compute(
        self,
        poly: Polygon,
        *,
        force: bool = False,
        excluded_override: set[int] | None = None,
        strict: bool | None = None,
    ) -> set[int]:
        if not force and not poly.assoc_auto:
            return set(poly.associated)
        if not poly.is_valid():
            return set()

        frames = getattr(self.model, "frames", None) if self.model is not None else None
        if not frames:
            return set()

        excluded = poly.excluded if excluded_override is None else excluded_override
        is_strict = getattr(poly, "assoc_strict", True) if strict is None else bool(strict)

        pl = self.build_assoc_plane(poly)
        tol = self._tolerance(pl, poly)
        apply_direction = (
            poly.assoc_direction_filter and poly.dist_type != E.DistType.TWO_WAY
        )

        # Geçerli uç düğümleri olan frame'leri tek seferde vektörize et
        valid_items = []
        for uid, fr in frames.items():
            if uid in excluded:
                continue
            ni, nj = _frame_endpoints(fr)
            if ni is not None and nj is not None:
                valid_items.append((int(uid), ni, nj))

        if not valid_items:
            return set()

        uids = np.array([item[0] for item in valid_items], dtype=np.int64)
        p1_world = np.array(
            [(ni.x, ni.y, ni.z) for _, ni, _ in valid_items],
            dtype=np.float64,
        )
        p2_world = np.array(
            [(nj.x, nj.y, nj.z) for _, _, nj in valid_items],
            dtype=np.float64,
        )

        ucs = pl.ucs
        vol = pl.volume
        origin = np.asarray(ucs.origin, dtype=np.float64)
        u_axis = np.asarray(ucs.u, dtype=np.float64)
        v_axis = np.asarray(ucs.v, dtype=np.float64)
        n_axis = np.asarray(ucs.normal, dtype=np.float64)
        basis = np.vstack((u_axis, v_axis, n_axis)).astype(np.float64)

        a_loc = (p1_world - origin) @ basis.T
        b_loc = (p2_world - origin) @ basis.T

        d_minus = float(vol.depth_minus or 0.0)
        d_plus = float(vol.depth_plus or 0.0)
        vol_u_min = float(vol.u_min or 0.0)
        vol_u_max = float(vol.u_max or 0.0)
        vol_v_min = float(vol.v_min or 0.0)
        vol_v_max = float(vol.v_max or 0.0)

        z_min, z_max = -d_minus - tol, d_plus + tol
        u_min, u_max = vol_u_min - tol, vol_u_max + tol
        v_min, v_max = vol_v_min - tol, vol_v_max + tol

        if is_strict:
            mask = (
                (a_loc[:, 2] >= z_min) & (a_loc[:, 2] <= z_max)
                & (b_loc[:, 2] >= z_min) & (b_loc[:, 2] <= z_max)
            )
            if not poly.assoc_ignore_bounds:
                mask &= (
                    (a_loc[:, 0] >= u_min) & (a_loc[:, 0] <= u_max)
                    & (a_loc[:, 1] >= v_min) & (a_loc[:, 1] <= v_max)
                    & (b_loc[:, 0] >= u_min) & (b_loc[:, 0] <= u_max)
                    & (b_loc[:, 1] >= v_min) & (b_loc[:, 1] <= v_max)
                )
        else:
            mask = ~(
                ((a_loc[:, 2] < z_min) & (b_loc[:, 2] < z_min))
                | ((a_loc[:, 2] > z_max) & (b_loc[:, 2] > z_max))
            )
            if not poly.assoc_ignore_bounds:
                mask &= ~(
                    ((a_loc[:, 0] < u_min) & (b_loc[:, 0] < u_min))
                    | ((a_loc[:, 0] > u_max) & (b_loc[:, 0] > u_max))
                    | ((a_loc[:, 1] < v_min) & (b_loc[:, 1] < v_min))
                    | ((a_loc[:, 1] > v_max) & (b_loc[:, 1] > v_max))
                )

        cand_indices = np.nonzero(mask)[0]
        if len(cand_indices) == 0:
            return set()

        lower = np.array((vol_u_min, vol_v_min, -d_minus), dtype=np.float64)
        upper = np.array((vol_u_max, vol_v_max, d_plus), dtype=np.float64)
        poly_2d = [
            (float(loc[0]), float(loc[1]))
            for loc in (ucs.world_to_local((p.x, p.y, p.z)) for p in poly.points)
        ]

        result: set[int] = set()
        for idx in cand_indices:
            a = a_loc[idx]
            b = b_loc[idx]

            if is_strict:
                if not poly.assoc_ignore_bounds and not (
                    _point_in_poly_2d(a[0], a[1], poly_2d, tol)
                    and _point_in_poly_2d(b[0], b[1], poly_2d, tol)
                ):
                    continue
            else:
                if not segment_hits_band_and_box(
                    a, b, lower, upper, ignore_bounds=poly.assoc_ignore_bounds, tol=tol
                ):
                    continue

            if apply_direction and not passes_direction_filter(
                p2_world[idx] - p1_world[idx],
                u_axis,
                v_axis,
                poly.dist_type,
                poly.assoc_angle_tol_deg,
            ):
                continue

            result.add(int(uids[idx]))

        return result

    def write(self, poly: Polygon, associated: set[int]) -> None:
        poly.associated = set(associated)
        poly.association_revision += 1
        if hasattr(self.project, "polygon_analysis_data"):
            self.project.polygon_analysis_data(poly).associated_frame_ids = sorted(associated)
        poly.mark_dirty()

    def refresh(
        self,
        poly: Polygon,
        *,
        force: bool = False,
        write: bool = True,
        excluded_override: set[int] | None = None,
        strict: bool | None = None,
    ) -> set[int]:
        res = self.compute(
            poly,
            force=force,
            excluded_override=excluded_override,
            strict=strict,
        )
        if write:
            self.write(poly, res)
        return res

    def refresh_many(
        self,
        polys: Iterable[Polygon],
        *,
        force: bool = False,
        write: bool = True,
    ) -> dict[int, set[int]]:
        return {
            int(p.unique_id): self.refresh(p, force=force, write=write)
            for p in polys
        }

    @staticmethod
    def _tolerance(pl, poly) -> float:
        vol = getattr(pl, "volume", None)
        u_min = getattr(vol, "u_min", None) if vol is not None else getattr(pl, "u_min", 0.0)
        u_max = getattr(vol, "u_max", None) if vol is not None else getattr(pl, "u_max", 0.0)
        v_min = getattr(vol, "v_min", None) if vol is not None else getattr(pl, "v_min", 0.0)
        v_max = getattr(vol, "v_max", None) if vol is not None else getattr(pl, "v_max", 0.0)
        d_minus = getattr(vol, "depth_minus", None) if vol is not None else getattr(pl, "depth_minus", 0.0)
        d_plus = getattr(vol, "depth_plus", None) if vol is not None else getattr(pl, "depth_plus", 0.0)

        pts = getattr(poly, "points", None) or getattr(poly, "nodes", ()) or ()
        world = max(
            1.0,
            max((max(abs(float(p.x)), abs(float(p.y)), abs(float(p.z))) for p in pts), default=1.0),
        )
        scale = max(
            1.0,
            abs(float(u_min or 0.0)),
            abs(float(u_max or 0.0)),
            abs(float(v_min or 0.0)),
            abs(float(v_max or 0.0)),
            float(d_minus or 0.0),
            float(d_plus or 0.0),
            world,
        )
        return max(scale * 1e-9, world * 32.0 * np.finfo(float).eps)