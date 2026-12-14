# app/services/pick_service.py
from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import glfw
import numpy as np

from app.services.snap_query import Point, SnapQueryMixin
from domain.element import Area, Frame, Line, Link, Node, Polygon, Solid
from logging_config import CadLogger

logger = CadLogger.get(__name__)

StepKind = Literal["point", "element", "elements"]


def notify(app: Any, message: str, level: str = "info") -> None:
    ui = getattr(app, "ui", None)
    if ui is not None and hasattr(ui, "push_status"):
        ui.push_status(message, level=level)


@dataclass
class PickStep:
    kind: StepKind = "point"
    prompt: str = ""
    allowed_types: tuple[type, ...] | None = None
    min_count: int = 1
    relative_to_last_point: bool = False


@dataclass
class PickContext:
    points: list[Point] = field(default_factory=list)
    elements: list[Any] = field(default_factory=list)
    element_groups: list[list[Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def vector(self) -> tuple[float, float, float]:
        if len(self.points) < 2:
            return (0.0, 0.0, 0.0)
        p0, p1 = self.points[0], self.points[1]
        return (float(p1.x - p0.x), float(p1.y - p0.y), float(p1.z - p0.z))

    @property
    def distance(self) -> float:
        dx, dy, dz = self.vector
        return math.sqrt(dx * dx + dy * dy + dz * dz)


@dataclass
class PickWorkflow:
    steps: list[PickStep]
    on_done: Callable[[Any], None]
    title: str = ""
    on_cancel: Callable[[], None] | None = None
    legacy_point_list: bool = False
    preview_fn: Callable[[PickContext, Point | None], list[tuple[tuple[float, float, float], tuple[float, float, float]]]] | None = None
    show_rubber_band: bool = True
    ctx: PickContext = field(default_factory=PickContext)
    step_index: int = 0
    current_group: list[Any] = field(default_factory=list)

    @property
    def is_finished(self) -> bool:
        return self.step_index >= len(self.steps)

    @property
    def current_step(self) -> PickStep | None:
        return self.steps[self.step_index] if not self.is_finished else None

    @property
    def prompt(self) -> str:
        st = self.current_step
        return st.prompt if st is not None else ""


class PickService(SnapQueryMixin):
    MOVE_THROTTLE = 0.033

    def __init__(self, app: Any = None) -> None:
        self._app = app
        self.tool: PickWorkflow | None = None
        self.hover_node: Point | None = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.hover_element: Any = None
        self.mouse_world_pos: Point | None = None
        self._last_move = 0.0
        self._consumed: set[int] = set()

    @property
    def app(self) -> Any:
        return self._app

    @property
    def is_active(self) -> bool:
        return self.tool is not None

    @property
    def points(self) -> list[Point]:
        return self.tool.ctx.points if self.tool is not None else []

    @property
    def elements(self) -> list[Any]:
        return self.tool.ctx.elements if self.tool is not None else []

    def _say(self, message: str, level: str = "info") -> None:
        notify(self._app, message, level)

    def _reset(self) -> PickWorkflow | None:
        tool = self.tool
        self.tool = None
        self.hover_node = None
        self.hover_is_snap = False
        self.hover_snap_type = "default"
        self.hover_element = None
        self.mouse_world_pos = None
        return tool

    # ------------------------------------------------------------------
    # Başlatma Sözleşmeleri (Eski Nokta API + Yeni Workflow API)
    # ------------------------------------------------------------------
    def start(
        self,
        prompts: list[str],
        on_done: Callable[[list[Point]], None],
        title: str = "",
        on_cancel: Callable[[], None] | None = None,
    ) -> None:
        if not prompts:
            raise ValueError("En az bir istem (prompt) gerekli.")
        steps = [
            PickStep(kind="point", prompt=p, relative_to_last_point=(i > 0))
            for i, p in enumerate(prompts)
        ]
        self.pick_workflow(
            steps=steps,
            on_done=on_done,
            title=title,
            on_cancel=on_cancel,
            legacy_point_list=True,
        )

    def pick_workflow(
        self,
        steps: list[PickStep],
        on_done: Callable[[Any], None],
        title: str = "",
        on_cancel: Callable[[], None] | None = None,
        initial_elements: list[Any] | None = None,
        meta: dict[str, Any] | None = None,
        preview_fn: Callable[[PickContext, Point | None], list[tuple[tuple[float, float, float], tuple[float, float, float]]]] | None = None,
        show_rubber_band: bool = True,
        legacy_point_list: bool = False,
    ) -> None:
        if not steps:
            raise ValueError("En az bir PickStep gerekli.")
        app = self._app
        draw = getattr(app, "draw_service", None)
        if draw is not None and draw.is_active:
            draw.cancel()
        self._reset()

        ctx = PickContext(
            elements=list(initial_elements or []),
            meta=dict(meta or {}),
        )
        if initial_elements:
            ctx.element_groups.append(list(initial_elements))

        self.tool = PickWorkflow(
            steps=list(steps),
            on_done=on_done,
            title=title,
            on_cancel=on_cancel,
            legacy_point_list=legacy_point_list,
            preview_fn=preview_fn,
            show_rubber_band=show_rubber_band,
            ctx=ctx,
        )
        self._announce_step()

    def _announce_step(self) -> None:
        tool = self.tool
        if tool is None or tool.is_finished:
            return
        st = tool.current_step
        suffix = ""
        if st is not None and st.kind == "elements" and tool.current_group:
            suffix = f" [{len(tool.current_group)} seçili — Onay: Enter/Sağ Tık]"
        msg = f"{tool.title}: {tool.prompt}{suffix}" if tool.title else f"{tool.prompt}{suffix}"
        self._say(msg)

    def cancel(self, silent: bool = False) -> None:
        tool = self._reset()
        if tool is None:
            return
        if tool.on_cancel is not None:
            try:
                tool.on_cancel()
            except Exception:
                logger.exception("[PickService] on_cancel hatası")
        if not silent:
            self._say("İptal edildi.", "warn")

    def reset(self) -> None:
        self.cancel(silent=True)

    # ------------------------------------------------------------------
    # Adım İlerletme ve Programatik Giriş
    # ------------------------------------------------------------------
    def _complete_workflow(self, tool: PickWorkflow) -> None:
        done = self._reset()
        if done is None:
            return
        payload = list(done.ctx.points) if done.legacy_point_list else done.ctx
        try:
            done.on_done(payload)
        except Exception as exc:
            logger.exception("[PickService] on_done hatası")
            self._say(f"{done.title or 'İşlem'} hatası: {exc}", "error")

    def _advance_step(self) -> bool:
        tool = self.tool
        if tool is None:
            return False
        tool.step_index += 1
        if tool.is_finished:
            self._complete_workflow(tool)
            return True
        self._announce_step()
        return True

    def feed(self, point: Point) -> bool:
        """Programatik veya tıklamayla nokta girişi."""
        tool = self.tool
        if tool is None or tool.is_finished:
            return False
        st = tool.current_step
        if st is None or st.kind != "point":
            return False
        tool.ctx.points.append(point)
        return self._advance_step()

    def feed_distance(self, distance: float) -> bool:
        """Aktif imleç yönünde (veya UCS +X yönünde) `distance` kadar öteleyerek nokta girer."""
        tool = self.tool
        if tool is None or tool.is_finished:
            return False
        st = tool.current_step
        if st is None or st.kind != "point":
            return False

        if not tool.ctx.points:
            # İlk noktaysa UCS orijininden +X yönünde nokta üret
            vp = self._active_vp()
            ucs = getattr(vp, "ucs", None) if vp is not None else None
            if ucs is not None:
                p = ucs.local_to_world((float(distance), 0.0, 0.0))
                return self.feed(Point(float(p[0]), float(p[1]), float(p[2])))
            return self.feed(Point(float(distance), 0.0, 0.0))

        base = tool.ctx.points[-1]
        cursor = self.preview_endpoint()
        dx, dy, dz = 1.0, 0.0, 0.0
        if cursor is not None:
            vx, vy, vz = cursor.x - base.x, cursor.y - base.y, cursor.z - base.z
            norm = math.sqrt(vx * vx + vy * vy + vz * vz)
            if norm > 1e-9:
                dx, dy, dz = vx / norm, vy / norm, vz / norm
        return self.feed(
            Point(
                base.x + dx * float(distance),
                base.y + dy * float(distance),
                base.z + dz * float(distance),
            )
        )

    def feed_element(self, element: Any) -> bool:
        tool = self.tool
        if tool is None or tool.is_finished or element is None:
            return False
        st = tool.current_step
        if st is None:
            return False
        if st.allowed_types and not isinstance(element, st.allowed_types):
            self._say("Bu adım için uygun eleman tipi değil.", "warn")
            return False

        if st.kind == "element":
            tool.ctx.elements.append(element)
            tool.ctx.element_groups.append([element])
            return self._advance_step()

        if st.kind == "elements":
            if element in tool.current_group:
                tool.current_group.remove(element)
            else:
                tool.current_group.append(element)
            self._sync_selection_highlight(tool.current_group)
            self._announce_step()
            return True

        return False

    def confirm_current_step(self) -> bool:
        """`elements` adımını Enter veya sağ tıkla onaylayıp bir sonraki adıma geçirir."""
        tool = self.tool
        if tool is None or tool.is_finished:
            return False
        st = tool.current_step
        if st is None or st.kind != "elements":
            return False
        if len(tool.current_group) < st.min_count:
            self._say(f"En az {st.min_count} eleman seçmelisiniz.", "warn")
            return True
        committed = list(tool.current_group)
        tool.current_group.clear()
        tool.ctx.elements.extend(committed)
        tool.ctx.element_groups.append(committed)
        return self._advance_step()

    def _sync_selection_highlight(self, elements: list[Any]) -> None:
        eng = self._engine()
        sel_mgr = getattr(eng, "sel_mgr", None) if eng is not None else None
        if sel_mgr is None:
            return
        from core.selection_policy import SelectionMode
        sel_mgr.select_multiple(list(elements), mode=SelectionMode.REPLACE)

    # ------------------------------------------------------------------
    # Sahne Üzerinden Eleman Bulma (ID-Pass + Geometrik Fallback)
    # ------------------------------------------------------------------
    def _pick_element_at(
        self,
        x: float,
        y: float,
        vp,
        allowed_types: tuple[type, ...] | None = None,
    ) -> Any:
        eng = self._engine()
        if eng is None:
            return None

        # 1) Engine hover_id / ID-pass sonucu varsa öncelikle kontrol et
        hover_id = getattr(eng, "hover_id", 0) or 0
        if hover_id > 0 and hasattr(eng, "_find_element"):
            cand = eng._find_element(hover_id)
            if cand is not None and (not allowed_types or isinstance(cand, allowed_types)):
                return cand

        # 2) Ekran koordinatına göre geometrik tarama (Frame, Link, Line, Area, Polygon, Node, Point)
        cam = vp.camera if vp is not None else getattr(eng, "cam", None)
        w = vp.width if vp is not None else getattr(eng, "w", 0)
        h = vp.height if vp is not None else getattr(eng, "h", 0)
        visible_ids = getattr(vp, "visible_ids", None) if vp is not None else None
        if cam is None or w <= 0 or h <= 0:
            return None

        from pyglm import glm
        mvp = cam.get_projection_matrix() @ cam.get_view_matrix()

        def _proj(wx: float, wy: float, wz: float) -> tuple[float, float] | None:
            v4 = mvp * glm.vec4(wx, wy, wz, 1.0)
            if abs(v4.w) < 1e-12:
                return None
            ndc_z = v4.z / v4.w
            if ndc_z < -1.0 or ndc_z > 1.0:
                return None
            return (v4.x / v4.w + 1.0) * 0.5 * w, (1.0 - v4.y / v4.w) * 0.5 * h

        def _seg_d2(a: tuple[float, float], b: tuple[float, float]) -> float:
            dx, dy = b[0] - a[0], b[1] - a[1]
            denom = dx * dx + dy * dy
            if denom < 1e-12:
                return (x - a[0]) ** 2 + (y - a[1]) ** 2
            t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / denom))
            cx, cy = a[0] + t * dx, a[1] + t * dy
            return (x - cx) ** 2 + (y - cy) ** 2

        best_el = None
        best_d2 = 12.0 ** 2  # 12 px yakalama yarıçapı

        proj = getattr(self._app, "current_project", None)
        mm = getattr(proj, "math_model", None) if proj is not None else getattr(eng, "math_model", None)
        scn = getattr(proj, "scene", None) if proj is not None else getattr(eng, "scene", None)

        pools = []
        for src in (mm, scn):
            if src is None:
                continue
            for attr in ("nodes", "points", "frames", "links", "lines", "areas", "polygons"):
                d = getattr(src, attr, None)
                if isinstance(d, dict):
                    pools.append(d.values())

        for pool in pools:
            for el in pool:
                if not getattr(el, "is_visible", True):
                    continue
                uid = getattr(el, "unique_id", None)
                if visible_ids is not None and uid not in visible_ids:
                    continue
                if allowed_types and not isinstance(el, allowed_types):
                    continue

                d2 = float("inf")
                if isinstance(el, (Node, Point)):
                    sp = _proj(el.x, el.y, el.z)
                    if sp is not None:
                        d2 = (sp[0] - x) ** 2 + (sp[1] - y) ** 2
                elif isinstance(el, (Frame, Link)):
                    ni, nj = getattr(el, "node_i", None), getattr(el, "node_j", None)
                    if ni is not None and nj is not None:
                        sa, sb = _proj(ni.x, ni.y, ni.z), _proj(nj.x, nj.y, nj.z)
                        if sa is not None and sb is not None:
                            d2 = _seg_d2(sa, sb)
                elif isinstance(el, Line):
                    p1 = getattr(el, "p1", None) or getattr(el, "v1", None)
                    p2 = getattr(el, "p2", None) or getattr(el, "v2", None)
                    if p1 is not None and p2 is not None:
                        sa, sb = _proj(p1.x, p1.y, p1.z), _proj(p2.x, p2.y, p2.z)
                        if sa is not None and sb is not None:
                            d2 = _seg_d2(sa, sb)
                elif isinstance(el, (Area, Polygon)):
                    pts = list(getattr(el, "points", None) or getattr(el, "nodes", None) or ())
                    if len(pts) >= 3:
                        spts = [_proj(p.x, p.y, p.z) for p in pts]
                        if all(sp is not None for sp in spts):
                            edge_d2 = min(_seg_d2(spts[i], spts[(i + 1) % len(spts)]) for i in range(len(spts)))
                            cx = sum(sp[0] for sp in spts) / len(spts)
                            cy = sum(sp[1] for sp in spts) / len(spts)
                            cent_d2 = (cx - x) ** 2 + (cy - y) ** 2
                            d2 = min(edge_d2, cent_d2 * 0.6)

                if d2 < best_d2:
                    best_d2 = d2
                    best_el = el

        return best_el

    # ------------------------------------------------------------------
    # Giriş Olayları (Fare & Klavye)
    # ------------------------------------------------------------------
    def on_mouse_move(self, x: float, y: float) -> None:
        if self.tool is None or self.tool.is_finished:
            return
        now = time.perf_counter()
        if now - self._last_move < self.MOVE_THROTTLE:
            return
        self._last_move = now

        vp = self._active_vp()
        st = self.tool.current_step

        if st is not None and st.kind in ("element", "elements"):
            self.hover_element = self._pick_element_at(x, y, vp, allowed_types=st.allowed_types)
            self.hover_node = None
            self.hover_is_snap = False
            self.hover_snap_type = "default"
            self.mouse_world_pos = self._screen_to_plane_point(x, y, vp)
        else:
            self.hover_element = None
            target, is_snap, snap_type = self._query_snap(x, y, vp)
            self.hover_node = target
            self.hover_is_snap = is_snap
            self.hover_snap_type = snap_type
            self.mouse_world_pos = self._screen_to_plane_point(x, y, vp)

        eng = self._engine()
        if eng is not None and hasattr(eng, "update_world_pos"):
            eng.update_world_pos(x, y, vp=vp)

    def on_mouse_click(self, x: float, y: float) -> bool:
        if self.tool is None or self.tool.is_finished:
            return False
        vp = self._active_vp()
        st = self.tool.current_step
        if st is None:
            return False

        if st.kind in ("element", "elements"):
            el = self._pick_element_at(x, y, vp, allowed_types=st.allowed_types)
            if el is None:
                self._say("Uygun bir eleman üzerine tıklayın.", "warn")
                return True
            self.feed_element(el)
            return True

        target, _, _ = self._query_snap(x, y, vp)
        if target is None:
            target = self._screen_to_plane_point(x, y, vp)
        if target is None:
            return True
        self.feed(target)
        return True

    def on_key_press(self, key) -> bool:
        if self.tool is None:
            return False
        if key == glfw.KEY_ESCAPE:
            self.cancel()
            return True
        st = self.tool.current_step
        if key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            if st is not None and st.kind == "elements":
                self.confirm_current_step()
                return True
        if key == glfw.KEY_BACKSPACE:
            if st is not None and st.kind == "elements" and self.tool.current_group:
                self.tool.current_group.pop()
                self._sync_selection_highlight(self.tool.current_group)
                self._announce_step()
                return True
            if self.tool.ctx.points:
                self.tool.ctx.points.pop()
                if self.tool.step_index > 0:
                    self.tool.step_index -= 1
                self._announce_step()
                return True
        return False

    def handle_click(self, x: float, y: float, button: int) -> bool:
        if self.tool is None:
            return False
        if button == 0:
            self._consumed.add(0)
            self.on_mouse_click(x, y)
            return True
        if button == 1:
            self._consumed.add(1)
            st = self.tool.current_step
            if st is not None and st.kind == "elements" and len(self.tool.current_group) >= st.min_count:
                self.confirm_current_step()
            else:
                self.cancel()
            return True
        return False

    def handle_release(self, x: float, y: float, button: int) -> bool:
        if button in self._consumed:
            self._consumed.discard(button)
            return True
        return False

    def handle_move(self, x: float, y: float, dx: float, dy: float) -> bool:
        if self.tool is None:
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

    # ------------------------------------------------------------------
    # Canlı Önizleme Verisi (InteractionRenderer Tarafından Okunur)
    # ------------------------------------------------------------------
    def preview_endpoint(self) -> Point | None:
        if self.hover_node is not None:
            return self._to_point(self.hover_node)
        return self.mouse_world_pos

    def preview_segments(self) -> list[tuple[tuple[float, float, float], tuple[float, float, float]]]:
        """Son seçilen nokta ile aktif imleç arasındaki referans çizgileri."""
        tool = self.tool
        if tool is None or tool.is_finished or not tool.show_rubber_band:
            return []
        st = tool.current_step
        if st is None or st.kind != "point" or not tool.ctx.points:
            return []
        ep = self.preview_endpoint()
        if ep is None:
            return []
        segs: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
        pts = tool.ctx.points
        for i in range(len(pts) - 1):
            segs.append(((pts[i].x, pts[i].y, pts[i].z), (pts[i + 1].x, pts[i + 1].y, pts[i + 1].z)))
        last = pts[-1]
        segs.append(((last.x, last.y, last.z), (ep.x, ep.y, ep.z)))
        return segs

    def preview_ghosts(self) -> list[tuple[tuple[float, float, float], tuple[float, float, float]]]:
        """Komuta özel hayalet kopya/dönüşüm çizgi segmentleri."""
        tool = self.tool
        if tool is None or tool.is_finished or tool.preview_fn is None:
            return []
        try:
            return tool.preview_fn(tool.ctx, self.preview_endpoint()) or []
        except Exception:
            return []

    def marker_world_size(self) -> float:
        vp = self._active_vp()
        cam = vp.camera if vp is not None else None
        if cam is None:
            return 50.0
        return max(float(cam.distance) * 0.008, 1e-3)


