# core/marquee_selector.py
from __future__ import annotations

import numpy as np
from pyglm import glm

from domain.element import Area, Frame, Link, Node, Point, Line, Polygon, Solid
from logging_config import CadLogger

logger = CadLogger.get(__name__)


class MarqueeSelector:
    DRAG_THRESHOLD = 5.0

    def __init__(self, engine, selection_manager, selection_policy):
        self.engine = engine
        self.sel = selection_manager
        self.policy = selection_policy

        self.is_active = False
        self.start = None
        self.end = None

        self.win_w = 0
        self.win_h = 0
        self._selection_camera = None
        self._selection_size = None
        self.viewport_name = None

    # ------------------------------------------------------------------
    # MARQUEE STATE
    # ------------------------------------------------------------------
    def start_selection(
        self, x, y, camera=None, viewport_size=None, viewport_name=None,
    ):
        self.start = (float(x), float(y))
        self.end = (float(x), float(y))
        self._selection_camera = camera
        self._selection_size = viewport_size
        self.viewport_name = viewport_name
        self.is_active = True

    def update_selection(self, x, y):
        if self.is_active:
            self.end = (float(x), float(y))

    def end_selection(self, camera=None, viewport_size=None, mode=None):
        if not self.is_active or self.start is None or self.end is None:
            self._reset()
            return []

        selected = []

        if self._is_drag_valid():
            selected = self._get_elements(
                camera=camera or self._selection_camera,
                viewport_size=viewport_size or self._selection_size,
            )

            if selected:
                if self.engine and hasattr(self.engine, "input") and self.engine.input.is_ctrl():
                    from core.selection_policy import SelectionMode
                    selection_mode = SelectionMode.ADD
                else:
                    selection_mode = mode or self.policy.get_marquee_mode()

                self.sel.select_multiple(selected, mode=selection_mode)

        self._reset()
        return selected

    def cancel_selection(self):
        self._reset()

    def get_box_coords(self):
        if self.is_active and self.start and self.end:
            return (*self.start, *self.end)
        return None

    def _reset(self):
        self.is_active = False
        self.start = None
        self.end = None
        self._selection_camera = None
        self._selection_size = None
        self.viewport_name = None

    def _is_drag_valid(self):
        if self.start is None or self.end is None:
            return False
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        return (dx * dx + dy * dy) ** 0.5 > self.DRAG_THRESHOLD

    def _get_rect(self, viewport_size=None):
        if self.start is None or self.end is None:
            return None

        size = viewport_size or self._selection_size
        if size is None:
            self.win_w = float(self.engine.w)
            self.win_h = float(self.engine.h)
        else:
            self.win_w, self.win_h = map(float, size)

        x1, y1 = self.start
        x2, y2 = self.end

        return (
            min(x1, x2),
            min(y1, y2),
            max(x1, x2),
            max(y1, y2),
            x2 < x1,  # True -> sağdan sola (crossing), False -> soldan sağa (window)
            self.win_w,
            self.win_h,
        )

    # ------------------------------------------------------------------
    # GPU PICK-ID TABANLI SEÇİM (Ana Yol)
    # ------------------------------------------------------------------
    def _resolve_viewport(self):
        vm = getattr(self.engine, "viewport_manager", None) if self.engine else None
        if vm is None:
            return None
        if self.viewport_name is not None:
            vp = vm.get(self.viewport_name)
            if vp is not None:
                return vp
        return getattr(vm, "active", None)

    def _get_elements_gpu(self, x1: float, y1: float, x2: float, y2: float,
                          cross: bool, win_w: float, win_h: float, cam) -> list | None:
        """
        Viewport FBO'sunun GL_COLOR_ATTACHMENT1 (ID buffer) katmanından
        dikdörtgen alanındaki pikselleri tek glReadPixels ile okur.
        GPU FBO yoksa None döner (CPU yoluna düşülür).
        """
        eng = self.engine
        if eng is None:
            return None
        pick_pass = getattr(eng, "pick_pass", None)
        vp = self._resolve_viewport()
        if pick_pass is None or vp is None or getattr(vp, "fbo", None) is None:
            return None
        if getattr(vp.fbo, "id_tex", None) is None:
            return None

        # Widget/mantıksal koordinatı FBO piksel koordinatına ölçekle (HiDPI uyumlu)
        sx = (vp.width / win_w) if win_w > 0 else 1.0
        sy = (vp.height / win_h) if win_h > 0 else 1.0

        px0 = max(0, min(vp.width - 1, int(round(x1 * sx))))
        py0 = max(0, min(vp.height - 1, int(round(y1 * sy))))
        px1 = max(0, min(vp.width - 1, int(round(x2 * sx))))
        py1 = max(0, min(vp.height - 1, int(round(y2 * sy))))

        if px1 <= px0 or py1 <= py0:
            return []

        raw_ids = vp.pick_rect(pick_pass, px0, py0, px1, py1)
        if not raw_ids:
            return []

        candidates = []
        seen: set[int] = set()
        for item in raw_ids:
            el = pick_pass.get_element(item) if isinstance(item, (int, np.integer)) else item
            if el is None:
                continue
            uid = getattr(el, "unique_id", id(el))
            if uid in seen:
                continue
            seen.add(uid)
            if self._is_element_visible(el):
                candidates.append(el)

        # Crossing (sağdan sola): GPU dikdörtgenine değen her şey doğrudan seçilir
        if cross:
            return candidates

        # Window (soldan sağa): GPU adaylarının tamamının kutu içinde olduğunu doğrula
        mvp = cam.get_projection_matrix() @ cam.get_view_matrix()
        return [
            el for el in candidates
            if self._in_rect(el, (x1, y1), (x2, y2), mvp, win_w, win_h, cross=False)
        ]

    # ------------------------------------------------------------------
    # ELEMENT SELECTION ENTRY
    # ------------------------------------------------------------------
    def _get_elements(self, camera=None, viewport_size=None):
        rect = self._get_rect(viewport_size)
        if rect is None:
            return []
        x1, y1, x2, y2, cross, win_w, win_h = rect
        cam = camera or self.engine.cam

        gpu_result = self._get_elements_gpu(x1, y1, x2, y2, cross, win_w, win_h, cam)
        if gpu_result is not None:
            return gpu_result

        return self._get_elements_cpu(x1, y1, x2, y2, cross, win_w, win_h, cam)

    def _get_elements_cpu(self, x1, y1, x2, y2, cross, win_w, win_h, cam):
        mvp = cam.get_projection_matrix() @ cam.get_view_matrix()

        visible = None
        vp = self._resolve_viewport()
        if vp is not None:
            visible = getattr(vp, "visible_ids", None)

        seen: set[int] = set()
        selected = []

        pools = []
        math_model = getattr(self.engine, "math_model", None)
        if math_model is not None:
            pools.append(getattr(math_model, "all_elements", {}).values())
        scene = getattr(self.engine, "scene", None)
        if scene is not None:
            for attr in ("points", "lines", "polygons", "solids"):
                coll = getattr(scene, attr, None)
                if isinstance(coll, dict):
                    pools.append(coll.values())

        for pool in pools:
            for element in pool:
                uid = getattr(element, "unique_id", id(element))
                if uid in seen:
                    continue
                seen.add(uid)
                if visible is not None and uid not in visible:
                    continue
                if not self._is_element_visible(element):
                    continue
                if self._in_rect(element, (x1, y1), (x2, y2), mvp, win_w, win_h, cross):
                    selected.append(element)
        return selected

    def _is_element_visible(self, element) -> bool:
        math_model = getattr(self.engine, "math_model", None)
        if math_model:
            flt = getattr(math_model, "_render_filter", None)
            if flt is not None and getattr(element, "unique_id", None) not in flt:
                return False

        is_vis = getattr(element, "is_visible", None)
        if is_vis is None:
            is_vis = getattr(element, "visible", True)
        return bool(is_vis)

    # ------------------------------------------------------------------
    # GEOMETRIC WINDOW / FALLBACK TESTS
    # ------------------------------------------------------------------
    def _project_line_in(self, line, x1, y1, x2, y2, mvp, win_w, win_h, cross):
        p1_w = getattr(line, "p1", None) or getattr(line, "v1", None)
        p2_w = getattr(line, "p2", None) or getattr(line, "v2", None)
        if p1_w is None or p2_w is None:
            return False
        p1 = self._project(p1_w.x, p1_w.y, p1_w.z, mvp, win_w, win_h)
        p2 = self._project(p2_w.x, p2_w.y, p2_w.z, mvp, win_w, win_h)
        if p1 is None or p2 is None:
            return False

        in1 = (x1 <= p1[0] <= x2 and y1 <= p1[1] <= y2)
        in2 = (x1 <= p2[0] <= x2 and y1 <= p2[1] <= y2)

        if not cross:
            return in1 and in2

        return in1 or in2 or self._line_rect(p1, p2, x1, y1, x2, y2)

    def _polygon_in(self, poly, x1, y1, x2, y2, mvp, win_w, win_h, cross):
        raw_pts = []
        if hasattr(poly, "nodes") and poly.nodes:
            raw_pts = [(n.x, n.y, n.z) for n in poly.nodes]
        elif hasattr(poly, "vertices") and poly.vertices:
            raw_pts = [(pt.x, pt.y, pt.z) if hasattr(pt, "x") else pt for pt in poly.vertices]
        elif hasattr(poly, "points") and poly.points:
            raw_pts = [(pt.x, pt.y, pt.z) if hasattr(pt, "x") else pt for pt in poly.points]
        elif hasattr(poly, "coords") and poly.coords:
            raw_pts = poly.coords
        elif hasattr(poly, "get_vertices"):
            raw_pts = poly.get_vertices()

        if not raw_pts:
            return False

        points = []
        for pt in raw_pts:
            if pt is not None and len(pt) >= 3:
                p = self._project(pt[0], pt[1], pt[2], mvp, win_w, win_h)
                if p is not None:
                    points.append(p)

        if not points:
            return False

        if not cross:
            return all(x1 <= p[0] <= x2 and y1 <= p[1] <= y2 for p in points)

        if any(x1 <= p[0] <= x2 and y1 <= p[1] <= y2 for p in points):
            return True

        n = len(points)
        return any(
            self._line_rect(points[i], points[(i + 1) % n], x1, y1, x2, y2)
            for i in range(n)
        )

    def _in_rect(self, element, minp, maxp, mvp, win_w, win_h, cross):
        if isinstance(element, (Node, Point)):
            return self._node_in(element, *minp, *maxp, mvp, win_w, win_h)
        if isinstance(element, (Frame, Link)):
            return self._line_in(element.node_i, element.node_j, *minp, *maxp, mvp, win_w, win_h, cross)
        if isinstance(element, Area):
            return self._area_in(element, *minp, *maxp, mvp, win_w, win_h, cross)
        if isinstance(element, Line):
            return self._project_line_in(element, *minp, *maxp, mvp, win_w, win_h, cross)
        if isinstance(element, (Polygon, Solid)):
            return self._polygon_in(element, *minp, *maxp, mvp, win_w, win_h, cross)
        return False

    def _node_in(self, node, x1, y1, x2, y2, mvp, win_w, win_h):
        p = self._project(node.x, node.y, node.z, mvp, win_w, win_h)
        if p is None:
            return False
        tol = 4.0
        return (x1 - tol <= p[0] <= x2 + tol and y1 - tol <= p[1] <= y2 + tol)

    def _line_in(self, ni, nj, x1, y1, x2, y2, mvp, win_w, win_h, cross):
        p1 = self._project(ni.x, ni.y, ni.z, mvp, win_w, win_h)
        p2 = self._project(nj.x, nj.y, nj.z, mvp, win_w, win_h)
        if p1 is None or p2 is None:
            return False

        in1 = (x1 <= p1[0] <= x2 and y1 <= p1[1] <= y2)
        in2 = (x1 <= p2[0] <= x2 and y1 <= p2[1] <= y2)

        if not cross:
            return in1 and in2
        return in1 or in2 or self._line_rect(p1, p2, x1, y1, x2, y2)

    def _area_in(self, area, x1, y1, x2, y2, mvp, win_w, win_h, cross):
        points = [self._project(node.x, node.y, node.z, mvp, win_w, win_h) for node in area.nodes]
        points = [p for p in points if p is not None]
        if not points:
            return False

        if not cross:
            return all(x1 <= p[0] <= x2 and y1 <= p[1] <= y2 for p in points)

        if any(x1 <= p[0] <= x2 and y1 <= p[1] <= y2 for p in points):
            return True

        n = len(points)
        return any(
            self._line_rect(points[i], points[(i + 1) % n], x1, y1, x2, y2)
            for i in range(n)
        )

    def _project(self, x, y, z, mvp, win_w, win_h):
        try:
            clip = mvp * glm.vec4(x, y, z, 1.0)
            if clip.w <= 0:
                return None
            ndc = glm.vec3(clip) / clip.w
            px = (ndc.x + 1.0) * win_w / 2.0
            py = (1.0 - ndc.y) * win_h / 2.0
            return px, py
        except Exception:
            return None

    def _line_rect(self, p1, p2, x1, y1, x2, y2):
        xa, ya = p1
        xb, yb = p2
        dx = xb - xa
        dy = yb - ya
        p = [-dx, dx, -dy, dy]
        q = [xa - x1, x2 - xa, ya - y1, y2 - ya]
        u1, u2 = 0.0, 1.0
        for i in range(4):
            if p[i] == 0:
                if q[i] < 0:
                    return False
            else:
                t = q[i] / p[i]
                if p[i] < 0:
                    if t > u2:
                        return False
                    u1 = max(u1, t)
                else:
                    if t < u1:
                        return False
                    u2 = min(u2, t)
        return True

    def handle_click(self, x, y, button) -> bool:
        return False

    def handle_release(self, x, y, button) -> bool:
        return False

    def handle_move(self, x, y, dx, dy) -> bool:
        return False

    def handle_key(self, key, mods) -> bool:
        return False

    def handle_scroll(self, delta) -> bool:
        return False