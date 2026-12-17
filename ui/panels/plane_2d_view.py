# ui/widgets/plane_2d_view.py
from __future__ import annotations
from utils.assoc_utils import refresh_polygon_assoc

import math
from dataclasses import dataclass

import numpy as np
from imgui_bundle import imgui

from app.settings.categories import Category
from data.enums import SectionFilterMode

from logging_config import CadLogger
logger = CadLogger.get(__name__)

try:
    from assets.themes import ICONS
except Exception:  # pragma: no cover
    ICONS = {}

V2 = imgui.ImVec2
INF = float("inf")


def _c(r: int, g: int, b: int, a: int = 255) -> int:
    return (a << 24) | (b << 16) | (g << 8) | r


BAR = 24
HIT_PX = 7.0
COL_BG = _c(24, 26, 30)
COL_GRID = _c(40, 43, 48)
COL_BAR = _c(32, 35, 40, 240)
COL_CTX = _c(110, 115, 125)
COL_SEL = _c(90, 200, 255, 200)
COL_HOVER = _c(255, 220, 100)
COL_AX_U = _c(220, 80, 80)
COL_AX_V = _c(80, 200, 90)
COL_BOUNDS = _c(70, 200, 200, 200)
COL_RUBBER_F = _c(90, 200, 255, 40)
COL_RUBBER = _c(90, 200, 255, 220)

MODE_ITEMS = (
    (SectionFilterMode.INTERSECT, "Kesişen"),
    (SectionFilterMode.STRICT, "Tam içeride"),
    (SectionFilterMode.CLIP, "Kırp"),
)


def _ic(key: str, fallback: str) -> str:
    try:
        return ICONS.get(key, fallback)
    except Exception:
        return fallback


@dataclass
class PlaneBounds:
    u_min: float = -INF
    u_max: float = INF
    v_min: float = -INF
    v_max: float = INF
    d_minus: float = INF
    d_plus: float = INF

    def lo(self) -> np.ndarray:
        return np.array([self.u_min, self.v_min, -self.d_minus], float)

    def hi(self) -> np.ndarray:
        return np.array([self.u_max, self.v_max, self.d_plus], float)

    def finite_uv(self) -> bool:
        return all(math.isfinite(x) for x in (self.u_min, self.u_max, self.v_min, self.v_max))


def affine_from_axes(origin, u, v, n) -> tuple[np.ndarray, np.ndarray]:
    """Birim eksenlerden (M, L0) üretir: local = P @ M.T + L0."""
    M = np.stack([np.asarray(u, float), np.asarray(v, float), np.asarray(n, float)], axis=0)
    L0 = -M @ np.asarray(origin, float)
    return M, L0


def clip_segments(A: np.ndarray, B: np.ndarray, lo: np.ndarray, hi: np.ndarray):
    """Liang–Barsky (3B, vektörel). -> (ok, t0, t1)"""
    D = B - A
    n = len(A)
    t0, t1 = np.zeros(n), np.ones(n)
    ok = np.ones(n, bool)
    with np.errstate(divide="ignore", invalid="ignore"):
        for k in range(3):
            p = D[:, k]
            par = np.abs(p) < 1e-12
            ok &= ~par | ((A[:, k] >= lo[k]) & (A[:, k] <= hi[k]))
            ta = (lo[k] - A[:, k]) / p
            tb = (hi[k] - A[:, k]) / p
            tmin = np.where(par, -INF, np.minimum(ta, tb))
            tmax = np.where(par, INF, np.maximum(ta, tb))
            t0 = np.maximum(t0, tmin)
            t1 = np.minimum(t1, tmax)
    ok &= t0 <= t1
    return ok, t0, t1


