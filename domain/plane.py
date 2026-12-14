# domain/plane.py
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any
import uuid

from app.services.viewport_services import ViewVolume, VolumeClipMode
from domain.ucs import UCS


@dataclass
class Plane:
    """Projede saklanan isimlendirilmiş çalışma düzlemi (UCS + ViewVolume ön ayarı)."""

    name: str = ""
    ucs: UCS = field(default_factory=UCS.global_xy)
    volume: ViewVolume = field(
        default_factory=lambda: ViewVolume(depth_minus=500.0, depth_plus=500.0, mode=VolumeClipMode.CLIP)
    )
    plane_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    is_visible: bool = True
    color: tuple[float, float, float] = (0.35, 0.72, 1.0)

    def __post_init__(self) -> None:
        if not self.name:
            self.name = f"Plane_{self.plane_id[:6]}"

    def apply_to_viewport(self, vp, *, is_2d: bool = True, refocus: bool = True) -> None:
        vp.ucs = copy.deepcopy(self.ucs)
        vp.volume = copy.deepcopy(self.volume)
        vp.set_2d_mode(is_2d, refocus=False)
        vp.invalidate()
        if refocus:
            vp.focus_on_volume()

    def to_dict(self) -> dict[str, Any]:
        return {
            "__type__": "Plane",
            "plane_id": self.plane_id,
            "name": self.name,
            "origin": self.ucs.origin.tolist(),
            "x_axis": self.ucs.x_axis.tolist(),
            "y_axis": self.ucs.y_axis.tolist(),
            "u_min": self.volume.u_min,
            "u_max": self.volume.u_max,
            "v_min": self.volume.v_min,
            "v_max": self.volume.v_max,
            "depth_minus": self.volume.depth_minus,
            "depth_plus": self.volume.depth_plus,
            "mode": self.volume.mode.value,
            "is_visible": self.is_visible,
            "color": list(self.color),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Plane":
        ucs = UCS.from_axes(
            data.get("origin", (0.0, 0.0, 0.0)),
            data.get("x_axis", data.get("u", (1.0, 0.0, 0.0))),
            data.get("y_axis", data.get("v", (0.0, 1.0, 0.0))),
        )
        vol = ViewVolume(
            u_min=data.get("u_min"),
            u_max=data.get("u_max"),
            v_min=data.get("v_min"),
            v_max=data.get("v_max"),
            depth_minus=data.get("depth_minus", 500.0),
            depth_plus=data.get("depth_plus", 500.0),
            mode=VolumeClipMode(data.get("mode", data.get("filter_mode", "clip"))),
        )
        return cls(
            name=str(data.get("name", "")),
            ucs=ucs,
            volume=vol,
            plane_id=str(data.get("plane_id") or uuid.uuid4().hex[:12]),
            is_visible=bool(data.get("is_visible", True)),
            color=tuple(data.get("color", (0.35, 0.72, 1.0))),
        )