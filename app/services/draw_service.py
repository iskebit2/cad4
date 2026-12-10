# app/services/draw_service.py
from __future__ import annotations

import time
from typing import TYPE_CHECKING

import glfw

import app.commands as PC
from domain.element import Area, Frame, Line, Link, Node, Point, Polygon

if TYPE_CHECKING:
    from app.cad_app import CadApp


from app.services.snap_query import SnapQueryMixin


class DrawService(SnapQueryMixin):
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
        self._consumed: set[int] = set()
        # aktif çizim parametreleri:
        self.frame_section_name: str | None = None
        self.frame_rotation_deg: float = 0.0
        self.area_section_name: str | None = None
        self.area_thickness: float = 200.0
        self.link_prop_name: str = "LINK1"

    @property
    def app(self) -> "CadApp | None":
        return self._app

    def _emit_cmd(self, command) -> None:
        app = self.app
        if app is not None:
            app.put_command(command)

    def start(self, mode: str = "sequential") -> None:
        pick = getattr(self.app, "pick_service", None)
        if pick is not None and pick.is_active:
            pick.cancel(silent=True)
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

    def reset(self) -> None:
        self.cancel()

    def close(self) -> None:
        if self.mode in ("line", "frame", "link"):
            self._close_segment_element()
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
        self._finalize_polygon_or_area(list(self.points))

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
        self.mouse_world_pos = self._screen_to_plane_point(x, y, active_vp)

        app = self.app
        eng = getattr(app, "engine", None) if app is not None else None
        if eng is not None and hasattr(eng, "update_world_pos"):
            eng.update_world_pos(x, y, vp=active_vp)

    def on_mouse_click(self, x: float, y: float) -> bool:
        if not self.is_active:
            return False

        active_vp = self._active_vp()
        target, is_snap, _ = self._query_snap(x, y, active_vp)

        # Snap doğrudan Node veya Point döndürdüyse altındaki tekil Point referansını al
        if isinstance(target, Node):
            target = target.point
        elif target is None:
            target = self._screen_to_plane_point(x, y, active_vp)

        if target is None:
            return True

        target = self._resolve_existing_point(target)

        if self.mode == "point":
            self._emit_drawn(target)
            self.cancel()
            return True
        if self.mode in ("line", "frame", "link"):
            return self._click_segment_element(target)
        if self.mode == "rectangle":
            self.points.append(target)
            if len(self.points) == 2:
                self._close_rectangle()
            return True
        if self.mode == "single_point":
            self._polygon_from_inside(target)
            return True

        # sequential (polygon) ve area modları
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

    def _resolve_frame_section(self):
        app = self.app
        project = getattr(app, "current_project", None) if app is not None else None
        sections = getattr(project, "sections", None) if project is not None else None
        catalog = getattr(app, "section_catalog", None) if app is not None else None

        # 1. Kullanıcının seçtiği aktif kesit adı varsa
        if self.frame_section_name:
            if isinstance(sections, dict) and self.frame_section_name in sections:
                return sections[self.frame_section_name]
            if catalog is not None and hasattr(catalog, "get_section"):
                sec = catalog.get_section(self.frame_section_name)
                if sec is not None:
                    # Projeye de kopyala/ekle ki analizde bulunsun
                    if isinstance(sections, dict):
                        sections[sec.name] = sec
                    return sec

        # 2. Projede tanımlı ilk kesit
        if isinstance(sections, dict) and sections:
            return next(iter(sections.values()))

        # 3. Kesit kataloğundaki (406 kesit) ilk uygun kesit
        if catalog is not None:
            all_secs = getattr(catalog, "sections", None)
            if isinstance(all_secs, dict) and all_secs:
                sec = next(iter(all_secs.values()))
                if isinstance(sections, dict):
                    sections[sec.name] = sec
                return sec
        return None

    def _resolve_area_props(self):
        app = self.app
        project = getattr(app, "current_project", None) if app is not None else None
        area_sections = getattr(project, "area_sections", None) if project is not None else None

        if isinstance(area_sections, dict) and area_sections:
            if self.area_section_name and self.area_section_name in area_sections:
                sec = area_sections[self.area_section_name]
            else:
                sec = next(iter(area_sections.values()))
            thick = getattr(sec, "thickness", None)
            return sec, float(thick) if (thick and thick > 0) else float(self.area_thickness)

        return None, float(self.area_thickness)

    def _resolve_link_prop(self) -> str:
        app = self.app
        project = getattr(app, "current_project", None) if app is not None else None
        link_props = getattr(project, "link_props", None) if project is not None else None
        if isinstance(link_props, dict) and link_props:
            if self.link_prop_name in link_props:
                return self.link_prop_name
            return next(iter(link_props.keys()))
        return self.link_prop_name or "LINK1"
    
    def _resolve_existing_point(self, pt: Point) -> Point:
        """Aynı koordinatta kayıtlı bir Node.point veya Point varsa onu döndürür."""
        if isinstance(pt, Node):
            return pt.point

        app = self.app
        project = getattr(app, "current_project", None) if app is not None else None
        math_model = getattr(project, "math_model", None) if project is not None else None
        if math_model is None:
            return pt

        # 1) Öncelik: Mevcut yapısal Node'ların Point referansları
        nodes = getattr(math_model, "nodes", None)
        if isinstance(nodes, dict):
            best_nd_pt: Point | None = None
            best_dist = 1e-2
            for nd in nodes.values():
                nd_pt = getattr(nd, "point", None)
                if isinstance(nd_pt, Point):
                    if nd_pt is pt or nd_pt.unique_id == pt.unique_id:
                        return nd_pt
                    d = nd_pt.distance_to(pt)
                    if d < best_dist:
                        best_dist = d
                        best_nd_pt = nd_pt
            if best_nd_pt is not None:
                return best_nd_pt

        # 2) İkincil: Saf geometrik Point havuzu
        pts = getattr(math_model, "points", None)
        if isinstance(pts, dict):
            if getattr(pt, "unique_id", None) in pts:
                return pts[pt.unique_id]
            for existing in pts.values():
                if self._same(existing, pt):
                    return existing

        return pt

    def _ensure_node_for_point(self, pt: Point) -> Node:
        """Point'in bağlı bir structural_node'u yoksa oluşturup bağlar."""
        if pt.structural_node is not None:
            return pt.structural_node
        return Node(point=pt, label=pt.label)

    def _click_segment_element(self, target: Point) -> bool:
        if not self.points:
            self.points.append(target)
            return True
        if self._same(target, self.points[0]):
            return True
        self.points.append(target)
        self._close_segment_element()
        return True

    def _close_segment_element(self) -> None:
        if len(self.points) < 2:
            self.cancel()
            return

        p1 = self._resolve_existing_point(self.points[0])
        p2 = self._resolve_existing_point(self.points[1])
        line = Line(p1=p1, p2=p2)

        if self.mode == "frame":
            ni = self._ensure_node_for_point(p1)
            nj = self._ensure_node_for_point(p2)
            default_sec = self._resolve_frame_section()
            rotation_deg=self.frame_rotation_deg
            elem = Frame(line=line, node_i=ni, node_j=nj, section=default_sec)
            self._emit_drawn(elem)

        elif self.mode == "link":
            ni = self._ensure_node_for_point(p1)
            nj = self._ensure_node_for_point(p2)
            propname=self._resolve_link_prop()
            elem = Link(line=line, node_i=ni, node_j=nj, propname=propname)
            self._emit_drawn(elem)
        else:
            self._emit_drawn(line)

        self.cancel()

    def _close_rectangle(self) -> None:
        if len(self.points) < 2:
            self.cancel()
            return
        corners = [
            self._resolve_existing_point(Point(x, y, z))
            for x, y, z in self.ucs_rectangle_corners(self.points[0], self.points[1])
        ]
        self._finalize_polygon_or_area(corners)

    def _polygon_from_inside(self, start: Point) -> None:
        app = self.app
        project = app.current_project if app is not None else None
        math_model = getattr(project, "math_model", None) if project is not None else None

        pool: list[Point] = []
        if math_model is not None:
            if hasattr(math_model, "points"):
                pool.extend(math_model.points.values())
            for nd in getattr(math_model, "nodes", {}).values():
                pt = getattr(nd, "point", None)
                if isinstance(pt, Point) and pt not in pool:
                    pool.append(pt)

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
        self._finalize_polygon_or_area(near)

    def _finalize_polygon_or_area(self, pts: list[Point]) -> None:
        resolved = [self._resolve_existing_point(p) for p in pts]
        polygon = Polygon(points=resolved, label="")

        if self.mode == "area":
            nodes = [self._ensure_node_for_point(p) for p in resolved]
            area_sec, thick = self._resolve_area_props()
            area = Area(
                polygon=polygon,
                nodes=nodes,
                area_section=area_sec,
                thickness=thick,
            )
            self._emit_drawn(area)
        else:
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
        if button == 1:                    # RIGHT → iptal
            if self.is_active:
                self._consumed.add(button)
            self.cancel()
            return True
        if button != 0:                    # MIDDLE ve diğerleri → dokunma
            return False
        self._consumed.add(button)
        self.on_mouse_click(x, y)
        return True

    def handle_release(self, x: float, y: float, button: int) -> bool:
        if button not in self._consumed:
            return False
        self._consumed.discard(button)
        return True

    def handle_move(self, x: float, y: float, dx: float, dy: float) -> bool:
        if not self.is_active:
            return False
        if self._navigation_gesture_active():
            return False
        self.on_mouse_move(x, y)
        return True

    def handle_key(self, key, mods) -> bool:
        if mods:
            return False
        return self.on_key_press(key)

    def handle_scroll(self, delta) -> bool:
        return False