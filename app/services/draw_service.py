# app/services/draw_service.py
from __future__ import annotations

import time
from typing import TYPE_CHECKING

import glfw

import app.commands as PC
from domain.element import Line, Point, Polygon

if TYPE_CHECKING:
    from app.cad_app import CadApp


class DrawService:
    MOVE_THROTTLE = 0.033

    def __init__(self, app: "CadApp | None" = None) -> None:
        self._app = app
        self.mode = "sequential"
        self.is_active = False
        self.points: list[Point] = []
        self.hover_node: Point | None = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.mouse_world_pos: Point | None = None
        self._last_move = 0.0

    @property
    def app(self) -> "CadApp | None":
        return self._app

    def _emit_cmd(self, command) -> None:
        app = self.app
        if app is not None:
            app.put_command(command)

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
        app = self.app
        eng = getattr(app, "engine", None) if app is not None else None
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
        app = self.app
        eng = getattr(app, "engine", None) if app is not None else None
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

    def start(self, mode: str = "sequential") -> None:
        self.is_active = True
        self.mode = mode
        self.points.clear()
        self.hover_node = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.mouse_world_pos = None

    def cancel(self) -> None:
        self.is_active = False
        self.points.clear()
        self.hover_node = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.mouse_world_pos = None

    def close(self) -> None:
        if self.mode == "line":
            self._close_line()
            return
        if self.mode == "rectangle":
            self._close_rectangle()
            return
        if self.mode in ("single_point", "point"):
            self.cancel()
            return
        if len(self.points) < 3:
            self.cancel()
            return
        self._finalize_polygon(Polygon(points=list(self.points), label=""))

    def on_mouse_move(self, x: float, y: float) -> None:
        if not self.is_active:
            return
        now = time.time()
        if now - self._last_move < self.MOVE_THROTTLE:
            return
        self._last_move = now

        active_vp = self._active_vp()
        target, is_snap, snap_type = self._query_snap(x, y, active_vp)
        self.hover_node = target
        self.hover_is_snap = is_snap
        self.hover_snap_type = snap_type
        self.mouse_world_pos = self._screen_to_plane_point(x, y, active_vp)

        app = self.app
        eng = getattr(app, "engine", None) if app is not None else None
        if eng is not None and hasattr(eng, "update_world_pos"):
            eng.update_world_pos(x, y, vp=active_vp)

    def on_mouse_click(self, x: float, y: float) -> bool:
        if not self.is_active:
            return False

        active_vp = self._active_vp()
        target, _, _ = self._query_snap(x, y, active_vp)
        if target is None:
            target = self._screen_to_plane_point(x, y, active_vp)
        if target is None:
            return True

        if self.mode == "point":
            self._emit_drawn(target)
            self.cancel()
            return True
        if self.mode == "line":
            return self._click_line(target)
        if self.mode == "rectangle":
            self.points.append(target)
            if len(self.points) == 2:
                self._close_rectangle()
            return True
        if self.mode == "single_point":
            self._polygon_from_inside(target)
            return True

        if len(self.points) >= 3 and self._same(target, self.points[0]):
            self.close()
            return True
        if self.points and self._same(target, self.points[-1]):
            return True
        self.points.append(target)
        return True

    def on_key_press(self, key) -> bool:
        if not self.is_active:
            return False
        if key in (glfw.KEY_C, glfw.KEY_ENTER):
            self.close()
            return True
        if key == glfw.KEY_ESCAPE:
            self.cancel()
            return True
        if key == glfw.KEY_BACKSPACE and self.points:
            self.points.pop()
            return True
        return False

    def _click_line(self, target: Point) -> bool:
        if not self.points:
            self.points.append(target)
            return True
        if self._same(target, self.points[0]):
            return True
        self.points.append(target)
        self._close_line()
        return True

    def _close_rectangle(self) -> None:
        if len(self.points) < 2:
            self.cancel()
            return
        corners = [
            Point(x, y, z)
            for x, y, z in self.ucs_rectangle_corners(self.points[0], self.points[1])
        ]
        self._finalize_polygon(Polygon(points=corners, label=""))

    def _polygon_from_inside(self, start: Point) -> None:
        app = self.app
        project = app.current_project if app is not None else None
        math_model = getattr(project, "math_model", None) if project is not None else None

        pool: list[Point] = []
        if math_model is not None:
            for nd in math_model.nodes.values():
                pt = getattr(nd, "point", None)
                pool.append(pt if isinstance(pt, Point) else Point(nd.x, nd.y, nd.z))

        if not pool:
            self.cancel()
            return

        candidates = sorted(
            (pt.distance_to(start), pt)
            for pt in pool
            if not self._same(pt, start)
        )
        near = [start] + [pt for _, pt in candidates[:3]]
        if len(near) < 3:
            self.cancel()
            return
        self._finalize_polygon(Polygon(points=near, label=""))

    def _close_line(self) -> None:
        if len(self.points) < 2:
            self.cancel()
            return
        self._emit_drawn(Line(p1=self.points[0], p2=self.points[1]))
        self.cancel()

    def _finalize_polygon(self, polygon: Polygon) -> None:
        self._emit_drawn(polygon)
        self.cancel()

    def _emit_drawn(self, element) -> None:
        self._emit_cmd(PC.CommitDrawnElement(element=element))

    @staticmethod
    def _same(a, b) -> bool:
        return (
            abs(a.x - b.x) < 1e-3
            and abs(a.y - b.y) < 1e-3
            and abs(a.z - b.z) < 1e-3
        )

    def preview_endpoint(self) -> Point | None:
        if self.hover_node is not None:
            return self._to_point(self.hover_node)
        return self.mouse_world_pos

    def ucs_rectangle_corners(self, p1: Point, p2: Point) -> list[tuple[float, float, float]]:
        vp = self._active_vp()
        ucs = getattr(vp, "ucs", None) if vp is not None else None
        if ucs is None:
            return [
                (p1.x, p1.y, p1.z),
                (p2.x, p1.y, p1.z),
                (p2.x, p2.y, p2.z),
                (p1.x, p2.y, p2.z),
            ]
        l1 = ucs.world_to_local((p1.x, p1.y, p1.z))
        l2 = ucs.world_to_local((p2.x, p2.y, p2.z))
        w_mid = 0.5 * (float(l1[2]) + float(l2[2]))
        pts = [
            ucs.local_to_world((float(l1[0]), float(l1[1]), w_mid)),
            ucs.local_to_world((float(l2[0]), float(l1[1]), w_mid)),
            ucs.local_to_world((float(l2[0]), float(l2[1]), w_mid)),
            ucs.local_to_world((float(l1[0]), float(l2[1]), w_mid)),
        ]
        return [(float(c[0]), float(c[1]), float(c[2])) for c in pts]

    def marker_world_size(self) -> float:
        vp = self._active_vp()
        cam = vp.camera if vp is not None else None
        if cam is None:
            return 50.0
        return max(float(cam.distance) * 0.008, 1e-3)

    def crosshair_verts(self, center_xyz: tuple[float, float, float], size: float) -> list[float]:
        vp = self._active_vp()
        ucs = getattr(vp, "ucs", None) if vp is not None else None
        cx, cy, cz = center_xyz
        if ucs is None:
            return [
                cx - size, cy, cz, cx + size, cy, cz,
                cx, cy - size, cz, cx, cy + size, cz,
            ]
        u_a = [cx - float(ucs.u[0]) * size, cy - float(ucs.u[1]) * size, cz - float(ucs.u[2]) * size]
        u_b = [cx + float(ucs.u[0]) * size, cy + float(ucs.u[1]) * size, cz + float(ucs.u[2]) * size]
        v_a = [cx - float(ucs.v[0]) * size, cy - float(ucs.v[1]) * size, cz - float(ucs.v[2]) * size]
        v_b = [cx + float(ucs.v[0]) * size, cy + float(ucs.v[1]) * size, cz + float(ucs.v[2]) * size]
        return [*u_a, *u_b, *v_a, *v_b]

    def handle_click(self, x: float, y: float, button: int) -> bool:
        if button != 0:
            return False
        self.on_mouse_click(x, y)
        return True

    def handle_release(self, x: float, y: float, button: int) -> bool:
        return False

    def handle_move(self, x: float, y: float, dx: float, dy: float) -> bool:
        if not self.is_active:
            return False
        app = self.app
        eng = getattr(app, "engine", None) if app is not None else None
        inp = getattr(app, "input_service", None) if app is not None else None
        state = getattr(
            getattr(inp, "input_manager", None) or getattr(eng, "input", None),
            "state",
            None,
        )
        if state is not None:
            if state.buttons.get(2) or state.buttons.get(1):
                return False
            if state.buttons.get(0) and getattr(state, "shift", False):
                return False
        self.on_mouse_move(x, y)
        return True

    def handle_key(self, key, mods) -> bool:
        return self.on_key_press(key)

    def handle_scroll(self, delta) -> bool:
        return False