# ======================================================================
# Transform / Replicate / Rotate / Mirror İçin Hazır Hayalet Önizleme Üreticileri
# ======================================================================
def extract_element_segments(
    elements: list[Any],
) -> list[tuple[tuple[float, float, float], tuple[float, float, float]]]:
    """Verilen eleman kümesinin tüm tel kafes kenarlarını 3B segment listesi olarak çıkarır."""
    segs: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    for el in elements:
        if isinstance(el, (Frame, Link)):
            ni, nj = getattr(el, "node_i", None), getattr(el, "node_j", None)
            if ni is not None and nj is not None:
                segs.append(((ni.x, ni.y, ni.z), (nj.x, nj.y, nj.z)))
        elif isinstance(el, Line):
            p1 = getattr(el, "p1", None) or getattr(el, "v1", None)
            p2 = getattr(el, "p2", None) or getattr(el, "v2", None)
            if p1 is not None and p2 is not None:
                segs.append(((p1.x, p1.y, p1.z), (p2.x, p2.y, p2.z)))
        elif isinstance(el, (Area, Polygon)):
            pts = list(getattr(el, "points", None) or getattr(el, "nodes", None) or ())
            for i in range(len(pts)):
                a, b = pts[i], pts[(i + 1) % len(pts)]
                segs.append(((a.x, a.y, a.z), (b.x, b.y, b.z)))
        elif isinstance(el, Solid):
            pts = getattr(el, "points", None) or ()
            for face in getattr(el, "faces", None) or ():
                for i in range(len(face)):
                    ia, ib = face[i], face[(i + 1) % len(face)]
                    if 0 <= ia < len(pts) and 0 <= ib < len(pts):
                        pa, pb = pts[ia], pts[ib]
                        segs.append(((pa.x, pa.y, pa.z), (pb.x, pb.y, pb.z)))
        elif isinstance(el, (Node, Point)):
            d = 40.0
            segs.append(((el.x - d, el.y, el.z), (el.x + d, el.y, el.z)))
            segs.append(((el.x, el.y - d, el.z), (el.x, el.y + d, el.z)))
    return segs


