# render/snapsquare.py
from __future__ import annotations

import numpy as np
from pyglm import glm

from domain.element import Point


class SnapSquareRenderer:

    SNAP_RADIUS_PX = 6.5

    def find_snap(
        self,
        engine,
        x,
        y,
        magnetic=False,
        cam=None,
        viewport_size=None,
        ucs=None,
        volume=None,
        visible_ids=None,
    ):
        if magnetic:
            finders = (
                (self._find_point, "point"),
                (self._find_grid_snap, "grid"),
            )
        else:
            finders = (
                (self._find_point, "point"),
                (self._find_grid_snap, "grid"),
                (self._find_frame, "frame"),
                (self._find_link, "link"),
                (self._find_line, "line"),
                (self._find_area, "area"),
                (self._find_polygon, "polygon"),
            )

        for finder, kind in finders:
            result, resolved_kind = finder(
                engine,
                x,
                y,
                cam=cam,
                viewport_size=viewport_size,
                ucs=ucs,
                volume=volume,
                visible_ids=visible_ids,
                default_kind=kind,
            )
            if result is not None:
                is_snap = resolved_kind in ("point", "node", "grid", "midpoint")
                return result, is_snap, resolved_kind
        return None, False, "default"

    def _find_point(
        self,
        engine,
        x,
        y,
        cam=None,
        viewport_size=None,
        ucs=None,
        volume=None,
        visible_ids=None,
        default_kind="point",
    ):
        math_model = getattr(engine, "math_model", None)
        target_cam = cam if cam is not None else getattr(engine, "cam", None)
        if not math_model or not target_cam:
            return None, default_kind

        w = viewport_size[0] if viewport_size else engine.w
        h = viewport_size[1] if viewport_size else engine.h
        mvp = target_cam.get_projection_matrix() @ target_cam.get_view_matrix()

        best_target = None
        best_kind = default_kind
        best_d2 = self.SNAP_RADIUS_PX ** 2
        checked_point_ids: set[int] = set()

        # 1) Saf Point nesneleri (varsa bağlı structural_node öncelikli)
        for pt in getattr(math_model, "points", {}).values():
            uid = getattr(pt, "unique_id", None)
            if uid is not None:
                checked_point_ids.add(uid)
            st_node = getattr(pt, "structural_node", None)
            vis_obj = st_node if st_node is not None else pt
            if not self._is_visible_in_viewport(vis_obj, visible_ids):
                continue
            p = self._project_pt_with_size(mvp, pt.x, pt.y, pt.z, w, h)
            if p is None:
                continue
            d2 = (p[0] - x) ** 2 + (p[1] - y) ** 2
            if d2 < best_d2:
                best_d2 = d2
                if st_node is not None:
                    best_target = self._vertex_from_node(st_node)
                    best_kind = "node"
                else:
                    best_target = pt
                    best_kind = "point"

        # 2) Henüz taranmamış Point'e sahip Node nesneleri
        for node in getattr(math_model, "nodes", {}).values():
            pt = getattr(node, "point", None)
            pt_uid = getattr(pt, "unique_id", None)
            if pt_uid is not None and pt_uid in checked_point_ids:
                continue
            if not self._is_visible_in_viewport(node, visible_ids):
                continue
            p = self._project_pt_with_size(mvp, node.x, node.y, node.z, w, h)
            if p is None:
                continue
            d2 = (p[0] - x) ** 2 + (p[1] - y) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_target = self._vertex_from_node(node)
                best_kind = "node"

        if best_target is None:
            return None, default_kind
        return best_target, best_kind

    @staticmethod
    def _is_visible_in_viewport(el, visible_ids) -> bool:
        if el is None or not getattr(el, "is_visible", True):
            return False
        if visible_ids is not None and getattr(el, "unique_id", None) not in visible_ids:
            return False
        return True

    @staticmethod
    def _resolve_grid(engine):
        project = getattr(engine, "project", None)
        if project is not None:
            scn = getattr(project, "scene", None)
            if scn is not None and getattr(scn, "grid", None) is not None:
                return scn.grid
            if getattr(project, "grid", None) is not None:
                return project.grid

        grid_r = getattr(engine, "grid", None)
        if grid_r is not None:
            return getattr(grid_r, "grid", grid_r)
        return None

    @staticmethod
    def _project_pt_with_size(mvp, x, y, z, w, h):
        v4 = mvp * glm.vec4(x, y, z, 1.0)
        if abs(v4.w) < 1e-12:
            return None
        ndc_x = v4.x / v4.w
        ndc_y = v4.y / v4.w
        ndc_z = v4.z / v4.w
        if ndc_z < -1.0 or ndc_z > 1.0:
            return None
        return (ndc_x + 1.0) * 0.5 * w, (1.0 - ndc_y) * 0.5 * h

    @staticmethod
    def _dist_to_segment(p, a, b):
        px, py = p
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        denom = dx * dx + dy * dy
        if denom < 1e-12:
            return (px - ax) ** 2 + (py - ay) ** 2, 0.0
        t = ((px - ax) * dx + (py - ay) * dy) / denom
        t = max(0.0, min(1.0, t))
        cx, cy = ax + t * dx, ay + t * dy
        return (px - cx) ** 2 + (py - cy) ** 2, t

    def _find_grid_snap(
        self,
        engine,
        x,
        y,
        cam=None,
        viewport_size=None,
        ucs=None,
        volume=None,
        visible_ids=None,
        default_kind="grid",
        is_2d: bool | None = None,
    ):
        target_cam = cam if cam is not None else getattr(engine, "cam", None)
        if target_cam is None:
            return None, default_kind

        grid = self._resolve_grid(engine)
        if grid is None:
            return None, default_kind

        use_2d = (ucs is not None) if is_2d is None else bool(is_2d)
        candidates = self._grid_candidates_for_ucs(grid, ucs, volume, is_2d=use_2d)
        if not candidates:
            return None, default_kind

        w = viewport_size[0] if viewport_size else engine.w
        h = viewport_size[1] if viewport_size else engine.h
        mvp = target_cam.get_projection_matrix() @ target_cam.get_view_matrix()
        best, best_d2 = None, self.SNAP_RADIUS_PX ** 2
        for c in candidates:
            cx, cy, cz = (
                (c.x, c.y, c.z)
                if hasattr(c, "x")
                else (float(c[0]), float(c[1]), float(c[2]))
            )
            p = self._project_pt_with_size(mvp, cx, cy, cz, w, h)
            if p is None:
                continue
            d2 = (p[0] - x) ** 2 + (p[1] - y) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best = (cx, cy, cz)
        if best is None:
            return None, default_kind
        return Point(best[0], best[1], best[2]), default_kind

    @staticmethod
    def _grid_candidates_for_ucs(grid, ucs, volume, is_2d: bool = False) -> list:
        if not hasattr(grid, "snap_points"):
            return []
        if not is_2d or ucs is None:
            return grid.snap_points() or []

        on_plane = grid.snap_points_on_ucs(ucs) if hasattr(grid, "snap_points_on_ucs") else []
        if on_plane:
            if volume is None or getattr(volume, "is_unbounded", True):
                return on_plane
            return [p for p in on_plane if volume.contains_local_point(ucs.world_to_local(p))]

        if volume is None or getattr(volume, "is_unbounded", True):
            return grid.snap_points() or []

        xs = sorted(set(getattr(grid, "x_coords", []) or []))
        ys = sorted(set(getattr(grid, "y_coords", []) or []))
        zs = sorted(set(getattr(grid, "z_coords", []) or [0.0]))
        if not xs or not ys:
            return []

        d_minus = volume.depth_minus if volume.depth_minus is not None else 1e-3
        d_plus = volume.depth_plus if volume.depth_plus is not None else 1e-3
        projected = []
        seen = set()
        for gx in xs:
            for gy in ys:
                for gz in zs:
                    pt = (gx, gy, gz)
                    loc = ucs.world_to_local(pt)
                    w_val = float(loc[2])
                    if w_val < -d_minus - 1e-6 or w_val > d_plus + 1e-6:
                        continue
                    on_loc = np.array([float(loc[0]), float(loc[1]), 0.0], dtype=float)
                    if not volume.contains_local_point(on_loc):
                        continue
                    p_on = ucs.local_to_world(on_loc)
                    key = (
                        round(float(p_on[0]), 4),
                        round(float(p_on[1]), 4),
                        round(float(p_on[2]), 4),
                    )
                    if key not in seen:
                        seen.add(key)
                        projected.append((float(p_on[0]), float(p_on[1]), float(p_on[2])))
        return projected

    def _find_segment_collection(
        self,
        items,
        get_endpoints,
        x,
        y,
        target_cam,
        w,
        h,
        visible_ids,
        default_kind,
    ):
        mvp = target_cam.get_projection_matrix() @ target_cam.get_view_matrix()
        best, best_d2, best_kind = None, self.SNAP_RADIUS_PX ** 2, default_kind
        for item in items:
            if not self._is_visible_in_viewport(item, visible_ids):
                continue
            a, b = get_endpoints(item)
            if a is None or b is None:
                continue
            p0 = self._project_pt_with_size(mvp, a.x, a.y, a.z, w, h)
            p1 = self._project_pt_with_size(mvp, b.x, b.y, b.z, w, h)
            if p0 is None or p1 is None:
                continue
            d2, t = self._dist_to_segment((x, y), p0, p1)
            if d2 < best_d2:
                best_d2 = d2
                if abs(t - 0.5) < 0.08:
                    t = 0.5
                    best_kind = "midpoint"
                else:
                    best_kind = default_kind
                wx = a.x + t * (b.x - a.x)
                wy = a.y + t * (b.y - a.y)
                wz = a.z + t * (b.z - a.z)
                best = Point(wx, wy, wz, label=getattr(item, "label", ""))
        return best, best_kind

    def _find_frame(
        self,
        engine,
        x,
        y,
        cam=None,
        viewport_size=None,
        ucs=None,
        volume=None,
        visible_ids=None,
        default_kind="frame",
    ):
        math_model = getattr(engine, "math_model", None)
        target_cam = cam if cam is not None else getattr(engine, "cam", None)
        if not math_model or not target_cam:
            return None, default_kind
        w = viewport_size[0] if viewport_size else engine.w
        h = viewport_size[1] if viewport_size else engine.h
        return self._find_segment_collection(
            math_model.frames.values(),
            lambda f: (getattr(f, "node_i", None), getattr(f, "node_j", None)),
            x,
            y,
            target_cam,
            w,
            h,
            visible_ids,
            default_kind,
        )

    def _find_link(
        self,
        engine,
        x,
        y,
        cam=None,
        viewport_size=None,
        ucs=None,
        volume=None,
        visible_ids=None,
        default_kind="link",
    ):
        math_model = getattr(engine, "math_model", None)
        target_cam = cam if cam is not None else getattr(engine, "cam", None)
        if not math_model or not target_cam:
            return None, default_kind
        w = viewport_size[0] if viewport_size else engine.w
        h = viewport_size[1] if viewport_size else engine.h
        return self._find_segment_collection(
            getattr(math_model, "links", {}).values(),
            lambda lk: (getattr(lk, "node_i", None), getattr(lk, "node_j", None)),
            x,
            y,
            target_cam,
            w,
            h,
            visible_ids,
            default_kind,
        )

    def _find_line(
        self,
        engine,
        x,
        y,
        cam=None,
        viewport_size=None,
        ucs=None,
        volume=None,
        visible_ids=None,
        default_kind="line",
    ):
        math_model = getattr(engine, "math_model", None)
        target_cam = cam if cam is not None else getattr(engine, "cam", None)
        if not math_model or not target_cam:
            return None, default_kind
        w = viewport_size[0] if viewport_size else engine.w
        h = viewport_size[1] if viewport_size else engine.h
        return self._find_segment_collection(
            getattr(math_model, "lines", {}).values(),
            lambda ln: (getattr(ln, "p1", None), getattr(ln, "p2", None)),
            x,
            y,
            target_cam,
            w,
            h,
            visible_ids,
            default_kind,
        )

    def _find_area(
        self,
        engine,
        x,
        y,
        cam=None,
        viewport_size=None,
        ucs=None,
        volume=None,
        visible_ids=None,
        default_kind="area",
    ):
        math_model = getattr(engine, "math_model", None)
        target_cam = cam if cam is not None else getattr(engine, "cam", None)
        if not math_model or not target_cam:
            return None, default_kind
        w = viewport_size[0] if viewport_size else engine.w
        h = viewport_size[1] if viewport_size else engine.h
        mvp = target_cam.get_projection_matrix() @ target_cam.get_view_matrix()
        best, best_d2 = None, self.SNAP_RADIUS_PX ** 2
        for area in getattr(math_model, "areas", {}).values():
            if not self._is_visible_in_viewport(area, visible_ids):
                continue
            nodes = [n for n in (getattr(area, "nodes", None) or []) if n is not None]
            if len(nodes) < 3:
                continue
            cx = sum(n.x for n in nodes) / len(nodes)
            cy = sum(n.y for n in nodes) / len(nodes)
            cz = sum(n.z for n in nodes) / len(nodes)
            p = self._project_pt_with_size(mvp, cx, cy, cz, w, h)
            if p is None:
                continue
            d2 = (p[0] - x) ** 2 + (p[1] - y) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best = Point(cx, cy, cz)
        return best, default_kind

    def _find_polygon(
        self,
        engine,
        x,
        y,
        cam=None,
        viewport_size=None,
        ucs=None,
        volume=None,
        visible_ids=None,
        default_kind="polygon",
    ):
        math_model = getattr(engine, "math_model", None)
        target_cam = cam if cam is not None else getattr(engine, "cam", None)
        if not math_model or not target_cam:
            return None, default_kind
        w = viewport_size[0] if viewport_size else engine.w
        h = viewport_size[1] if viewport_size else engine.h
        mvp = target_cam.get_projection_matrix() @ target_cam.get_view_matrix()
        best, best_d2 = None, self.SNAP_RADIUS_PX ** 2
        for poly in getattr(math_model, "polygons", {}).values():
            if not self._is_visible_in_viewport(poly, visible_ids):
                continue
            if hasattr(poly, "is_valid") and not poly.is_valid():
                continue
            cx, cy, cz = poly.centroid()
            p = self._project_pt_with_size(mvp, cx, cy, cz, w, h)
            if p is None:
                continue
            d2 = (p[0] - x) ** 2 + (p[1] - y) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best = Point(cx, cy, cz)
        return best, default_kind

    @staticmethod
    def _vertex_from_node(node) -> Point:
        pt = Point(
            node.x,
            node.y,
            node.z,
            label=getattr(node, "label", ""),
        )
        pt.structural_node = node
        return pt

    def cleanup(self):
        pass