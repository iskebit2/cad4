# render/interactionrenderer.py
from __future__ import annotations

import numpy as np
from OpenGL.GL import *
from pyglm import glm

from domain.element import Area, Frame, Node
from domain.element import Point, Line, Polygon
from render.snapsquare import SnapSquareRenderer


class InteractionRenderer:

    _SNAP_STYLES = {
        "default":  {"color": (0.75, 0.92, 0.35, 0.95), "scale": 0.80, "shape": "square"},
        "grid":     {"color": (1.00, 0.86, 0.15, 1.00), "scale": 1.00, "shape": "cross"},
        "node":     {"color": (0.20, 0.72, 1.00, 1.00), "scale": 1.00, "shape": "square_dot"},
        "vertex":   {"color": (0.20, 0.72, 1.00, 1.00), "scale": 1.00, "shape": "square_dot"},
        "frame":    {"color": (0.22, 0.92, 0.48, 1.00), "scale": 1.15, "shape": "triangle"},
        "link":     {"color": (0.45, 0.95, 0.55, 1.00), "scale": 1.15, "shape": "triangle"},
        "midpoint": {"color": (0.22, 0.92, 0.48, 1.00), "scale": 1.15, "shape": "triangle"},
        "area":     {"color": (1.00, 0.55, 0.12, 1.00), "scale": 1.10, "shape": "diamond"},
        "polygon":  {"color": (0.95, 0.35, 0.90, 1.00), "scale": 1.10, "shape": "diamond"},
        "line":     {"color": (0.95, 0.95, 0.95, 1.00), "scale": 1.00, "shape": "square"},
        "point": {"color": (0.20, 0.72, 1.00, 1.00), "scale": 1.00, "shape": "square_dot"},
        "solid": {"color": (1.00, 0.65, 0.20, 1.00), "scale": 1.10, "shape": "diamond"}
    }

    def __init__(self, overlay_shader):
        self.overlay_shader = overlay_shader
        self._overlay_mvp_loc = overlay_shader.get_loc("mvp") if overlay_shader else -1
        self._overlay_color_loc = overlay_shader.get_loc("color") if overlay_shader else -1

        self._dyn_vao = None
        self._dyn_vbo = None

    @staticmethod
    def _get_draw_service(engine):
        app = getattr(engine, "app", None)
        svc = getattr(app, "draw_service", None) if app is not None else None
        if svc is not None:
            return svc
        return getattr(engine, "draw_mgr", None)

    def render(self, engine, w, h, camera=None, viewport_name=None,
               mouse_pos=None, ucs=None, visible_ids=None):
        if not engine:
            return
        show = getattr(engine, "show", None) or {}
        if not show.get("interaction", False):
            return

        camera = camera or engine.cam
        if mouse_pos is None and viewport_name is None and engine.input:
            mouse_pos = (
                engine.input.state.mouse_pos.x,
                engine.input.state.mouse_pos.y,
            )

        draw_svc = self._get_draw_service(engine)

        if show.get("snap", False) and engine.snap and getattr(engine, "hover_visual_enabled", True):
            self._draw_snap(engine, draw_svc, w, h, camera, mouse_pos, visible_ids=visible_ids)

        if show.get("tool_preview", False):
            mvp = camera.get_projection_matrix() @ camera.get_view_matrix()
            if draw_svc is not None and draw_svc.is_active:
                self._draw_draw_service_preview(draw_svc, mvp, engine.preview_s)
            vp_tool = getattr(engine, "viewport_create_tool", None)
            if vp_tool is not None and vp_tool.is_active:
                vp_tool.render_preview(mvp, engine.preview_s)

    def _draw_draw_service_preview(self, draw_svc, mvp, shader) -> None:
        if shader is None or not draw_svc.points:
            return
        self._ensure_dynamic_buffers()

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

        marker_sz = draw_svc.marker_world_size()
        endpoint = draw_svc.preview_endpoint()

        if draw_svc.mode == "line":
            last = draw_svc.points[-1]
            if endpoint is not None:
                verts = np.array(
                    [last.x, last.y, last.z, endpoint.x, endpoint.y, endpoint.z],
                    np.float32,
                )
                self._upload_and_draw(
                    self._dyn_vao, self._dyn_vbo, verts, GL_LINES, 2, (1.0, 1.0, 0.0, 0.9), color_loc
                )
            p0 = draw_svc.points[0]
            ch = np.array(draw_svc.crosshair_verts((p0.x, p0.y, p0.z), marker_sz), np.float32)
            self._upload_and_draw(
                self._dyn_vao, self._dyn_vbo, ch, GL_LINES, 4, (0.5, 1.0, 0.5, 1.0), color_loc
            )
        else:
            n = len(draw_svc.points)
            if n >= 3:
                pts_v = np.array([(p.x, p.y, p.z) for p in draw_svc.points], np.float32).reshape(-1)
                self._upload_and_draw(
                    self._dyn_vao, self._dyn_vbo, pts_v, GL_TRIANGLE_FAN, n, (0.8, 0.3, 0.8, 0.35), color_loc
                )
            if n >= 2:
                pts_v = np.array([(p.x, p.y, p.z) for p in draw_svc.points], np.float32).reshape(-1)
                self._upload_and_draw(
                    self._dyn_vao, self._dyn_vbo, pts_v, GL_LINE_STRIP, n, (1.0, 1.0, 0.0, 1.0), color_loc
                )
            if endpoint is not None and n >= 1:
                last = draw_svc.points[-1]
                verts = np.array(
                    [last.x, last.y, last.z, endpoint.x, endpoint.y, endpoint.z],
                    np.float32,
                )
                self._upload_and_draw(
                    self._dyn_vao, self._dyn_vbo, verts, GL_LINES, 2, (1.0, 1.0, 1.0, 0.85), color_loc
                )
            if n >= 3:
                first = draw_svc.points[0]
                last = draw_svc.points[-1]
                verts = np.array(
                    [last.x, last.y, last.z, first.x, first.y, first.z],
                    np.float32,
                )
                self._upload_and_draw(
                    self._dyn_vao, self._dyn_vbo, verts, GL_LINES, 2, (0.5, 1.0, 0.5, 0.7), color_loc
                )
            if draw_svc.mode == "rectangle" and n == 1 and endpoint is not None:
                c0, c1, c2, c3 = draw_svc.ucs_rectangle_corners(draw_svc.points[0], endpoint)
                fill = np.array([*c0, *c1, *c2, *c0, *c2, *c3], np.float32)
                self._upload_and_draw(
                    self._dyn_vao, self._dyn_vbo, fill, GL_TRIANGLES, 6, (0.8, 0.5, 0.9, 0.25), color_loc
                )
                edges = np.array([*c0, *c1, *c1, *c2, *c2, *c3, *c3, *c0], np.float32)
                self._upload_and_draw(
                    self._dyn_vao, self._dyn_vbo, edges, GL_LINES, 8, (1.0, 0.9, 0.4, 0.9), color_loc
                )

        if draw_svc.hover_is_snap and draw_svc.hover_node is not None:
            hn = draw_svc.hover_node
            ch_snap = np.array(
                draw_svc.crosshair_verts((hn.x, hn.y, hn.z), marker_sz * 1.4),
                np.float32,
            )
            self._upload_and_draw(
                self._dyn_vao, self._dyn_vbo, ch_snap, GL_LINES, 4, (0.2, 1.0, 0.2, 1.0), color_loc
            )

        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        glEnable(GL_DEPTH_TEST)

    def _draw_snap(self, engine, draw_svc, w, h, camera, mouse_pos, visible_ids=None):
        if not getattr(engine, "hover_visual_enabled", True):
            return
        if self._draw_tool_snap(engine, draw_svc, w, h, camera):
            return
        self._draw_hover_snap(engine, w, h, camera, mouse_pos, visible_ids=visible_ids)

    def _draw_tool_snap(self, engine, draw_svc, w, h, camera) -> bool:
        for tool in (getattr(engine, "viewport_create_tool", None), draw_svc):
            if tool is None or not tool.is_active or tool.hover_node is None:
                continue
            node = tool.hover_node
            screen = self._project(camera, node.x, node.y, node.z, w, h)
            if screen is None:
                continue
            snap_type = getattr(tool, "hover_snap_type", None) or getattr(tool, "hover_type", "node")
            self._draw_snap_marker(screen[0], screen[1], w, h, snap_type)
            return True
        return False

    def _draw_hover_snap(self, engine, w, h, camera, mouse_pos, visible_ids=None) -> bool:
        if engine.hover_id <= 0 or mouse_pos is None:
            return False

        element = engine._find_element(engine.hover_id)
        if element is None:
            return False

        if visible_ids is not None and getattr(element, "unique_id", None) not in visible_ids:
            return False

        mx, my = mouse_pos
        if isinstance(element, (Node, Point)):
            screen = self._project(camera, element.x, element.y, element.z, w, h)
            if screen is not None:
                self._draw_snap_marker(screen[0], screen[1], w, h, "node")
                return True

        kind = type(element).__name__.lower()
        self._draw_snap_marker(mx, my, w, h, kind)
        return True

    def _draw_snap_marker(self, px: float, py: float, w: int, h: int, snap_type: str) -> None:
        if self.overlay_shader is None or w <= 0 or h <= 0:
            return
        self._ensure_dynamic_buffers()

        style = self._SNAP_STYLES.get(snap_type, self._SNAP_STYLES["default"])
        r = SnapSquareRenderer.SNAP_RADIUS_PX * style["scale"]
        shape = style["shape"]

        if shape == "triangle":
            pts = [
                px, py - r * 1.15, px - r, py + r * 0.85,
                px - r, py + r * 0.85, px + r, py + r * 0.85,
                px + r, py + r * 0.85, px, py - r * 1.15,
            ]
        elif shape == "diamond":
            pts = [
                px, py - r * 1.15, px + r * 1.15, py,
                px + r * 1.15, py, px, py + r * 1.15,
                px, py + r * 1.15, px - r * 1.15, py,
                px - r * 1.15, py, px, py - r * 1.15,
            ]
        elif shape == "cross":
            c = r * 0.85
            pts = [
                px - c, py - c, px + c, py + c,
                px - c, py + c, px + c, py - c,
            ]
        else:
            pts = [
                px - r, py - r, px + r, py - r,
                px + r, py - r, px + r, py + r,
                px + r, py + r, px - r, py + r,
                px - r, py + r, px - r, py - r,
            ]
            if shape == "square_dot":
                d = r * 0.25
                pts.extend([px - d, py, px + d, py, px, py - d, px, py + d])

        verts = np.zeros((len(pts) // 2, 3), dtype=np.float32)
        verts[:, 0] = pts[0::2]
        verts[:, 1] = pts[1::2]

        self.overlay_shader.use()
        proj = glm.ortho(0.0, float(w), float(h), 0.0, -1.0, 1.0)
        if self._overlay_mvp_loc != -1:
            glUniformMatrix4fv(self._overlay_mvp_loc, 1, GL_FALSE, glm.value_ptr(proj))
        if self._overlay_color_loc == -1:
            return

        glDisable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        glLineWidth(3.5)
        self._upload_and_draw(
            self._dyn_vao, self._dyn_vbo, verts.reshape(-1),
            GL_LINES, len(verts), (0.04, 0.05, 0.08, 0.85), self._overlay_color_loc,
        )
        glLineWidth(1.8)
        self._upload_and_draw(
            self._dyn_vao, self._dyn_vbo, verts.reshape(-1),
            GL_LINES, len(verts), style["color"], self._overlay_color_loc,
        )

        glLineWidth(1.0)
        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        glEnable(GL_DEPTH_TEST)

    def _draw_element_outline(self, element, camera, color=(1, 1, 0, 1)):
        if self.overlay_shader is None or element is None:
            return
        self._ensure_dynamic_buffers()

        from domain.element import Area, Frame, Link
        from domain.element import Line, Polygon, Solid

        verts: list[float] = []

        if isinstance(element, (Frame, Link)):
            ni = getattr(element, "node_i", None)
            nj = getattr(element, "node_j", None)
            if ni is not None and nj is not None:
                verts.extend([ni.x, ni.y, ni.z, nj.x, nj.y, nj.z])

        elif isinstance(element, Line):
            p1 = getattr(element, "p1", None) or getattr(element, "v1", None)
            p2 = getattr(element, "p2", None) or getattr(element, "v2", None)
            if p1 is not None and p2 is not None:
                verts.extend([p1.x, p1.y, p1.z, p2.x, p2.y, p2.z])

        elif isinstance(element, (Area, Polygon)):
            pts = getattr(element, "points", None) or getattr(element, "nodes", None) or ()
            n = len(pts)
            if n >= 2:
                for i in range(n):
                    a = pts[i]
                    b = pts[(i + 1) % n]
                    verts.extend([a.x, a.y, a.z, b.x, b.y, b.z])

        elif isinstance(element, Solid):
            pts = getattr(element, "points", None) or ()
            faces = getattr(element, "faces", None) or ()
            seen_edges: set[tuple[int, int]] = set()
            for face in faces:
                m = len(face)
                for i in range(m):
                    ia, ib = face[i], face[(i + 1) % m]
                    key = (min(ia, ib), max(ia, ib))
                    if key in seen_edges:
                        continue
                    seen_edges.add(key)
                    if 0 <= ia < len(pts) and 0 <= ib < len(pts):
                        pa, pb = pts[ia], pts[ib]
                        verts.extend([pa.x, pa.y, pa.z, pb.x, pb.y, pb.z])

        if not verts:
            return

        self.overlay_shader.use()
        mvp = camera.get_projection_matrix() @ camera.get_view_matrix()
        if self._overlay_mvp_loc != -1:
            glUniformMatrix4fv(self._overlay_mvp_loc, 1, GL_FALSE, glm.value_ptr(mvp))
        if self._overlay_color_loc == -1:
            return

        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glDisable(GL_DEPTH_TEST)
        glLineWidth(3.0)
        self._upload_and_draw(
            self._dyn_vao,
            self._dyn_vbo,
            np.array(verts, dtype=np.float32),
            GL_LINES,
            len(verts) // 3,
            color,
            self._overlay_color_loc,
        )
        glLineWidth(1.0)
        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        glEnable(GL_DEPTH_TEST)

    @staticmethod
    def _project(camera, x, y, z, w, h):
        mvp = camera.get_projection_matrix() @ camera.get_view_matrix()
        clip = mvp * glm.vec4(x, y, z, 1.0)
        if clip.w <= 0:
            return None
        ndc = glm.vec3(clip) / clip.w
        return (ndc.x + 1.0) * w / 2.0, (1.0 - ndc.y) * h / 2.0

    def _ensure_dynamic_buffers(self):
        if self._dyn_vao is None:
            self._dyn_vao = glGenVertexArrays(1)
            self._dyn_vbo = glGenBuffers(1)

    def _upload_and_draw(self, vao, vbo, verts, mode, count, color, loc_color):
        glBindVertexArray(vao)
        glBindBuffer(GL_ARRAY_BUFFER, vbo)
        glBufferData(GL_ARRAY_BUFFER, verts.nbytes, verts, GL_STREAM_DRAW)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 12, None)
        glUniform4f(loc_color, *color)
        glDrawArrays(mode, 0, count)

    def cleanup(self):
        if self._dyn_vao:
            glDeleteVertexArrays(1, [self._dyn_vao])
            self._dyn_vao = None
        if self._dyn_vbo:
            glDeleteBuffers(1, [self._dyn_vbo])
            self._dyn_vbo = None