# app/services/plane_service.py
from domain.plane import Plane


class PlaneService:
    def __init__(self, app):
        self.app = app
        self._planes: dict[str, "Plane"] = {}
        self._active_id: str | None = None

    def add(self, plane) -> None:
        self._planes[plane.plane_id] = plane

    def remove(self, plane_id: str) -> bool:
        return self._planes.pop(plane_id, None) is not None

    def get(self, plane_id: str):
        return self._planes.get(plane_id)

    def all(self) -> list:
        return list(self._planes.values())

    def activate(self, plane) -> None:
        self._active_id = plane.plane_id

    def deactivate(self) -> None:
        self._active_id = None

    @property
    def active(self):
        return self._planes.get(self._active_id) if self._active_id else None

    def clear(self) -> None:
        self._planes.clear()
        self._active_id = None

    def create_plane(self, name: str | None = None, origin=None, normal=None) -> Plane:
        plane = Plane(
            origin if origin is not None else (0.0, 0.0, 0.0),
            normal if normal is not None else (0.0, 0.0, 1.0),
            name=name or "",
        )
        self.add(plane)
        return plane

    def update_plane(self, plane_id: str, payload: dict) -> Plane | None:
        plane = self.get(plane_id)
        if plane is None:
            return None
        for key, value in payload.items():
            if key in {"name", "depth_minus", "depth_plus", "u_min", "u_max", "v_min", "v_max"}:
                setattr(plane, key, value)
        return plane

    def delete_plane(self, plane_id: str) -> Plane | None:
        plane = self.get(plane_id)
        if plane is None:
            return None
        self.remove(plane_id)
        if self._active_id == plane_id:
            self._active_id = None
        return plane

    def set_active_ucs(self, plane_id: str) -> bool:
        plane = self.get(plane_id)
        if plane is None:
            return False
        self.activate(plane)
        return True

    def reset(self) -> None:
        self.clear()