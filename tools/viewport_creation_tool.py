# tools/viewport_creation_tool.py
from __future__ import annotations

import time

import numpy as np
from pyglm import glm

from core.input_codes import Key
from domain.element import Point
from viewport.viewport import ViewUCS, ViewVolume
from viewport.viewport_panel import ViewportPanel

try:
    from OpenGL.GL import (
        GL_ARRAY_BUFFER,
        GL_BLEND,
        GL_DEPTH_TEST,
        GL_FALSE,
        GL_FLOAT,
        GL_LINES,
        GL_ONE_MINUS_SRC_ALPHA,
        GL_SRC_ALPHA,
        GL_STREAM_DRAW,
        GL_TRIANGLES,
        glBindBuffer,
        glBindVertexArray,
        glBlendFunc,
        glBufferData,
        glDeleteBuffers,
        glDeleteVertexArrays,
        glDisable,
        glDrawArrays,
        glEnable,
        glEnableVertexAttribArray,
        glGenBuffers,
        glGenVertexArrays,
        glUniform4f,
        glUniformMatrix4fv,
        glVertexAttribPointer,
    )
    _HAS_GL = True
except Exception:
    _HAS_GL = False


class ViewportCreationTool:
    MOVE_THROTTLE = 0.033

    def __init__(self, engine, app=None) -> None:
        self.engine = engine
        self.app = app
        self.mode = "3pt"
        self.is_active = False
        self.points: list[Point] = []
        self.hover_node: Point | None = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.mouse_world_pos: Point | None = None
        self.is_2d = True
        self.default_depth_minus = 1000.0
        self.default_depth_plus = 1000.0
        self.name_prefix: str | None = None
        self.on_created = None
        self.preview_vao = None
        self.preview_vbo = None
        self._last_move = 0.0

    def start(
        self,
        mode: str = "3pt",
        is_2d: bool = True,
        depth_minus: float = 1000.0,
        depth_plus: float = 1000.0,
        name_prefix: str | None = None,
        on_created=None,
    ) -> None:
        self.is_active = True
        self.mode = mode
        self.is_2d = bool(is_2d)
        self.default_depth_minus = max(0.0, float(depth_minus))
        self.default_depth_plus = max(0.0, float(depth_plus))
        self.name_prefix = name_prefix
        self.on_created = on_created
        self.points.clear()
        self.hover_node = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.mouse_world_pos = None

    def cancel(self) -> None:
        self.is_active = False
        self.on_created = None
        self.points.clear()
        self.hover_node = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.mouse_world_pos = None

    def _finalize(self) -> None:
        built = self._build_ucs_and_volume()
        cb = self.on_created
        if built is None:
            self.cancel()
            return
        ucs, volume, hint = built

        if callable(cb):
            self.cancel()
            cb(ucs, volume, hint)
            return

        ui = getattr(self.app, "ui", None) if self.app is not None else None
        if ui is not None and hasattr(ui, "open_viewport_on_plane"):
            ui.open_viewport_on_plane(hint, ucs, volume, is_2d=self.is_2d)
            self.cancel()
            return

        vm = getattr(self.engine, "viewport_manager", None)
        if vm is not None:
            name = vm.next_name(hint)
            vm.create_viewport(name=name, ucs=ucs, volume=volume, is_2d=self.is_2d)
            if ui is not None and hasattr(ui, "_viewport_panels"):
                ui._viewport_panels.append(ViewportPanel(ui, name, vm))
        self.cancel()

    def _active_vp(self):
        vm = getattr(self.engine, "viewport_manager", None)
        return vm.active if vm is not None else None

    def _point_on_active_plane(self, x: float, y: float, vp=None) -> Point | None:
        target_vp = vp or self._active_vp()
        world = self.engine.screen_to_world(x, y, vp=target_vp)
        if world is None:
            return None
        ucs = getattr(target_vp, "ucs", None) if target_vp is not None else None
        if ucs is not None:
            loc = ucs.world_to_local((world.x, world.y, world.z))
            on_p = ucs.local_to_world((float(loc[0]), float(loc[1]), 0.0))
            return Point(float(on_p[0]), float(on_p[1]), float(on_p[2]))
        return Point(float(world.x), float(world.y), float(world.z))

    def _query_snap(self, x: float, y: float, active_vp):
        eng = self.engine
        cam = active_vp.camera if active_vp else eng.cam
        size = (active_vp.width, active_vp.height) if active_vp else (eng.w, eng.h)
        ucs = getattr(active_vp, "ucs", None) if active_vp else None
        volume = getattr(active_vp, "volume", None) if active_vp else None
        visible_ids = getattr(active_vp, "visible_ids", None) if active_vp else None
        return eng.snap.find_snap(
            eng,
            x,
            y,
            magnetic=False,
            cam=cam,
            viewport_size=size,
            ucs=ucs,
            volume=volume,
            visible_ids=visible_ids,
        )

    def _required_points(self) -> int:
        if self.mode == "2pt_z":
            return 2
        if self.mode == "box":
            return 3
        return 3

    def on_mouse_move(self, x: float, y: float) -> None:
        if not self.is_active:
            return
        now = time.perf_counter()
        if now - self._last_move < self.MOVE_THROTTLE:
            return
        self._last_move = now

        active_vp = self._active_vp()
        target, is_snap, snap_type = self._query_snap(x, y, active_vp)
        self.hover_node = target
        self.hover_is_snap = is_snap
        self.hover_snap_type = snap_type
        self.mouse_world_pos = self._point_on_active_plane(x, y, vp=active_vp)
        self.engine.update_world_pos(x, y, vp=active_vp)

    def on_mouse_click(self, x: float, y: float) -> bool:
        if not self.is_active:
            return False

        active_vp = self._active_vp()
        target, _, _ = self._query_snap(x, y, active_vp)
        if target is None:
            target = self._point_on_active_plane(x, y, vp=active_vp)
        if target is None:
            return True

        if self.points and self._same(target, self.points[-1]):
            return True

        self.points.append(target)
        if len(self.points) >= self._required_points():
            self._finalize()
        return True

    def on_key_press(self, key: int) -> bool:
        if not self.is_active:
            return False
        if key == Key.ESCAPE:
            self.cancel()
            return True
        if key == Key.BACKSPACE and self.points:
            self.points.pop()
            return True
        if key in (Key.ENTER, Key.KP_ENTER):
            if len(self.points) >= 2 and self.mode == "2pt_z":
                self._finalize()
            elif len(self.points) >= 3:
                self._finalize()
            return True
        return False

    def _build_ucs_and_volume(self) -> tuple[ViewUCS, ViewVolume, str] | None:
        pts = self.points
        if self.mode == "2pt_z":
            if len(pts) < 2:
                return None
            p0 = (pts[0].x, pts[0].y, pts[0].z)
            p1 = (pts[1].x, pts[1].y, pts[1].z)
            ucs = ViewUCS.from_2_points_z_up(p0, p1)
            l1 = ucs.world_to_local(p1)
            u_span = float(l1[0])
            pad = max(abs(u_span) * 0.1, 250.0)
            volume = ViewVolume(
                u_min=min(0.0, u_span) - pad,
                u_max=max(0.0, u_span) + pad,
                v_min=-self.default_depth_minus,
                v_max=None,
                depth_minus=self.default_depth_minus,
                depth_plus=self.default_depth_plus,
            )
            math_model = getattr(self.engine, "math_model", None)
            if math_model is not None and getattr(math_model, "nodes", None):
                vs = [float(ucs.world_to_local((n.x, n.y, n.z))[1]) for n in math_model.nodes.values()]
                if vs:
                    volume.v_min = min(vs) - pad
                    volume.v_max = max(vs) + pad
            hint = self.name_prefix or "Elevation"
            return ucs, volume, hint

        if len(pts) < 3:
            return None
        p0 = (pts[0].x, pts[0].y, pts[0].z)
        p1 = (pts[1].x, pts[1].y, pts[1].z)
        p2 = (pts[2].x, pts[2].y, pts[2].z)
        ucs = ViewUCS.from_3_points(p0, p1, p2)
        if self.mode == "box":
            l1 = ucs.world_to_local(p1)
            l2 = ucs.world_to_local(p2)
            u_vals = [0.0, float(l1[0]), float(l2[0])]
            v_vals = [0.0, float(l1[1]), float(l2[1])]
            pad = 100.0
            volume = ViewVolume(
                u_min=min(u_vals) - pad,
                u_max=max(u_vals) + pad,
                v_min=min(v_vals) - pad,
                v_max=max(v_vals) + pad,
                depth_minus=self.default_depth_minus,
                depth_plus=self.default_depth_plus,
            )
            hint = self.name_prefix or "Section Box"
            return ucs, volume, hint

        volume = ViewVolume(
            depth_minus=self.default_depth_minus,
            depth_plus=self.default_depth_plus,
        )
        hint = self.name_prefix or "UCS View"
        return ucs, volume, hint

    @staticmethod
    def _same(a, b) -> bool:
        return (
            abs(a.x - b.x) < 1e-3
            and abs(a.y - b.y) < 1e-3
            and abs(a.z - b.z) < 1e-3
        )

    def _preview_endpoint(self) -> Point | None:
        if self.hover_node is not None:
            if isinstance(self.hover_node, Point):
                return self.hover_node
            return Point(self.hover_node.x, self.hover_node.y, self.hover_node.z)
        return self.mouse_world_pos

    def _ensure_buffer(self) -> None:
        if not _HAS_GL or self.preview_vao is not None:
            return
        self.preview_vao = glGenVertexArrays(1)
        self.preview_vbo = glGenBuffers(1)

    def _marker_world_size(self) -> float:
        vp = self._active_vp()
        cam = vp.camera if vp else self.engine.cam
        if cam is None:
            return 50.0
        return max(float(cam.distance) * 0.008, 1e-3)

    def render_preview(self, mvp, shader) -> None:
        if not _HAS_GL or not self.is_active or shader is None:
            return
        self._ensure_buffer()

        glDisable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        shader.use()
        mvp_loc = shader.get_loc("mvp")
        if mvp_loc != -1:
            glUniformMatrix4fv(mvp_loc, 1, GL_FALSE, glm.value_ptr(mvp))
        color_loc = shader.get_loc("uColor")
        if color_loc == -1:
            glEnable(GL_DEPTH_TEST)
            return

        glBindVertexArray(self.preview_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.preview_vbo)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 12, None)

        marker_sz = self._marker_world_size()
        endpoint = self._preview_endpoint()

        for pt in self.points:
            verts = self._crosshair_verts((pt.x, pt.y, pt.z), marker_sz)
            self._upload_draw(color_loc, verts, GL_LINES, 4, (0.3, 0.9, 1.0, 1.0))

        if len(self.points) == 1 and endpoint is not None:
            p0 = self.points[0]
            verts = np.array([p0.x, p0.y, p0.z, endpoint.x, endpoint.y, endpoint.z], np.float32)
            self._upload_draw(color_loc, verts, GL_LINES, 2, (0.2, 0.85, 1.0, 0.95))

        elif len(self.points) >= 2:
            p0, p1 = self.points[0], self.points[1]
            axis_u = np.array([p1.x - p0.x, p1.y - p0.y, p1.z - p0.z], dtype=float)
            norm_u = float(np.linalg.norm(axis_u))
            if norm_u > 1e-6:
                u_hat = axis_u / norm_u
                verts = np.array([p0.x, p0.y, p0.z, p1.x, p1.y, p1.z], np.float32)
                self._upload_draw(color_loc, verts, GL_LINES, 2, (1.0, 0.35, 0.35, 1.0))

                if self.mode == "2pt_z":
                    z_up = np.array([0.0, 0.0, 1.0], dtype=float)
                    if abs(float(np.dot(u_hat, z_up))) > 0.99:
                        z_up = np.array([0.0, 1.0, 0.0], dtype=float)
                    v_hat = z_up - np.dot(z_up, u_hat) * u_hat
                    v_hat /= max(float(np.linalg.norm(v_hat)), 1e-9)
                    p2_xyz = np.array([p0.x, p0.y, p0.z]) + v_hat * norm_u
                    p3_xyz = np.array([p1.x, p1.y, p1.z]) + v_hat * norm_u
                    c0 = (p0.x, p0.y, p0.z)
                    c1 = (p1.x, p1.y, p1.z)
                    c2 = (float(p3_xyz[0]), float(p3_xyz[1]), float(p3_xyz[2]))
                    c3 = (float(p2_xyz[0]), float(p2_xyz[1]), float(p2_xyz[2]))
                    self._draw_quad(color_loc, c0, c1, c2, c3)
                elif endpoint is not None:
                    p2_v = endpoint
                    c0 = (p0.x, p0.y, p0.z)
                    c1 = (p1.x, p1.y, p1.z)
                    c2 = (p1.x + (p2_v.x - p0.x), p1.y + (p2_v.y - p0.y), p1.z + (p2_v.z - p0.z))
                    c3 = (p2_v.x, p2_v.y, p2_v.z)
                    self._draw_quad(color_loc, c0, c1, c2, c3)

        if self.hover_is_snap and self.hover_node is not None:
            hn = self.hover_node
            verts = self._crosshair_verts((hn.x, hn.y, hn.z), marker_sz * 1.4)
            self._upload_draw(color_loc, verts, GL_LINES, 4, (0.2, 1.0, 0.2, 1.0))

        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        glEnable(GL_DEPTH_TEST)

    def _draw_quad(self, color_loc, c0, c1, c2, c3) -> None:
        fill = np.array([*c0, *c1, *c2, *c0, *c2, *c3], np.float32)
        self._upload_draw(color_loc, fill, GL_TRIANGLES, 6, (0.2, 0.75, 1.0, 0.22))
        edges = np.array([*c0, *c1, *c1, *c2, *c2, *c3, *c3, *c0], np.float32)
        self._upload_draw(color_loc, edges, GL_LINES, 8, (0.3, 0.9, 1.0, 0.95))

    def _crosshair_verts(self, center_xyz: tuple[float, float, float], size: float) -> np.ndarray:
        vp = self._active_vp()
        ucs = getattr(vp, "ucs", None) if vp is not None else None
        cx, cy, cz = center_xyz
        if ucs is None:
            return np.array(
                [
                    cx - size, cy, cz, cx + size, cy, cz,
                    cx, cy - size, cz, cx, cy + size, cz,
                ],
                np.float32,
            )
        c = np.array([cx, cy, cz], dtype=float)
        u_a = c - ucs.u * size
        u_b = c + ucs.u * size
        v_a = c - ucs.v * size
        v_b = c + ucs.v * size
        return np.array([*u_a, *u_b, *v_a, *v_b], np.float32)

    def _upload_draw(self, color_loc, verts, mode, count, color) -> None:
        glBufferData(GL_ARRAY_BUFFER, verts.nbytes, verts, GL_STREAM_DRAW)
        glUniform4f(color_loc, *color)
        glDrawArrays(mode, 0, count)

    def handle_click(self, x, y, button) -> bool:
        if button != 0:
            return False
        return self.on_mouse_click(x, y)

    def handle_release(self, x, y, button) -> bool:
        return False

    def handle_move(self, x, y, dx, dy) -> bool:
        if not self.is_active:
            return False
        eng = self.engine
        if eng.input.state.buttons.get(2):
            return False
        if eng.input.state.buttons.get(0) and eng.input.is_shift():
            return False
        if eng.input.state.buttons.get(1):
            return False
        self.on_mouse_move(x, y)
        return True

    def handle_key(self, key, mods) -> bool:
        return self.on_key_press(key)

    def handle_scroll(self, delta) -> bool:
        return False

    def cleanup(self) -> None:
        if _HAS_GL and self.preview_vbo:
            glDeleteBuffers(1, [int(self.preview_vbo)])
            self.preview_vbo = None
        if _HAS_GL and self.preview_vao:
            glDeleteVertexArrays(1, [int(self.preview_vao)])
            self.preview_vao = None