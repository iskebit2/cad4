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