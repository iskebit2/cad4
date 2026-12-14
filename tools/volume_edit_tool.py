# tools/volume_edit_tool.py
from __future__ import annotations

import numpy as np
from pyglm import glm

from core.camera import screen_ray


class VolumeEditTool:
    HIT_RADIUS_PX = 8.0

    def __init__(self, engine) -> None:
        self.engine = engine
        self.is_active = True
        self.target_vp_name: str | None = None
        self.active_corner: int | None = None
        self._drag_plane_origin: np.ndarray | None = None
        self._drag_plane_normal: np.ndarray | None = None

    @property
    def is_dragging(self) -> bool:
        return self.active_corner is not None and self.target_vp_name is not None

    def _active_view_vp(self):
        vm = getattr(self.engine, "viewport_manager", None)
        return vm.active if vm is not None else None

    @staticmethod
    def _project(camera, pt, w: int, h: int) -> tuple[float, float] | None:
        mvp = camera.get_projection_matrix() * camera.get_view_matrix()
        v4 = mvp * glm.vec4(float(pt[0]), float(pt[1]), float(pt[2]), 1.0)
        if abs(v4.w) < 1e-12:
            return None
        ndc_x, ndc_y, ndc_z = v4.x / v4.w, v4.y / v4.w, v4.z / v4.w
        if ndc_z < -1.0 or ndc_z > 1.0:
            return None
        return ((ndc_x + 1.0) * 0.5 * w, (1.0 - ndc_y) * 0.5 * h)

    def _hit_test(self, x: float, y: float):
        vm = getattr(self.engine, "viewport_manager", None)
        view_vp = self._active_view_vp()
        if vm is None or view_vp is None:
            return None, None, None

        cam = view_vp.camera
        w, h = view_vp.width, view_vp.height
        best = (None, None, None)
        best_d2 = self.HIT_RADIUS_PX ** 2

        for vp in vm.viewports.values():
            vol = getattr(vp, "volume", None)
            if not (vol and getattr(vol, "is_visible", False) and getattr(vol, "is_editable", False)):
                continue
            for idx, c in enumerate(vol.corners_world(vp.ucs)):
                sc = self._project(cam, c, w, h)
                if sc is None:
                    continue
                d2 = (sc[0] - x) ** 2 + (sc[1] - y) ** 2
                if d2 <= best_d2:
                    best_d2 = d2
                    best = (vp.name, idx, np.asarray(c, dtype=float))
        return best

    # ------------------------------------------------------------------
    # InputManager Handler Protokolü
    # ------------------------------------------------------------------
    def handle_click(self, x: float, y: float, button: int) -> bool:
        if button != 0:
            return False
        vp_name, corner_idx, corner_world = self._hit_test(x, y)
        if vp_name is None:
            return False

        view_vp = self._active_view_vp()
        cam = view_vp.camera
        fwd = np.array(
            [cam.target.x - cam.position.x, cam.target.y - cam.position.y, cam.target.z - cam.position.z],
            dtype=float,
        )
        nrm = np.linalg.norm(fwd)
        if nrm < 1e-9:
            return False

        self.target_vp_name = vp_name
        self.active_corner = corner_idx
        self._drag_plane_origin = corner_world
        self._drag_plane_normal = fwd / nrm
        return True

    def handle_move(self, x: float, y: float, dx: float, dy: float) -> bool:
        if not self.is_dragging:
            return False
        vm = getattr(self.engine, "viewport_manager", None)
        view_vp = self._active_view_vp()
        target_vp = vm.get(self.target_vp_name) if vm else None
        if view_vp is None or target_vp is None:
            return False

        ray = screen_ray(view_vp.camera, x, y, view_vp.width, view_vp.height)
        if ray is None:
            return True
        ro, rd = ray
        denom = float(np.dot(self._drag_plane_normal, rd))
        if abs(denom) < 1e-9:
            return True
        t = float(np.dot(self._drag_plane_normal, self._drag_plane_origin - ro)) / denom
        if t < 0.0:
            return True

        hit_world = ro + t * rd
        local_pt = target_vp.ucs.world_to_local(hit_world)
        target_vp.volume.set_corner_local(self.active_corner, local_pt)
        target_vp.invalidate()
        return True

    def handle_release(self, x: float, y: float, button: int) -> bool:
        if button == 0 and self.is_dragging:
            self.active_corner = None
            self.target_vp_name = None
            self._drag_plane_origin = None
            self._drag_plane_normal = None
            return True
        return False

    def handle_key(self, key: int, mods: int) -> bool:
        if key == 256 and self.is_dragging:  # GLFW_KEY_ESCAPE
            self.active_corner = None
            self.target_vp_name = None
            self._drag_plane_origin = None
            self._drag_plane_normal = None
            return True
        return False

    def handle_scroll(self, delta: float) -> bool:
        return False