class Plane2DView:
    panel_name = "plane_2d_view"
    title = "Plane 2D View"
    category = Category.TOOLS
    context = ("app","project",)
    
    default_width = 760.0
    default_height = 740.0
    default_pos = (20.0, 20.0)
    drawer_width = 760
    bounds_drawer_width = 300

    def __init__(self, app=None, project=None, title: str | None = None):
        self.app = app
        self._pinned_project = project
        if title:
            self.title = title
        self.visible = False

        # görünüm
        self.zoom = 1.0
        self.pan = np.zeros(2)
        self.rot_deg = 0.0
        self.flip = False
        self.show_grid = True
        self.show_all = False
        self.auto_align_up = True
        self._need_fit = True
        self._center = np.zeros(2)
        self._grid_step = 0.0

        # düzlem sınırı / filtre
        self.bounds: PlaneBounds | None = None
        self.bounds_enabled = True
        self.bounds_locked = False        # True ise kullanıcı kutuyu düzenleyemez
        self.filter_mode = SectionFilterMode.INTERSECT
        self.tol = 1e-6

        # etkileşim
        self.sel: set[int] = set()
        self.hover: int | None = None
        self._press: np.ndarray | None = None
        self._rubber_end: np.ndarray | None = None
        self.drawer: str | None = None

        # cache
        self._built = False
        self._cache_key = None
        self._M = np.eye(3)
        self._L0 = np.zeros(3)
        self._ids = np.zeros(0, int)
        self._LA = np.zeros((0, 3))
        self._LB = np.zeros((0, 3))
        self._mask = np.zeros(0, bool)
        self._t0 = np.zeros(0)
        self._t1 = np.ones(0)
        self._sa = np.zeros((0, 2))
        self._sb = np.zeros((0, 2))
        self._so_a = np.zeros((0, 2))   # kırpma dışı (soluk) kısımlar
        self._so_b = np.zeros((0, 2))
        self._so_c = np.zeros((0, 2))
        self._so_d = np.zeros((0, 2))
        self._status = ""
        self._last_project_id = None

        self.source = "grid"
        self.source_story: str | None = None
        self.source_plane: str | None = None
        self.grid_axis: str = "xy"
        self.grid_level: float | None = None
        self._bounds_source_key = None
        self.view_mode = "simple"   # "simple" | "outline"

    # ==================================================================
    #  ALT SINIF ARAYÜZÜ
    # ==================================================================
    def cache_key(self):
        proj = self.project
        pid = id(proj) if proj is not None else None
        return (self.source_key(), pid, self.grid_axis, self.grid_level, self.view_mode)

    def plane_affine(self) -> tuple[np.ndarray, np.ndarray]:
        proj = self.project
        if self.source == "story" and self.source_story and proj is not None:
            st = proj.get_story(self.source_story) if hasattr(proj, "get_story") else None
            if st is not None:
                return affine_from_axes(
                    origin=(0.0, 0.0, float(st.elevation)),
                    u=(1.0, 0.0, 0.0), v=(0.0, 1.0, 0.0), n=(0.0, 0.0, 1.0),
                )
        if self.source == "plane" and self.source_plane and proj is not None:
            plane = self._resolve_source_plane(proj)
            if plane is not None:
                return affine_from_axes(plane.origin, plane.u, plane.v, plane.normal)
        if self.source == "grid" and self.grid_level is not None:
            axis = self.grid_axis
            level = float(self.grid_level)
            if axis == "xy":
                return affine_from_axes(
                    origin=(0.0, 0.0, level),
                    u=(1.0, 0.0, 0.0), v=(0.0, 1.0, 0.0), n=(0.0, 0.0, 1.0),
                )
            if axis == "xz":
                return affine_from_axes(
                    origin=(0.0, level, 0.0),
                    u=(1.0, 0.0, 0.0), v=(0.0, 0.0, 1.0), n=(0.0, -1.0, 0.0),
                )
            if axis == "yz":
                return affine_from_axes(
                    origin=(level, 0.0, 0.0),
                    u=(0.0, 1.0, 0.0), v=(0.0, 0.0, 1.0), n=(1.0, 0.0, 0.0),
                )
        return affine_from_axes((0.0, 0.0, 0.0),
                                (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))

    def _model_segments(self, proj):
        mm = getattr(proj, "math_model", None)
        if mm is None:
            return [], np.zeros((0, 3)), np.zeros((0, 3))
        ids: list[int] = []
        A: list[np.ndarray] = []
        B: list[np.ndarray] = []
        offset = 1_000_000
        for uid, fr in getattr(mm, "frames", {}).items():
            ni = getattr(fr, "node_i", None)
            nj = getattr(fr, "node_j", None)
            if ni is None or nj is None:
                continue
            ids.append(offset + int(uid))
            A.append(np.asarray(ni.coords, float))
            B.append(np.asarray(nj.coords, float))
        return ids, np.asarray(A, float) if A else np.zeros((0, 3)), \
            np.asarray(B, float) if B else np.zeros((0, 3))

    def collect_segments(self):
        proj = self.project
        if proj is None:
            return [], np.zeros((0, 3)), np.zeros((0, 3))

        if self.source == "grid":
            grid = getattr(proj, "grid", None)
            if grid is None or self.grid_level is None:
                return [], np.zeros((0, 3)), np.zeros((0, 3))
            ids, A, B = self._grid_segments(grid, self.grid_axis, float(self.grid_level))
            mids, mA, mB = self._model_segments(proj)
            if mids:
                ids = list(ids) + list(mids)
                A = np.vstack([A, mA]) if len(A) else mA
                B = np.vstack([B, mB]) if len(B) else mB
            return ids, A, B

        if self.source == "story" and self.source_story:
            st = proj.get_story(self.source_story) if hasattr(proj, "get_story") else None
            grid = getattr(proj, "grid", None)
            if st is None or grid is None:
                return [], np.zeros((0, 3)), np.zeros((0, 3))
            z = float(st.elevation)
            ids, A, B = [], [], []
            for i, ax in enumerate(grid.axes):
                if ax.kind in ("ortho_z",) or ax.skip_bubble:
                    continue
                s, e = ax.start_point(), ax.end_point()
                ids.append(i)
                A.append(np.array([s[0], s[1], z]))
                B.append(np.array([e[0], e[1], z]))
            return ids, np.asarray(A, float), np.asarray(B, float)

        if self.source == "plane" and self.source_plane:
            plane = self._resolve_source_plane(proj)
            if plane is None:
                return [], np.zeros((0, 3)), np.zeros((0, 3))
            return self._segments_from_plane(plane, proj)

        return [], np.zeros((0, 3)), np.zeros((0, 3))

    def _grid_segments(self, grid, axis: str, level: float):
        xs = sorted(set(grid.x_coords)) or [0.0]
        ys = sorted(set(grid.y_coords)) or [0.0]
        zs = sorted(set(grid.z_coords)) or [0.0]
        ids: list[int] = []
        A: list[np.ndarray] = []
        B: list[np.ndarray] = []
        n = 0
        if axis == "xy":
            x0, x1 = xs[0], xs[-1]
            y0, y1 = ys[0], ys[-1]
            for x in xs:
                ids.append(n); A.append((x, y0, level)); B.append((x, y1, level)); n += 1
            for y in ys:
                ids.append(n); A.append((x0, y, level)); B.append((x1, y, level)); n += 1
        elif axis == "xz":
            x0, x1 = xs[0], xs[-1]
            z0, z1 = zs[0], zs[-1]
            for x in xs:
                ids.append(n); A.append((x, level, z0)); B.append((x, level, z1)); n += 1
            for z in zs:
                ids.append(n); A.append((x0, level, z)); B.append((x1, level, z)); n += 1
        elif axis == "yz":
            y0, y1 = ys[0], ys[-1]
            z0, z1 = zs[0], zs[-1]
            for y in ys:
                ids.append(n); A.append((level, y, z0)); B.append((level, y, z1)); n += 1
            for z in zs:
                ids.append(n); A.append((level, y0, z)); B.append((level, y1, z)); n += 1
        return ids, np.asarray(A, float), np.asarray(B, float)
    
    def on_plane_rebuilt(self) -> None: ...

    def refresh_bounds(self) -> None:
        proj = self.project
        if proj is None:
            self.bounds = PlaneBounds()
            return

        # Kaynak değişmediyse ve kullanıcı düzenleyebiliyorsa mevcut bounds'u koru
        key = self.source_key()
        if (not self.bounds_locked and self.bounds is not None
                and getattr(self, "_bounds_source_key", None) == key):
            return

        self._bounds_source_key = key
        b = PlaneBounds()
        self.bounds_locked = False

        if self.source == "story" and self.source_story:
            st = proj.get_story(self.source_story) if hasattr(proj, "get_story") else None
            grid = getattr(proj, "grid", None)
            if st is not None and grid is not None:
                xs = sorted(set(grid.x_coords)) or [-1e4, 1e4]
                ys = sorted(set(grid.y_coords)) or [-1e4, 1e4]
                b.u_min, b.u_max = xs[0], xs[-1]
                b.v_min, b.v_max = ys[0], ys[-1]
                b.d_minus = max(float(st.height), 0.0)
                b.d_plus = 0.0
            self.bounds_locked = False

        elif self.source == "plane" and self.source_plane:
            plane = self._resolve_source_plane(proj)
            if plane is not None:
                b.u_min = -INF if plane.u_min is None else float(plane.u_min)
                b.u_max = INF if plane.u_max is None else float(plane.u_max)
                b.v_min = -INF if plane.v_min is None else float(plane.v_min)
                b.v_max = INF if plane.v_max is None else float(plane.v_max)
                b.d_minus = float(plane.depth_minus)
                b.d_plus = float(plane.depth_plus)
            self.bounds_locked = False

        self.bounds = b

    def content_extent(self) -> np.ndarray:
        """Fit için local (u,v) noktaları (N,2)."""
        if len(self._ids):
            return np.vstack([self._LA[:, :2], self._LB[:, :2]])
        return np.array([[-1.0, -1.0], [1.0, 1.0]])

    def pinned_ids(self) -> set:
        return set()

    def item_style(self, uid: int) -> tuple[int, float]:
        if uid >= 1_000_000:
            return _c(200, 200, 200), 1.5
        if self.source == "plane":
            return _c(230, 180, 90), 1.5
        return COL_CTX, 1.0

    def draw_underlay(self, dl) -> None:
        if self.view_mode != "outline":
            return
        proj = self.project
        if proj is None:
            return
        col = _c(150, 160, 175)
        for uid, poly3d in self._outline_polygons(proj):
            if poly3d is None or len(poly3d) < 2:
                continue
            local = self.to_local(np.asarray(poly3d, float))
            scr = self.local_to_screen(local)
            n = len(scr)
            for i in range(n):
                p1 = scr[i]
                p2 = scr[(i + 1) % n]
                dl.add_line(V2(float(p1[0]), float(p1[1])),
                            V2(float(p2[0]), float(p2[1])), col, 1.0)
                
    def draw_overlay(self, dl) -> None: ...

    def _outline_polygons(self, proj):
        mm = getattr(proj, "math_model", None)
        if mm is None:
            return []
        out = []
        for uid, fr in getattr(mm, "frames", {}).items():
            ni = getattr(fr, "node_i", None)
            nj = getattr(fr, "node_j", None)
            if ni is None or nj is None:
                continue
            sec = getattr(fr, "section", None)
            if sec is None:
                continue
            w = float(getattr(sec, "width", 200.0)) / 2
            h = float(getattr(sec, "height", 200.0)) / 2
            try:
                axes = fr.get_local_axes()
                y_axis = np.asarray(axes[1], float)
                z_axis = np.asarray(axes[2], float)
            except Exception:
                continue
            p0 = np.asarray(ni.coords, float)
            p1 = np.asarray(nj.coords, float)
            poly = np.array([
                p0 + y_axis * w + z_axis * h,
                p0 - y_axis * w + z_axis * h,
                p1 - y_axis * w + z_axis * h,
                p1 + y_axis * w + z_axis * h,
            ])
            out.append((int(uid), poly))
        return out

    def top_bar(self) -> None:
        proj = self.project
        if proj is None:
            imgui.text_disabled("Proje yok")
            return

        self._source_button_grid()
        imgui.same_line()
        self._source_button_story()
        imgui.same_line()
        self._source_button_plane()

    def _pick_btn(self, label: str, tip: str, *, active: bool) -> bool:
        w = BAR * 3
        if active:
            imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(0.20, 0.45, 0.70, 1.0))
        clicked = imgui.button(f"{label}##{tip}", V2(w, BAR - 4))
        if active:
            imgui.pop_style_color()
        if imgui.is_item_hovered():
            imgui.set_tooltip(tip)
        return bool(clicked)

    def _source_button_grid(self) -> None:
        proj = self.project
        label = "Grid"
        if self.source == "grid" and self.grid_level is not None:
            label = f"{self.grid_axis.upper()} {self.grid_level:g}"
        active = self.source == "grid"
        if self._pick_btn(label, "Aks düzlemi seç", active=active):
            imgui.open_popup("##p2d_grid_popup")
        if imgui.begin_popup("##p2d_grid_popup"):
            planes = self.grid_planes()
            if not planes:
                imgui.text_disabled("Grid tanımlı değil")
            for axis, level in planes:
                sel = (self.source == "grid"
                    and self.grid_axis == axis
                    and self.grid_level is not None
                    and abs(self.grid_level - level) < 1e-6)
                txt = f"{axis.upper()} @ {level:g}"
                if imgui.menu_item(txt, "", sel)[0]:
                    self.grid_axis = axis
                    self.grid_level = level
                    self._bounds_source_key = None
                    self.set_source("grid")
            imgui.end_popup()

    def _source_button_story(self) -> None:
        proj = self.project
        stories = proj.ordered_stories() if hasattr(proj, "ordered_stories") else []
        active = self.source == "story"
        label = self.source_story if (active and self.source_story) else "Story"
        if self._pick_btn(label, "Kat kesiti seç", active=active):
            imgui.open_popup("##p2d_story_popup")
        if imgui.begin_popup("##p2d_story_popup"):
            if not stories:
                imgui.text_disabled("Story tanımlı değil")
            for st in stories:
                sel = st.name == self.source_story
                if imgui.menu_item(st.name, f"{st.elevation:.0f}", sel)[0]:
                    self.set_source("story", story=st.name)
            imgui.end_popup()

    def _source_button_plane(self) -> None:
        proj = self.project
        cuts = list(proj.section_cuts.keys()) if hasattr(proj, "section_cuts") else []
        active = self.source == "plane"
        label = self.source_plane if (active and self.source_plane) else "Plane"
        if self._pick_btn(label, "Kesit düzlemi seç", active=active):
            imgui.open_popup("##p2d_plane_popup")
        if imgui.begin_popup("##p2d_plane_popup"):
            if not cuts:
                imgui.text_disabled("Section cut yok")
            for name in cuts:
                sel = name == self.source_plane
                if imgui.menu_item(name, "", sel)[0]:
                    self.set_source("plane", plane=name)
            imgui.end_popup()
            
    def bottom_bar_left(self) -> None: ...
    def status_text(self) -> str:
        return ""

    def extra_left_items(self) -> list:
        """[(label, tip, active, callback), ...]"""
        
        return []

    def extra_right_items(self) -> list:
        """[(label, tip, drawer_key), ...]"""
        return []

    def draw_drawer(self, key: str) -> None: ...
    def on_delete_pressed(self) -> None: ...

    # ==================================================================
    #  Yardımcılar (alt sınıfların kullanımı için)
    # ==================================================================
    @property
    def project(self):
        if self._pinned_project is not None:
            return self._pinned_project
        return getattr(self.app, "current_project", None) if self.app else None

    def to_local(self, P: np.ndarray) -> np.ndarray:
        return np.atleast_2d(np.asarray(P, float)) @ self._M.T + self._L0

    def depth_text(self, uid: int) -> str:
        k = np.nonzero(self._ids == uid)[0]
        if not k.size:
            return ""
        a, b = self._LA[k[0], 2], self._LB[k[0], 2]
        return f"\nderinlik: {min(a, b):.1f} .. {max(a, b):.1f}"

    def invalidate(self) -> None:
        self._cache_key = None      

    def source_key(self) -> tuple:
        return (self.source, self.source_story, self.source_plane)

    def set_source(self, source: str, *, story: str | None = None,
               plane: str | None = None) -> None:
        if source == "grid" and self.grid_level is None:
            planes = self.grid_planes()
            if planes:
                self.grid_axis, self.grid_level = planes[0]
        self.source = source
        self.source_story = story
        self.source_plane = plane
        self._bounds_source_key = None   # <-- ekle
        self._built = False
        self._cache_key = None
        self.sel.clear()
        self._need_fit = True

    def _set_view_mode(self, mode: str) -> None:
        if mode == self.view_mode:
            return
        self.view_mode = mode
        self._built = False
        self._cache_key = None
        
    def local_to_screen(self, L: np.ndarray) -> np.ndarray:
        return self._to_scr(np.atleast_2d(L)[:, :2])

    def grid_planes(self) -> list[tuple[str, float]]:
        proj = self.project
        grid = getattr(proj, "grid", None) if proj is not None else None
        if grid is None:
            return []
        xs = sorted(set(grid.x_coords))
        ys = sorted(set(grid.y_coords))
        zs = sorted(set(grid.z_coords)) or [0.0]
        out: list[tuple[str, float]] = []
        if xs and ys:
            out += [("xy", float(z)) for z in zs]
        if xs and zs:
            out += [("xz", float(y)) for y in ys]
        if ys and zs:
            out += [("yz", float(x)) for x in xs]
        return out

    def grid_plane_bounds(self, axis: str) -> tuple[float, float, float, float]:
        proj = self.project
        grid = getattr(proj, "grid", None) if proj is not None else None
        if grid is None:
            return 0.0, 0.0, 0.0, 0.0
        xs = sorted(set(grid.x_coords)) or [0.0]
        ys = sorted(set(grid.y_coords)) or [0.0]
        zs = sorted(set(grid.z_coords)) or [0.0]
        if axis == "xy":
            return xs[0], xs[-1], ys[0], ys[-1]
        if axis == "xz":
            return xs[0], xs[-1], zs[0], zs[-1]
        if axis == "yz":
            return ys[0], ys[-1], zs[0], zs[-1]
        return 0.0, 0.0, 0.0, 0.0
    # ==================================================================
    #  Cache / sınıflandırma
    # ==================================================================
    def _ensure_cache(self) -> None:
        proj = self.project
        pid = id(proj) if proj is not None else None
        if pid != self._last_project_id:
            self._last_project_id = pid
            self._built = False
            self._cache_key = None
            self.sel.clear()
            self._need_fit = True

        key = self.cache_key()
        if self._built and key == self._cache_key:
            return
        self._cache_key = key
        self._M, self._L0 = self.plane_affine()
        ids, A, B = self.collect_segments()
        if len(ids):
            self._ids = np.asarray(ids, int)
            self._LA = self.to_local(np.asarray(A, float))
            self._LB = self.to_local(np.asarray(B, float))
        else:
            self._ids = np.zeros(0, int)
            self._LA = self._LB = np.zeros((0, 3))
        self.on_plane_rebuilt()
        if not self._built:
            if self.auto_align_up:
                self.align_up()
            self._need_fit = True
        self._built = True

    def _classify(self) -> None:
        n = len(self._ids)
        t0, t1 = np.zeros(n), np.ones(n)
        b = self.bounds
        if n == 0:
            self._mask, self._t0, self._t1 = np.zeros(0, bool), t0, t1
            return
        if self.show_all or not self.bounds_enabled or b is None:
            mask = np.ones(n, bool)
        else:
            lo, hi = b.lo() - self.tol, b.hi() + self.tol
            ok, a0, a1 = clip_segments(self._LA, self._LB, lo, hi)
            if self.filter_mode == SectionFilterMode.STRICT:
                inside = lambda L: ((L >= lo) & (L <= hi)).all(axis=1)
                mask = inside(self._LA) & inside(self._LB)
            elif self.filter_mode == SectionFilterMode.CLIP:
                mask = ok
                t0, t1 = np.where(ok, a0, 0.0), np.where(ok, a1, 1.0)
            else:
                mask = ok
        pins = self.pinned_ids()
        if pins:
            mask = mask | np.isin(self._ids, list(pins))
        self._mask, self._t0, self._t1 = mask, t0, t1

    def _displayed(self) -> None:
        D = self._LB - self._LA
        da = self._LA + self._t0[:, None] * D
        db = self._LA + self._t1[:, None] * D
        self._sa, self._sb = self._to_scr(da[:, :2]), self._to_scr(db[:, :2])
        clipped = self.filter_mode == SectionFilterMode.CLIP and self.bounds_enabled and not self.show_all
        if clipped:
            self._so_a, self._so_b = self._to_scr(self._LA[:, :2]), self._sa
            self._so_c, self._so_d = self._sb, self._to_scr(self._LB[:, :2])
        else:
            self._so_a = None

    # ==================================================================
    #  Dönüşümler
    # ==================================================================
    def _R(self) -> np.ndarray:
        t = math.radians(self.rot_deg)
        c, s = math.cos(t), math.sin(t)
        F = np.diag([-1.0 if self.flip else 1.0, 1.0])
        return np.array([[c, -s], [s, c]]) @ F

    def _to_scr(self, uv: np.ndarray) -> np.ndarray:
        r = np.atleast_2d(uv) @ self._R().T
        return (r + self.pan) * np.array([self.zoom, -self.zoom]) + self._center

    def _from_scr(self, s: np.ndarray) -> np.ndarray:
        r = (np.asarray(s) - self._center) / np.array([self.zoom, -self.zoom]) - self.pan
        return r @ self._R()

    def align_up(self) -> None:
        if self.source == "grid":
            self.rot_deg = 0.0
            return
        if self.source == "story":
            self.rot_deg = 0.0
            return
        # plane: mevcut mantık
        for axis in (np.array([0, 0, 1.0]), np.array([0, 1.0, 0])):
            z = self._M @ axis
            a, b = z[0], z[1]
            if math.hypot(a, b) > 0.2:
                self.rot_deg = (90.0 - math.degrees(math.atan2(b, a))) % 360.0
                return

    def fit(self, w: float, h: float) -> None:
        pts = self.content_extent()
        if len(pts) == 0:
            return
        r = pts @ self._R().T
        lo, hi = r.min(axis=0), r.max(axis=0)
        bw, bh = max(hi[0] - lo[0], 1e-6), max(hi[1] - lo[1], 1e-6)
        dw = self.bounds_drawer_width if self.drawer == "bounds" else self.drawer_width
        aw = max(w - 2 * BAR - (dw if self.drawer else 0), 100)
        ah = max(h - 2 * BAR, 100)
        self.zoom = float(np.clip(0.85 * min(aw / bw, ah / bh), 1e-4, 1e4))
        self.pan = -(lo + hi) * 0.5

    def _zoom_at(self, wheel: float, m: np.ndarray) -> None:
        f = 1.15 if wheel > 0 else 1 / 1.15
        r = self._from_scr(m) @ self._R().T
        self.zoom = float(np.clip(self.zoom * f, 1e-4, 1e4))
        self.pan = np.array([
            (m[0] - self._center[0]) / self.zoom - r[0],
            -(m[1] - self._center[1]) / self.zoom - r[1],
        ])

    # ==================================================================
    #  Pencere / ana döngü
    # ==================================================================
    def draw(self) -> None:
        if not self.visible:
            return
        imgui.set_next_window_size(V2(1000, 700), imgui.Cond_.first_use_ever)
        imgui.push_style_var(imgui.StyleVar_.window_padding, V2(0, 0))
        flags = (imgui.WindowFlags_.no_scrollbar
                 | imgui.WindowFlags_.no_scroll_with_mouse
                 | imgui.WindowFlags_.no_collapse)
        expanded, opened = imgui.begin(f"{self.title}##p2dview_{id(self)}", True, flags)
        imgui.pop_style_var()
        if expanded:
            self._draw_body()
        imgui.end()
        if opened is False:
            self.visible = False

    def _blockers(self, x0, y0, w, h):
        r = [(x0, y0, w, BAR), (x0, y0 + BAR, BAR, h - 2 * BAR),
            (x0 + w - BAR, y0 + BAR, BAR, h - 2 * BAR), (x0, y0 + h - BAR, w, BAR)]
        if self.drawer:
            dw = self.bounds_drawer_width if self.drawer == "bounds" else self.drawer_width
            r.append((x0 + w - BAR - dw, y0 + BAR, dw, h - 2 * BAR))
        return r

    @staticmethod
    def _in(r, m) -> bool:
        return r[0] <= m[0] <= r[0] + r[2] and r[1] <= m[1] <= r[1] + r[3]

    def _draw_body(self) -> None:
        if self.project is None:
            imgui.text_disabled("Aktif proje yok")
            return
        if self.source == "grid" and self.grid_level is None:
            self.set_source("grid")
        p0, sz = imgui.get_cursor_screen_pos(), imgui.get_content_region_avail()
        x0, y0, w, h = p0.x, p0.y, max(sz.x, 200.0), max(sz.y, 150.0)
        visible_w = w - (self.drawer_width + BAR if self.drawer else 0)
        self._center = np.array([x0 + BAR + visible_w / 2, y0 + BAR + (h - 2 * BAR) / 2])
        self._ensure_cache()
        if self._need_fit:
            self.fit(w, h)
            self._need_fit = False
        self.refresh_bounds()
        self._classify()
        self._displayed()

        io = imgui.get_io()
        m = np.array([io.mouse_pos.x, io.mouse_pos.y])
        blockers = self._blockers(x0, y0, w, h)
        free = (imgui.is_window_hovered() and x0 <= m[0] <= x0 + w and y0 <= m[1] <= y0 + h
                and not any(self._in(r, m) for r in blockers))

        dl = imgui.get_window_draw_list()
        dl.push_clip_rect(V2(x0, y0), V2(x0 + w, y0 + h), True)
        dl.add_rect_filled(V2(x0, y0), V2(x0 + w, y0 + h), COL_BG)
        if self.show_grid:
            self._draw_grid(dl, x0, y0, w, h)
        self._draw_bounds(dl)
        self.draw_underlay(dl)
        self._draw_items(dl)
        self.draw_overlay(dl)
        self.hover = self._hit(m) if free else None
        self._handle_input(dl, m, free, io)
        if self.hover is not None:
            tip = self.item_tooltip(self.hover)
            if tip:
                imgui.set_tooltip(tip)
        dl.pop_clip_rect()
        self._draw_chrome(dl, x0, y0, w, h)

    def item_tooltip(self, uid: int) -> str | None:
        if uid is None:
            return None

        proj = self.project
        mm = getattr(proj, "math_model", None) if proj is not None else None

        # --- model segmentleri (offset'li) ---
        if uid >= 1_000_000 and mm is not None:
            real = int(uid) - 1_000_000
            fr = mm.frames.get(real)
            if fr is not None:
                ni = getattr(fr, "node_i", None)
                nj = getattr(fr, "node_j", None)
                label = getattr(fr, "label", "") or f"Frame#{real}"
                sec = getattr(fr, "section", None)
                sec_name = getattr(sec, "name", "") if sec is not None else ""
                L = fr.get_length() if hasattr(fr, "get_length") else 0.0
                lines = [f"{label}  (frame #{real})"]
                if sec_name:
                    lines.append(f"kesit: {sec_name}")
                lines.append(f"uzunluk: {L:.1f}")
                if ni is not None and nj is not None:
                    lines.append(f"i: {tuple(round(v, 1) for v in ni.coords)}")
                    lines.append(f"j: {tuple(round(v, 1) for v in nj.coords)}")
                return "\n".join(lines)
            return f"frame #{real}"

        # --- plane kaynağı: id = frame uid ---
        if self.source == "plane" and mm is not None:
            fr = mm.frames.get(int(uid))
            if fr is not None:
                label = getattr(fr, "label", "") or f"Frame#{uid}"
                sec = getattr(fr, "section", None)
                sec_name = getattr(sec, "name", "") if sec is not None else ""
                lines = [f"{label}  (frame #{uid})"]
                if sec_name:
                    lines.append(f"kesit: {sec_name}")
                return "\n".join(lines)
            return f"id={uid}"

        # --- grid kaynağı: id = segment indeksi ---
        if self.source == "grid":
            axis = self.grid_axis.upper()
            lvl = self.grid_level
            txt = f"{axis} @ {lvl:g}" if lvl is not None else axis
            return f"{txt}\nsegment #{uid}{self.depth_text(uid)}"

        # --- story kaynağı: id = grid.axes indeksi ---
        if self.source == "story" and self.source_story:
            grid = getattr(proj, "grid", None) if proj is not None else None
            if grid is not None:
                axes = list(grid.axes)
                if 0 <= int(uid) < len(axes):
                    ax = axes[int(uid)]
                    label = getattr(ax, "label", "") or getattr(ax, "name", "")
                    kind = getattr(ax, "kind", "")
                    return f"{label or f'#{uid}'}  ({kind})\nkat: {self.source_story}"
            return f"story: {self.source_story}\nsegment #{uid}"

        return f"id={uid}{self.depth_text(uid)}"
    # ==================================================================
    #  Canvas çizimleri
    # ==================================================================
    def _draw_grid(self, dl, x0, y0, w, h) -> None:
        z = self.zoom
        c0 = (np.array([x0, y0]) - self._center) / np.array([z, -z]) - self.pan
        c1 = (np.array([x0 + w, y0 + h]) - self._center) / np.array([z, -z]) - self.pan
        xmin, xmax = sorted((c0[0], c1[0]))
        ymin, ymax = sorted((c0[1], c1[1]))
        raw = 60.0 / z
        step = 10 ** math.floor(math.log10(raw))
        for k in (1, 2, 5, 10):
            if step * k >= raw:
                step *= k
                break
        self._grid_step = step
        n, x = 0, math.ceil(xmin / step) * step
        while x <= xmax and n < 300:
            sx = self._center[0] + (x + self.pan[0]) * z
            dl.add_line(V2(sx, y0), V2(sx, y0 + h), COL_GRID)
            x += step
            n += 1
        y = math.ceil(ymin / step) * step
        while y <= ymax and n < 600:
            sy = self._center[1] - (y + self.pan[1]) * z
            dl.add_line(V2(x0, sy), V2(x0 + w, sy), COL_GRID)
            y += step
            n += 1
        o = self._to_scr(np.zeros(2))[0]
        L = 40.0
        ud = self._to_scr(np.array([1.0, 0]))[0] - o
        vd = self._to_scr(np.array([0, 1.0]))[0] - o
        ud, vd = ud / max(np.linalg.norm(ud), 1e-9), vd / max(np.linalg.norm(vd), 1e-9)
        dl.add_line(V2(*o), V2(*(o + ud * L)), COL_AX_U, 2.0)
        dl.add_line(V2(*o), V2(*(o + vd * L)), COL_AX_V, 2.0)
        dl.add_text(V2(*(o + ud * (L + 4))), COL_AX_U, "u")
        dl.add_text(V2(*(o + vd * (L + 4))), COL_AX_V, "v")

    def _draw_bounds(self, dl) -> None:
        b = self.bounds
        if b is None or not self.bounds_enabled or not b.finite_uv():
            return
        c = np.array([[b.u_min, b.v_min], [b.u_max, b.v_min], [b.u_max, b.v_max], [b.u_min, b.v_max]])
        s = self._to_scr(c)
        for i in range(4):
            dl.add_line(V2(*s[i]), V2(*s[(i + 1) % 4]), COL_BOUNDS, 1.5)

    def _draw_items(self, dl) -> None:
        idx = np.nonzero(self._mask)[0]
        if idx.size > 4000:
            idx = idx[:4000]
        styled = [(i, *self.item_style(int(self._ids[i]))) for i in idx]
        styled.sort(key=lambda t: t[2])                 # kalın (önemli) üstte
        faint = self._so_a is not None
        for i, col, th in styled:
            uid = int(self._ids[i])
            a, b = self._sa[i], self._sb[i]
            pa, pb = V2(float(a[0]), float(a[1])), V2(float(b[0]), float(b[1]))
            short = float(np.hypot(*(b - a))) < 4.0
            if faint and (self._t0[i] > 0 or self._t1[i] < 1):
                fc = (col & 0x00FFFFFF) | (60 << 24)
                for p, q in ((self._so_a[i], self._so_b[i]), (self._so_c[i], self._so_d[i])):
                    dl.add_line(V2(*p), V2(*q), fc, max(th - 0.5, 1.0))
            if uid in self.sel:
                if short:
                    dl.add_circle_filled(pa, 7, COL_SEL)
                else:
                    dl.add_line(pa, pb, COL_SEL, th + 5)
            if uid == self.hover:
                col = COL_HOVER
            if short:                                   # düzleme dik segment -> nokta
                dl.add_circle_filled(pa, 3.5 if th > 1 else 2.5, col)
            else:
                dl.add_line(pa, pb, col, th)

    # ==================================================================
    #  Etkileşim
    # ==================================================================
    def _hit(self, m: np.ndarray) -> int | None:
        idx = np.nonzero(self._mask)[0]
        if idx.size == 0:
            return None
        a, b = self._sa[idx], self._sb[idx]
        ab = b - a
        t = np.clip(((m - a) * ab).sum(axis=1) / np.maximum((ab * ab).sum(axis=1), 1e-9), 0, 1)
        q = a + ab * t[:, None]
        dist = np.hypot(q[:, 0] - m[0], q[:, 1] - m[1])
        k = int(np.argmin(dist))
        return int(self._ids[idx[k]]) if dist[k] <= HIT_PX else None

    def _handle_input(self, dl, m, free, io) -> None:
        space = imgui.is_key_down(imgui.Key.space)
        if free and io.mouse_wheel != 0:
            self._zoom_at(io.mouse_wheel, m)
        if free and (imgui.is_mouse_dragging(imgui.MouseButton_.middle, 0)
                     or imgui.is_mouse_dragging(imgui.MouseButton_.right, 0)
                     or (space and imgui.is_mouse_dragging(imgui.MouseButton_.left, 0))):
            self.pan = self.pan + np.array([io.mouse_delta.x, -io.mouse_delta.y]) / self.zoom
        if free and imgui.is_mouse_clicked(imgui.MouseButton_.left) and not space:
            self._press, self._rubber_end = m.copy(), m.copy()
        if self._press is not None:
            self._rubber_end = m.copy()
            if imgui.is_mouse_down(imgui.MouseButton_.left):
                if np.abs(m - self._press).max() > 4:
                    lo, hi = np.minimum(self._press, m), np.maximum(self._press, m)
                    dl.add_rect_filled(V2(*lo), V2(*hi), COL_RUBBER_F)
                    dl.add_rect(V2(*lo), V2(*hi), COL_RUBBER)
            else:
                self._finish_press(m, io)
                self._press = None
        if imgui.is_window_focused() and not io.want_text_input:
            if imgui.is_key_pressed(imgui.Key.delete):
                self.on_delete_pressed()
            if imgui.is_key_pressed(imgui.Key.escape):
                self.sel.clear()
            if imgui.is_key_pressed(imgui.Key.f):
                self._need_fit = True

    def _finish_press(self, m, io) -> None:
        start = self._press
        if np.abs(m - start).max() <= 4:
            uid = self._hit(start)
            if uid is None:
                if not (io.key_ctrl or io.key_shift):
                    self.sel.clear()
            elif io.key_ctrl:
                self.sel ^= {uid}
            elif io.key_shift:
                self.sel.add(uid)
            else:
                self.sel = {uid}
            return
        lo, hi = np.minimum(start, m), np.maximum(start, m)
        idx = np.nonzero(self._mask)[0]
        inside = lambda P: ((P >= lo) & (P <= hi)).all(axis=1)
        hit = (inside(self._sa[idx]) | inside(self._sb[idx])
               | inside((self._sa[idx] + self._sb[idx]) * 0.5))
        ids = {int(self._ids[i]) for i in idx[hit]}
        if io.key_ctrl:
            self.sel ^= ids
        elif io.key_shift:
            self.sel |= ids
        else:
            self.sel = ids

    # ==================================================================
    #  Şeritler
    # ==================================================================
    def _btn(self, label: str, tip: str, *, enabled: bool = True, active: bool = False,
             w: float = BAR - 2, h: float = BAR - 4) -> bool:
        if active:
            imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(0.20, 0.45, 0.70, 1.0))
        if not enabled:
            imgui.begin_disabled()
        clicked = imgui.button(f"{label}##{tip}", V2(w, h))
        if not enabled:
            imgui.end_disabled()
        if active:
            imgui.pop_style_color()
        if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
            imgui.set_tooltip(tip)
        return bool(clicked and enabled)

    def _draw_chrome(self, dl, x0, y0, w, h) -> None:
        for r in self._blockers(x0, y0, w, h)[:4]:
            dl.add_rect_filled(V2(r[0], r[1]), V2(r[0] + r[2], r[1] + r[3]), COL_BAR)
        imgui.push_style_var(imgui.StyleVar_.frame_padding, V2(3, 2))
        imgui.push_style_var(imgui.StyleVar_.item_spacing, V2(3, 2))
        imgui.set_cursor_screen_pos(V2(x0 + 3, y0 + 2))
        self.top_bar()
        self._left_bar(x0, y0)
        self._right_bar(x0, y0, w)
        self._bottom_bar(x0, y0, w, h)
        imgui.pop_style_var(2)
        if self.drawer:
            self._drawer(x0, y0, w, h)

    def _left_bar(self, x0, y0) -> None:
        imgui.set_cursor_screen_pos(V2(x0 + 1, y0 + BAR + 2))
        
               
        
        base = [
            ("Fit", "Sığdır [F]", False, lambda: setattr(self, "_need_fit", True)),
            ("<", "Görünümü 90° sola döndür", False, lambda: self._rot(90)),
            (">", "Görünümü 90° sağa döndür", False, lambda: self._rot(-90)),
            ("Up", "Dünya Z'sini yukarı getir", False, self._align_and_fit),
            ("Fl", "Arka yüzden bak (flip)", self.flip, self._toggle_flip),
            ("Gr", "Grid", self.show_grid, lambda: setattr(self, "show_grid", not self.show_grid)),
            ("All", "Filtreyi yok say: tüm segmentler", self.show_all,
             lambda: setattr(self, "show_all", not self.show_all)),
             ("L", "Basit çizgi modu", self.view_mode == "simple",
            lambda: self._set_view_mode("simple")),
            ("O", "Dış hat modu", self.view_mode == "outline",
            lambda: self._set_view_mode("outline")),
            ("Rf", "Geometriyi yeniden oku", False, self.invalidate),
        ]
        for lab, tip, act, fn in base + list(self.extra_left_items()):
            if self._btn(lab, tip, active=act):
                fn()
            imgui.set_cursor_screen_pos(V2(x0 + 1, imgui.get_cursor_screen_pos().y))

    def _rot(self, d: float) -> None:
        self.rot_deg = (self.rot_deg + d) % 360.0
        self._need_fit = True

    def _align_and_fit(self) -> None:
        self.align_up()
        self._need_fit = True

    def _toggle_flip(self) -> None:
        self.flip = not self.flip
        self.align_up()
        self._need_fit = True

    def _right_bar(self, x0, y0, w) -> None:
        imgui.set_cursor_screen_pos(V2(x0 + w - BAR + 1, y0 + BAR + 2))
        items = [("Snr", "Düzlem sınırı ve filtre modu", "bounds")] + list(self.extra_right_items())
        for lab, tip, key in items:
            if self._btn(lab, tip, active=self.drawer == key):
                self.drawer = None if self.drawer == key else key
            imgui.set_cursor_screen_pos(V2(x0 + w - BAR + 1, imgui.get_cursor_screen_pos().y))

    def _bottom_bar(self, x0, y0, w, h) -> None:
        imgui.set_cursor_screen_pos(V2(x0 + 3, y0 + h - BAR + 2))
        self.bottom_bar_left()
        imgui.same_line(0, 14)
        imgui.align_text_to_frame_padding()
        vis, tot = int(self._mask.sum()), len(self._ids)
        imgui.text_colored(imgui.ImVec4(0.55, 0.85, 1.0, 1.0),
                           f"{self.status_text()}  görünen {vis}/{tot}  grid {self._grid_step:g} {self._status}")
        # sağda: filtre modu
        imgui.set_cursor_screen_pos(V2(x0 + w - BAR - 108, y0 + h - BAR + 2))
        imgui.set_next_item_width(104)
        cur = next((i for i, (m, _) in enumerate(MODE_ITEMS) if m == self.filter_mode), 0)
        ch, i = imgui.combo("##p2d_mode", cur, [lbl for _, lbl in MODE_ITEMS])
        if ch:
            self.filter_mode = MODE_ITEMS[i][0]
        if imgui.is_item_hovered():
            imgui.set_tooltip("Düzlem sınırı: Kesişen / Tam içeride / Kırp")

    # ==================================================================
    #  Çekmece
    # ==================================================================
    def _begin_child(self, name, size) -> bool:
        try:
            return imgui.begin_child(name, size, imgui.ChildFlags_.borders)
        except AttributeError:
            return imgui.begin_child(name, size, True)

    def _drawer(self, x0, y0, w, h) -> None:
        dw = self.bounds_drawer_width if self.drawer == "bounds" else self.drawer_width
        imgui.set_cursor_screen_pos(V2(x0 + w - BAR - dw, y0 + BAR))
        imgui.push_style_var(imgui.StyleVar_.window_padding, V2(6, 4))
        if self._begin_child("##p2d_drawer", V2(dw, h - 2 * BAR)):
            if self.drawer == "bounds":
                self._bounds_drawer()
            else:
                self.draw_drawer(self.drawer)
        imgui.end_child()
        imgui.pop_style_var()

    def _bounds_drawer(self) -> None:
        imgui.push_item_width(160)
        imgui.text_colored(imgui.ImVec4(0.55, 0.85, 1.0, 1.0), "Düzlem sınırı")
        _, self.bounds_enabled = imgui.checkbox("Sınır filtresi aktif", self.bounds_enabled)
        _, self.show_all = imgui.checkbox("Filtreyi yok say", self.show_all)
        imgui.separator()
        imgui.text_disabled("Mod")
        for mode, lbl in MODE_ITEMS:
            if imgui.radio_button(f"{lbl}##mode_{mode.value}", self.filter_mode == mode):
                self.filter_mode = mode
            if imgui.is_item_hovered():
                imgui.set_tooltip({
                    SectionFilterMode.INTERSECT: "Kutuya giren segmentler tam çizilir.",
                    SectionFilterMode.STRICT: "İki ucu da kutuda olanlar çizilir.",
                    SectionFilterMode.CLIP: "Kesişenler kırpılır, dışı soluk.",
                }[mode])
        imgui.separator()
        b = self.bounds
        if b is None:
            if imgui.button("Sınır oluştur"):
                self.bounds = PlaneBounds()
            imgui.pop_item_width()
            return
        if self.bounds_locked:
            imgui.text_disabled("Salt okunur (kaynak tarafından belirleniyor).")
            imgui.begin_disabled()
        for attr, lbl in (("u_min", "u min"), ("u_max", "u max"), ("v_min", "v min"),
                        ("v_max", "v max"), ("d_minus", "derinlik −"), ("d_plus", "derinlik +")):
            ch, v = imgui.input_float(f"{lbl}##b_{attr}", float(getattr(b, attr)), 0.0, 0.0, "%.3f")
            if ch:
                setattr(b, attr, float(v))
        if imgui.button("u,v sınırsız"):
            b.u_min, b.u_max, b.v_min, b.v_max = -INF, INF, -INF, INF
        imgui.same_line()
        if imgui.button("Derinlik sınırsız"):
            b.d_minus = b.d_plus = INF
        if self.bounds_locked:
            imgui.end_disabled()
        imgui.pop_item_width()

    def _resolve_source_plane(self, proj):
        if not self.source_plane:
            return None
        sc = proj.section_cuts.get(self.source_plane) if hasattr(proj, "section_cuts") else None
        if sc is None:
            return None
        return self._section_cut_to_plane(sc, proj)

    def _section_cut_to_plane(self, sc, proj):
        from domain.plane import Plane
        quad = getattr(sc, "quad", None)
        pts = getattr(quad, "points", None) if quad is not None else None
        if not pts or len(pts) < 3:
            return None
        plane = Plane.from_3_points(pts[0], pts[1], pts[2])
        us = []
        vs = []
        for p in pts:
            u, v = plane.to_2d(p)
            us.append(u)
            vs.append(v)
        plane.set_bounds(min(us), max(us), min(vs), max(vs))
        return plane

    def _segments_from_plane(self, plane, proj):
        ids, A, B = [], [], []
        math_model = getattr(proj, "math_model", None)
        if math_model is not None and getattr(plane, "auto_assoc", False):
            refresh_polygon_assoc(plane, math_model)
        assoc = plane.associated.get("frame", set()) if hasattr(plane, "associated") else set()
        if math_model is not None and assoc:
            for uid in assoc:
                fr = math_model.frames.get(int(uid))
                if fr is None:
                    continue
                ids.append(int(uid))
                A.append(np.asarray(fr.node_i.coords, float))
                B.append(np.asarray(fr.node_j.coords, float))
        return ids, np.asarray(A, float) if A else np.zeros((0, 3)), \
            np.asarray(B, float) if B else np.zeros((0, 3))
