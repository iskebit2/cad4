"""DrawService'ten çıkarılan snap/düzlem sorgu mixin'i. DrawService ve PickService ortak kullanır.

Kullanan sınıf `app` property'si sağlamalıdır.
"""
from __future__ import annotations

from typing import Any

from domain.element import Point


class SnapQueryMixin:
    @property
    def app(self) -> Any:  # DrawService/PickService kendi `app`ini tanımlar; bu yalnızca tip ipucu
        raise NotImplementedError

    def _engine(self) -> Any:
        app = self.app
        return getattr(app, "engine", None) if app is not None else None

    def _active_vp(self):
        app = self.app
        vm = getattr(app, "viewport_manager", None) if app is not None else None
        return vm.active if vm is not None else None

    def _is_2d_plane(self, vp) -> bool:
        return bool(
            vp is not None
            and getattr(vp, "is_2d", False)
            and getattr(vp, "ucs", None) is not None
        )

    @staticmethod
    def _to_point(obj) -> Point | None:
        if obj is None:
            return None
        if isinstance(obj, Point):
            return obj
        if hasattr(obj, "x") and hasattr(obj, "y") and hasattr(obj, "z"):
            return Point(float(obj.x), float(obj.y), float(obj.z))
        return None

    def _project_to_ucs_plane(self, pt_xyz, vp) -> Point:
        x, y, z = float(pt_xyz[0]), float(pt_xyz[1]), float(pt_xyz[2])
        ucs = getattr(vp, "ucs", None) if vp is not None else None
        if ucs is not None and self._is_2d_plane(vp):
            loc = ucs.world_to_local((x, y, z))
            world_pt = ucs.local_to_world((float(loc[0]), float(loc[1]), 0.0))
            return Point(float(world_pt[0]), float(world_pt[1]), float(world_pt[2]))
        return Point(x, y, z)

    def _screen_to_plane_point(self, x: float, y: float, vp) -> Point | None:
        eng = self._engine()
        if eng is None:
            return None
        world = eng.screen_to_world(x, y, vp=vp)
        if world is None:
            return None
        return self._project_to_ucs_plane((world.x, world.y, world.z), vp)

    def _on_plane_snap(self, pt: Point | None, vp, tol_local: float = 1e-3) -> bool:
        if pt is None:
            return False
        if not self._is_2d_plane(vp):
            return True
        ucs = vp.ucs
        w_val = float(ucs.world_to_local((pt.x, pt.y, pt.z))[2])
        vol = getattr(vp, "volume", None)
        if vol is not None and not vol.is_unbounded:
            d_minus = vol.depth_minus if vol.depth_minus is not None else tol_local
            d_plus = vol.depth_plus if vol.depth_plus is not None else tol_local
            return (-d_minus - tol_local) <= w_val <= (d_plus + tol_local)
        return abs(w_val) <= tol_local

    def _query_snap(self, x: float, y: float, active_vp):
        eng = self._engine()
        snap = getattr(eng, "snap", None) if eng is not None else None
        if eng is None or snap is None:
            return None, False, "default"
        cam = active_vp.camera if active_vp is not None else eng.cam
        size = (active_vp.width, active_vp.height) if active_vp is not None else (eng.w, eng.h)
        ucs = getattr(active_vp, "ucs", None) if active_vp is not None else None
        volume = getattr(active_vp, "volume", None) if active_vp is not None else None
        visible_ids = getattr(active_vp, "visible_ids", None) if active_vp is not None else None
        is_2d = bool(getattr(active_vp, "is_2d", False)) if active_vp is not None else False
        raw_target, is_snap, snap_type = snap.find_snap(
            eng,
            x,
            y,
            magnetic=False,
            cam=cam,
            viewport_size=size,
            ucs=ucs if is_2d else None,
            volume=volume if is_2d else None,
            visible_ids=visible_ids,
        )
        target = self._to_point(raw_target)
        if target is not None and not self._on_plane_snap(target, active_vp):
            return None, False, "default"
        return target, is_snap, snap_type

    def _navigation_gesture_active(self) -> bool:
        """Orta/sağ tuş basılı veya Shift+sol (pan/orbit) ise True: modal araç hareketi yutmamalı."""
        app = self.app
        eng = self._engine()
        inp = getattr(app, "input_service", None) if app is not None else None
        state = getattr(
            getattr(inp, "input_manager", None) or getattr(eng, "input", None),
            "state",
            None,
        )
        if state is None:
            return False
        if state.buttons.get(2) or state.buttons.get(1):
            return True
        return bool(state.buttons.get(0) and getattr(state, "shift", False))
