# app/services/plane_service.py
from __future__ import annotations

import copy
from domain.plane import Plane
from domain.ucs import UCS
from app.services.viewport_services import ViewVolume, VolumeClipMode


class PlaneService:
    def __init__(self, app):
        self.app = app
        self._fallback_planes: dict[str, Plane] = {}
        self._active_id: str | None = None

    @property
    def _planes(self) -> dict[str, Plane]:
        proj = getattr(self.app, "current_project", None)
        if proj is None:
            ps = getattr(self.app, "project_service", None)
            proj = getattr(ps, "project", None) if ps is not None else None
        if proj is not None:
            planes = getattr(proj, "planes", None)
            if planes is None:
                planes = {}
                proj.planes = planes
            return planes
        return self._fallback_planes

    def add(self, plane: Plane) -> Plane:
        self._planes[plane.plane_id] = plane
        return plane

    def remove(self, plane_id: str) -> bool:
        removed = self._planes.pop(plane_id, None) is not None
        if self._active_id == plane_id:
            self._active_id = None
        return removed

    def get(self, plane_id: str) -> Plane | None:
        return self._planes.get(plane_id)

    def all(self) -> list[Plane]:
        return list(self._planes.values())

    def activate(self, plane: Plane, *, apply_to_viewport: bool = False, is_2d: bool = True) -> None:
        """Düzlemi havuza kaydedip seçili kılar; `apply_to_viewport=True` verilmedikçe viewport'a dokunmaz."""
        if plane is None:
            return
        self._planes.setdefault(plane.plane_id, plane)
        self._active_id = plane.plane_id
        if apply_to_viewport:
            self.apply_to_active_viewport(plane, is_2d=is_2d, refocus=True)

    def apply_to_viewport(self, vp, plane: Plane, *, is_2d: bool = True, refocus: bool = True) -> bool:
        """Belirli bir viewport'a düzlemi uygular."""
        if vp is None or plane is None:
            return False
        if hasattr(plane, "apply_to_viewport"):
            plane.apply_to_viewport(vp, is_2d=is_2d, refocus=refocus)
        else:
            vp.ucs = copy.deepcopy(plane.ucs)
            vp.volume = copy.deepcopy(plane.volume)
            vp.set_2d_mode(is_2d, refocus=refocus)
        return True

    def apply_to_active_viewport(self, plane: Plane, *, is_2d: bool = True, refocus: bool = True) -> bool:
        vm = getattr(self.app, "viewport_manager", None)
        vp = vm.active if vm is not None else None
        return self.apply_to_viewport(vp, plane, is_2d=is_2d, refocus=refocus)

    def deactivate(self) -> None:
        self._active_id = None

    @property
    def active(self) -> Plane | None:
        return self._planes.get(self._active_id) if self._active_id else None

    def clear(self) -> None:
        self._fallback_planes.clear()
        self._active_id = None

    def create_plane(
        self,
        name: str | None = None,
        origin=None,
        normal=None,
        depth: float = 500.0,
    ) -> Plane:
        o = origin if origin is not None else (0.0, 0.0, 0.0)
        n = normal if normal is not None else (0.0, 0.0, 1.0)
        import numpy as np
        n_vec = np.asarray(n, dtype=float)
        n_vec /= max(float(np.linalg.norm(n_vec)), 1e-12)
        ref = np.array([0.0, 1.0, 0.0]) if abs(n_vec[0]) > 0.9 else np.array([1.0, 0.0, 0.0])
        u_vec = np.cross(ref, n_vec)
        u_vec /= float(np.linalg.norm(u_vec))
        v_vec = np.cross(n_vec, u_vec)

        plane = Plane(
            name=name or "",
            ucs=UCS.from_axes(o, u_vec, v_vec),
            volume=ViewVolume(depth_minus=depth, depth_plus=depth, mode=VolumeClipMode.CLIP),
        )
        return self.add(plane)

    def update_plane(self, plane_id: str, payload: dict) -> Plane | None:
        plane = self.get(plane_id)
        if plane is None:
            return None
        for key, value in payload.items():
            if key in {"name", "is_visible", "color"}:
                setattr(plane, key, value)
            elif key in {"depth_minus", "depth_plus", "u_min", "u_max", "v_min", "v_max"}:
                setattr(plane.volume, key, value)
        return plane

    def delete_plane(self, plane_id: str) -> Plane | None:
        plane = self.get(plane_id)
        if plane is None:
            return None
        self.remove(plane_id)
        return plane

    def set_active_ucs(self, plane_id: str, *, is_2d: bool = True, apply_to_viewport: bool = False) -> bool:
        plane = self.get(plane_id)
        if plane is None:
            return False
        self.activate(plane, apply_to_viewport=apply_to_viewport, is_2d=is_2d)
        return True

    def reset(self) -> None:
        self._fallback_planes.clear()
        self._active_id = None