def make_translation_ghost_preview(count: int = 1):
    """Move (`count=1`) ve Replicate (`count>=1`) için hayalet kopya önizleyici üretir."""
    n_copies = max(1, int(count))

    def _preview(ctx: PickContext, cursor: Point | None):
        if not ctx.points or cursor is None or not ctx.elements:
            return []
        base = ctx.points[0]
        dx, dy, dz = cursor.x - base.x, cursor.y - base.y, cursor.z - base.z
        base_segs = extract_element_segments(ctx.elements)
        ghosts = []
        for k in range(1, n_copies + 1):
            ox, oy, oz = dx * k, dy * k, dz * k
            for a, b in base_segs:
                ghosts.append(((a[0] + ox, a[1] + oy, a[2] + oz), (b[0] + ox, b[1] + oy, b[2] + oz)))
        return ghosts

    return _preview


def make_mirror_ghost_preview(copy: bool = True):
    """2 noktalı ayna ekseni (UCS normaline göre) üzerinden hayalet yansıma önizleyici."""

    def _preview(ctx: PickContext, cursor: Point | None):
        if not ctx.points or cursor is None or not ctx.elements:
            return []
        p0 = np.array([ctx.points[0].x, ctx.points[0].y, ctx.points[0].z], dtype=float)
        p1 = np.array([cursor.x, cursor.y, cursor.z], dtype=float)
        axis = p1 - p0
        norm = float(np.linalg.norm(axis))
        if norm < 1e-6:
            return []
        u = axis / norm
        # Ayna düzlemi normali: eksen x dünya Z (eksen Z'ye paralelse X ile çarp)
        up = np.array([0.0, 0.0, 1.0]) if abs(u[2]) < 0.99 else np.array([1.0, 0.0, 0.0])
        n = np.cross(u, up)
        n /= float(np.linalg.norm(n))

        def _reflect(pt: tuple[float, float, float]) -> tuple[float, float, float]:
            v = np.array(pt, dtype=float) - p0
            r = np.array(pt, dtype=float) - 2.0 * float(np.dot(v, n)) * n
            return (float(r[0]), float(r[1]), float(r[2]))

        return [(_reflect(a), _reflect(b)) for a, b in extract_element_segments(ctx.elements)]

    return _preview