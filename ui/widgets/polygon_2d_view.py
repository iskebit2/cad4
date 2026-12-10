# ui/widgets/polygon_2d_view.py
from __future__ import annotations
import math
from dataclasses import dataclass, replace
from types import SimpleNamespace
import numpy as np
from imgui_bundle import imgui
import app.commands as cmd
from data.enums import DistType
from domain.element import Polygon
from tools.area_to_frame import AreaToFrame
from ui.inspector.polygon.assign_load_tab import AssignLoadTab
from ui.inspector.polygon.frame_transfer_tab import FrameTransferTab
from ui.inspector.polygon.load_manager_tab import LoadManagerTab
from ui.inspector.polygon.wind_zones_tab import WindZonesTab
try:  # ikon fontu varsa kullan, yoksa kısa metin
    from assets.themes import ICONS
except Exception:  # pragma: no cover
    ICONS = {}
V2 = imgui.ImVec2
def _c(r: int, g: int, b: int, a: int = 255) -> int:
    return (a << 24) | (b << 16) | (g << 8) | r
BAR = 24
DRAWER_W = 380
HIT_PX = 7.0
COL_BG = _c(24, 26, 30)
COL_GRID = _c(40, 43, 48)
COL_BAR = _c(32, 35, 40, 240)
COL_POLY_FILL = _c(160, 120, 200, 45)
COL_POLY_EDGE = _c(210, 190, 235)
COL_CTX = _c(110, 115, 125)
COL_ASSOC = _c(80, 220, 120)
COL_EXCL = _c(235, 90, 90)
COL_SEL = _c(90, 200, 255, 200)
COL_HOVER = _c(255, 220, 100)
COL_AX_U = _c(220, 80, 80)
COL_AX_V = _c(80, 200, 90)
COL_TEXT = _c(220, 220, 225)
COL_RUBBER_F = _c(90, 200, 255, 40)
COL_RUBBER = _c(90, 200, 255, 220)
ZONE_COLS = [
    (230, 90, 90), (240, 170, 60), (240, 230, 80), (110, 210, 110),
    (80, 190, 230), (130, 120, 240), (220, 110, 220),
]
DIST_ITEMS = (
    (DistType.TWO_WAY, "Two way"),
    (DistType.ONE_WAY_U1, "One way (U1)"),
    (DistType.ONE_WAY_U2, "One way (U2)"),
)
def _ic(key: str, fallback: str) -> str:
    try:
        return ICONS.get(key, fallback)
    except Exception:
        return fallback
@dataclass
class _Draft:
    associated: set
    excluded: set
    depth: float
    angle: float
    ignore_bounds: bool
    dir_filter: bool
    dist_type: object
    @classmethod
    def from_polygon(cls, p: Polygon) -> "_Draft":
        return cls(
            associated=set(p.associated),
            excluded=set(p.excluded),
            depth=float(p.assoc_depth),
            angle=float(p.assoc_angle_tol_deg),
            ignore_bounds=bool(p.assoc_ignore_bounds),
            dir_filter=bool(p.assoc_direction_filter),
            dist_type=p.dist_type,
        )
    def copy(self) -> "_Draft":
        return replace(self, associated=set(self.associated), excluded=set(self.excluded))
    
class Polygon2DView:
    title = "Polygon 2D"
    def __init__(self, polygon: Polygon, app=None, project=None, title: str | None = None):
        self.polygon = polygon
        self.app = app
        self._project = project
        if title:
            self.title = title
        self.visible = True
        self.zoom = 1.0
        self.pan = np.zeros(2)
        self.rot_steps = 0          # 90° adımlar, sadece görüntü
        self.flip = False           # düzlemin arka yüzünden bak
        self.show_grid = True
        self.show_all = False       # bandın dışındaki tüm frame'ler
        self.show_zones = True
        self.live = False           # parametre değişince otomatik assoc
        self._need_fit = True
        self._center = np.zeros(2)
        self.base = _Draft.from_polygon(polygon)
        self.draft = self.base.copy()
        self.sel: set[int] = set()
        self.hover: int | None = None
        self._press: np.ndarray | None = None
        self._press_space = False
        self._rubber_end: np.ndarray | None = None
        self.drawer: str | None = None
        self._assign_tab = AssignLoadTab()
        self._load_tab = LoadManagerTab()
        self._wind_tab = WindZonesTab()
        self._transfer_tab = FrameTransferTab()
        self._service: AreaToFrame | None = None
        self._service_proj = None
        self._cache_key = None
        self._ids = np.zeros(0, int)
        self._a2 = np.zeros((0, 2))
        self._b2 = np.zeros((0, 2))
        self._da = np.zeros(0)
        self._db = np.zeros(0)
        self._sa = np.zeros((0, 2))
        self._sb = np.zeros((0, 2))
        self._vis = np.zeros(0, bool)
        self._poly_uv = np.zeros((0, 2))
        self._origin = np.zeros(3)
        self._U = np.array([1.0, 0, 0])
        self._Vv = np.array([0, 1.0, 0])
        self._N = np.array([0, 0, 1.0])
        self._status = ""
        self._mask = np.zeros(0, bool)
        self._mask_key = None
        # Kamera (düzlem-uv uzayında)
        self.cam_target = None      # dünya (3,) — fit()'te polygon merkezine set
        self.cam_yaw = 0.0      # rad, U-V düzlemi etrafında
        self.cam_pitch = 0.0    # rad, W (normal) etrafında eğim
        self.cam_dist = 1.0     # sadece perspektifte anlamlı; ortho'da ölçek olarak
        self.perspective = False
        self.fov_deg = 45.0

        pts = self.polygon.points
        P = np.array([[p.x, p.y, p.z] for p in pts], float)
        self._poly_world = P

        self._A_world = np.zeros((0, 3))
        self._B_world = np.zeros((0, 3))

    @property
    def project(self):
        return self._project or getattr(self.app, "current_project", None)
    
    def _mm(self):
        pr = self.project
        return getattr(pr, "math_model", None) if pr else None
    
    def _svc(self) -> AreaToFrame | None:
        pr = self.project
        if pr is None:
            return None
        if self._service is None or self._service_proj is not pr:
            self._service = AreaToFrame(pr)
            self._service_proj = pr
        return self._service
    
    @property
    def dirty(self) -> bool:
        return self.draft != self.base

    def _cam_basis(self):
        """Dünya uzayında kamera eksenleri (right, up, forward)."""
        # Başlangıç: polygon normali = forward (kameradan sahneye)
        # Yaw/pitch uygula
        n = self._N.copy()
        u0 = self._U.copy()
        v0 = self._Vv.copy()
        cy, sy = math.cos(self.cam_yaw), math.sin(self.cam_yaw)
        cp, sp = math.cos(self.cam_pitch), math.sin(self.cam_pitch)
        # Yaw: N etrafında dön (u0, v0 döner)
        u1 = cy * u0 + sy * v0
        v1 = -sy * u0 + cy * v0
        # Pitch: U etrafında dön (v1, n döner)
        v2 = cp * v1 + sp * n
        n2 = -sp * v1 + cp * n
        return u1, v2, -n2   # right, up, forward (kameradan dışarı = -N yönü... işareti ayarla)

    def _world_to_scr(self, P: np.ndarray) -> np.ndarray:
        """Dünya (N,3) → ekran (N,2). Ortho veya persp."""
        P = np.atleast_2d(P)
        R, up, fwd = self._cam_basis()          # dünya vektörleri
        # Kamera eksenleri: X=right, Y=up, Z=-forward (OpenGL gibi, -Z ileri)
        X = R
        Y = up
        Z = -fwd
        d = P - self._cam_target
        cam = np.column_stack([d @ X, d @ Y, d @ Z])   # (N, 3) kamera uzayı

        if self.perspective:
            # kamera, +Z yönünde cam_dist uzakta; cam uzayında z negatifse önde
            z = cam[:, 2] + self.cam_dist
            z = np.where(np.abs(z) < 1e-9, 1e-9, z)
            f = self.zoom * self.cam_dist
            s = np.column_stack([cam[:, 0] / z * f, -cam[:, 1] / z * f])
        else:
            s = np.column_stack([cam[:, 0] * self.zoom, -cam[:, 1] * self.zoom])
        return s + self._center

    def _build_basis(self) -> None:
        pts = self.polygon.points
        P = np.array([[p.x, p.y, p.z] for p in pts], float)
        self._poly_world = P   # (N,3) dünya
        nv = Polygon.calculate_normal(pts)
        n = np.array([nv.x, nv.y, nv.z], float)
        if self.flip:
            n = -n
        if abs(n[2]) < 0.9:
            v = np.array([0, 0, 1.0]) - n * n[2]
            v /= max(np.linalg.norm(v), 1e-12)
            u = np.cross(v, n)
        else:
            u = np.array([1.0, 0, 0]) - n * n[0]
            u /= max(np.linalg.norm(u), 1e-12)
            v = np.cross(n, u)
        self._origin = P.mean(axis=0)
        self._U, self._Vv, self._N = u, v, n
        self._poly_uv = self._uv(P)

    def _vis_mask_cached(self) -> np.ndarray:
        d = self.draft
        key = (frozenset(d.associated), frozenset(d.excluded), self.show_all)
        if key != self._mask_key:
            self._mask = self._visible_mask()
            self._mask_key = key
        return self._mask

    def _uv(self, P: np.ndarray) -> np.ndarray:
        d = np.atleast_2d(P) - self._origin
        return np.stack([d @ self._U, d @ self._Vv], axis=1)
    
    def _depth(self, P: np.ndarray) -> np.ndarray:
        return (np.atleast_2d(P) - self._origin) @ self._N
    
    def _ensure_cache(self) -> None:
        mm = self._mm()
        pts = self.polygon.points
        key = (
            getattr(mm, "geometry_version", None) if mm else None,
            len(mm.frames) if mm else 0,
            self.flip,
            tuple((round(p.x, 6), round(p.y, 6), round(p.z, 6)) for p in pts),
        )
        if key == self._cache_key:
            return
        self._cache_key = key
        self._build_basis()
        ids, A, B = [], [], []
        if mm:
            for uid, fr in mm.frames.items():
                ni, nj = fr.node_i, fr.node_j
                if ni is None or nj is None:
                    continue
                ids.append(int(uid))
                A.append((ni.x, ni.y, ni.z))
                B.append((nj.x, nj.y, nj.z))
        if ids:
            A = np.array(A, float)
            B = np.array(B, float)
            self._ids = np.array(ids, int)
            # Dünya koordinatları (çizim)
            self._A_world = A
            self._B_world = B
            # Düzlem-uv (sadece görünürlük filtresi için)
            self._a2, self._b2 = self._uv(A), self._uv(B)
            self._da, self._db = self._depth(A), self._depth(B)
        else:
            self._ids = np.zeros(0, int)
            self._A_world = self._B_world = np.zeros((0, 3))
            self._a2 = self._b2 = np.zeros((0, 2))
            self._da = self._db = np.zeros(0)
    
    def invalidate(self) -> None:
        """Projedeki frame/nokta geometrisi değiştiyse çağırın."""
        self._cache_key = None
    
    def _R(self) -> np.ndarray:
        a = math.radians(90.0 * self.rot_steps)
        c, s = round(math.cos(a)), round(math.sin(a))
        return np.array([[c, -s], [s, c]], float)
    
    def _to_scr(self, uv: np.ndarray) -> np.ndarray:
        # Geriye dönük uyumluluk: uv'yi (u,v,0) düzlem koordinatı kabul et
        uv = np.atleast_2d(uv)
        P = (self._origin
            + uv[:, :1] * self._U
            + uv[:, 1:2] * self._Vv)
        return self._world_to_scr(P)

    def _to_scr_with_z(self, uv):
        uv = np.atleast_2d(uv)
        r2 = uv @ self._R().T
        r3 = np.column_stack([r2, np.zeros(len(r2))]) @ self._cam_R().T
        return self._to_scr(uv), r3[:, 2]   # ekran + derinlik

    def _from_scr(self, s):
        s = np.asarray(s)
        r = s - self.pan - self._center
        r = np.array([r[0] / self.zoom, -r[1] / self.zoom])   # kamera XY
        R, up, fwd = self._cam_basis()
        X, Y, Z = R, up, -fwd
        # kamera uzayında (r[0], r[1], 0) → dünya
        return self._cam_target + r[0] * X + r[1] * Y

    def _cam_R(self):
        cy, sy = math.cos(self.cam_yaw), math.sin(self.cam_yaw)
        cp, sp = math.cos(self.cam_pitch), math.sin(self.cam_pitch)
        # Yaw (Z etrafında), Pitch (X etrafında) — dünya eksenleri
        return np.array([
            [cy, -sy*cp,  sy*sp],
            [sy,  cy*cp, -cy*sp],
            [0,   sp,     cp],
        ])

    def fit(self, w, h):
        if len(self._poly_world) == 0:
            return
        self._cam_target = self._poly_world.mean(axis=0)
        # Kamera eksenlerinde ekstremleri bul
        R, up, fwd = self._cam_basis()
        X, Y, Z = R, up, -fwd
        d = self._poly_world - self._cam_target
        cam = np.column_stack([d @ X, d @ Y, d @ Z])
        lo, hi = cam[:, :2].min(axis=0), cam[:, :2].max(axis=0)
        bw, bh = max(hi[0] - lo[0], 1e-6), max(hi[1] - lo[1], 1e-6)
        aw = max(w - 2*BAR - (DRAWER_W if self.drawer else 0), 100)
        ah = max(h - 2*BAR, 100)
        self.zoom = float(np.clip(0.85 * min(aw / bw, ah / bh), 1e-6, 1e6))
        
        # pan artık dünya uzayında değil; ekran uzayında offset olarak tut
        self.pan = np.zeros(2)
        if self.perspective:
            self.cam_dist = float(np.linalg.norm(self._poly_world.max(0) - self._poly_world.min(0))) * 2.0
    
    def _zoom_at(self, wheel, m):
        f = 1.15 if wheel > 0 else 1/1.15
        # pan'ı m etrafında ölçekle (ekran uzayında)
        self.pan = m + (self.pan - m) * f   # basit; ya da
        self.zoom = float(np.clip(self.zoom * f, 1e-6, 1e6))
    
    def auto_assoc(self) -> None:
        mm, p, d = self._mm(), self.polygon, self.draft
        if mm is None:
            return
        saved = (p.assoc_depth, p.assoc_angle_tol_deg, p.assoc_ignore_bounds,
                 p.assoc_direction_filter, p.dist_type)
        try:
            p.assoc_depth = d.depth
            p.assoc_angle_tol_deg = d.angle
            p.assoc_ignore_bounds = d.ignore_bounds
            p.assoc_direction_filter = d.dir_filter
            p.dist_type = d.dist_type
            res = p.refresh_assoc(mm, force=True, write=False,
                                  excluded_override=set(d.excluded))
        finally:
            (p.assoc_depth, p.assoc_angle_tol_deg, p.assoc_ignore_bounds,
             p.assoc_direction_filter, p.dist_type) = saved
        d.associated = set(int(i) for i in res)
    
    def remove_selected(self) -> None:
        d = self.draft
        for uid in list(self.sel):
            if uid in d.associated:
                d.associated.discard(uid)
                d.excluded.add(uid)
    
    def add_selected(self) -> None:
        d = self.draft
        for uid in self.sel:
            d.associated.add(uid)
            d.excluded.discard(uid)
    
    def clear_assoc(self) -> None:
        self.draft.associated.clear()
    
    def reset(self) -> None:
        self.draft = self.base.copy()
        self.sel.clear()
        self._status = ""

    def cancel(self) -> None:
        self.reset()
        self._status = ""
        self.visible = False
    
    def apply(self) -> None:
        if self.app is None:
            self._status = "app verilmedi: Apply devre dışı"
            return
        d, p = self.draft, self.polygon
        pid = int(p.unique_id)
        p.assoc_depth = d.depth
        p.assoc_angle_tol_deg = d.angle
        p.assoc_ignore_bounds = d.ignore_bounds
        p.assoc_direction_filter = d.dir_filter
        if d.dist_type != p.dist_type:
            self.app.put_command(cmd.SetPolygonDistType([pid], d.dist_type))
        self.app.put_command(cmd.ApplyPolygonAssoc(
            polygon_id=pid, associated=set(d.associated), excluded=set(d.excluded)))
        self.base = d.copy()
        self._status = "Uygulandı"
    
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
    
    def _draw_body(self) -> None:
        p0 = imgui.get_cursor_screen_pos()
        sz = imgui.get_content_region_avail()
        x0, y0, w, h = p0.x, p0.y, max(sz.x, 200.0), max(sz.y, 150.0)
        self._center = np.array([x0 + w / 2, y0 + h / 2])
        self._ensure_cache()
        if self._need_fit:
            self.fit(w, h)
            self._need_fit = False
        io = imgui.get_io()
        m = np.array([io.mouse_pos.x, io.mouse_pos.y])

        blockers = self._blockers(x0, y0, w, h)
        free = (imgui.is_window_hovered()
                and x0 <= m[0] <= x0 + w and y0 <= m[1] <= y0 + h
                and not any(self._in(r, m) for r in blockers))
        
        dl = imgui.get_window_draw_list()
        dl.push_clip_rect(V2(x0, y0), V2(x0 + w, y0 + h), True)
        dl.add_rect_filled(V2(x0, y0), V2(x0 + w, y0 + h), COL_BG)
        self._sa = self._world_to_scr(self._A_world)
        self._sb = self._world_to_scr(self._B_world)
        self._vis = self._vis_mask_cached()
        
        if self.show_grid:
            self._draw_grid(dl, x0, y0, w, h)
        self._draw_polygon(dl)
        if self.show_zones or self.drawer == "wind":
            self._draw_zones(dl)
        self._draw_frames(dl)
        self.hover = self._hit_frame(m) if free else None
        self._handle_input(dl, m, free, io)
        if self.hover is not None:
            self._frame_tooltip(self.hover)
        dl.pop_clip_rect()

        self._draw_chrome(dl, x0, y0, w, h, blockers)
    
    def _blockers(self, x0, y0, w, h):
        r = [
            (x0, y0, w, BAR),
            (x0, y0 + BAR, BAR, h - 2 * BAR),
            (x0 + w - BAR, y0 + BAR, BAR, h - 2 * BAR),
            (x0, y0 + h - BAR, w, BAR),
        ]
        if self.drawer:
            r.append((x0 + w - BAR - DRAWER_W, y0 + BAR, DRAWER_W, h - 2 * BAR))
        return r
    
    @staticmethod
    def _in(r, m) -> bool:
        return r[0] <= m[0] <= r[0] + r[2] and r[1] <= m[1] <= r[1] + r[3]
    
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
        n = 0
        x = math.ceil(xmin / step) * step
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
        u_dir = self._to_scr(np.array([1.0, 0]))[0] - o
        v_dir = self._to_scr(np.array([0, 1.0]))[0] - o
        u_dir, v_dir = u_dir / max(np.linalg.norm(u_dir), 1e-9), v_dir / max(np.linalg.norm(v_dir), 1e-9)
        dl.add_line(V2(*o), V2(*(o + u_dir * L)), COL_AX_U, 2.0)
        dl.add_line(V2(*o), V2(*(o + v_dir * L)), COL_AX_V, 2.0)
        dl.add_text(V2(*(o + u_dir * (L + 4))), COL_AX_U, "u")
        dl.add_text(V2(*(o + v_dir * (L + 4))), COL_AX_V, "v")
    
    def _draw_polygon(self, dl) -> None:
        if len(self._poly_uv) < 2:
            return
        s = self._world_to_scr(self._poly_world)
        pts = [V2(float(a), float(b)) for a, b in s]
        if len(pts) >= 3:
            try:
                dl.add_concave_poly_filled(pts, COL_POLY_FILL)
            except Exception:
                for i in range(1, len(pts) - 1):
                    dl.add_triangle_filled(pts[0], pts[i], pts[i + 1], COL_POLY_FILL)
        n = len(pts)
        for i in range(n):
            dl.add_line(pts[i], pts[(i + 1) % n], COL_POLY_EDGE, 2.0)
        for i, pt in enumerate(self.polygon.points):
            dl.add_circle_filled(pts[i], 3.5, COL_POLY_EDGE)
            lbl = getattr(pt, "label", "")
            if lbl:
                dl.add_text(V2(pts[i].x + 5, pts[i].y - 14), _c(170, 160, 190), str(lbl))
    
    def _detect_polygon_surface(self, zones) -> str | None:
        """Polygon düzlemine en çok zone düşen surface etiketini bul."""
        from collections import Counter
        cnt = Counter()
        for z in zones:
            outline = self._zone_outline(z)
            if outline is None:
                continue
            if self._zone_on_polygon_plane(outline):
                s = z.get("surface") if isinstance(z, dict) else getattr(z, "surface", None)
                if s:
                    cnt[s] += 1
        return cnt.most_common(1)[0][0] if cnt else None

    def _zone_outline(self, z) -> np.ndarray | None:
        def _arr_from(value):
            if value is None:
                return None
            if isinstance(value, dict) and "__ndarray__" in value:
                try:
                    arr = np.asarray(value["__ndarray__"], float)
                except Exception:
                    return None
                return arr if (arr.ndim == 2 and arr.shape[1] == 3 and len(arr) >= 3) else None
            try:
                pts = []
                for q in value:
                    if hasattr(q, "x"):
                        pts.append((float(q.x), float(q.y), float(getattr(q, "z", 0.0))))
                    else:
                        t = tuple(q)
                        if len(t) >= 3:
                            pts.append((float(t[0]), float(t[1]), float(t[2])))
                arr = np.asarray(pts, float)
                return arr if (arr.ndim == 2 and arr.shape[1] == 3 and len(arr) >= 3) else None
            except Exception:
                return None

        keys = ("coords", "points", "nodes", "pts", "vertices", "outline", "poly")
        if isinstance(z, dict):
            for k in keys:
                if k in z:
                    arr = _arr_from(z[k])
                    if arr is not None:
                        return arr
            return None
        for k in keys:
            v = getattr(z, k, None)
            if v is not None:
                arr = _arr_from(v)
                if arr is not None:
                    return arr
        return None
    
    def _draw_zones(self, dl) -> None:
        proj = self.project
        loads = getattr(proj, "loads", None) if proj else None
        if loads is None:
            return
        wd = getattr(loads, "wind_zones", None) or {}
        if not wd:
            if self.drawer == "wind":
                self._status = "Rüzgar zone verisi yok (proj.loads.wind_zones boş)"
            return

        key = self.polygon.show_zones_direction
        if key not in wd:
            key = next(iter(wd))
        zones = wd.get(key) or []

        # Polygon'un surface etiketi
        poly_surface = (getattr(self.polygon, "surface", None)
                or getattr(self.polygon, "label", None)
                or self._detect_polygon_surface(zones) or "")

        # Cpe eşlemesi (wind_results'tan sadece cpe değerleri için)
        wr = (getattr(loads, "wind_results", None) or {}).get(key)
        cpe_map = {}
        if wr is not None:
            for zc in getattr(wr, "zones_cpe1", []) or []:
                cpe_map[(zc.get("surface"), zc.get("label"))] = (
                    zc.get("cpe1"), zc.get("cpe10"))

        drawn, skipped_surface, skipped_plane, skipped_parse = 0, 0, 0, 0
        for i, z in enumerate(zones):
            outline = self._zone_outline(z)
            if outline is None:
                skipped_parse += 1
                continue

            z_surface = z.get("surface") if isinstance(z, dict) else getattr(z, "surface", None)

            # --- Surface filtresi ---
            if poly_surface and z_surface and z_surface != poly_surface:
                skipped_surface += 1
                continue

            # --- Düzlem filtresi: zone normali polygon normaline paralel mi? ---
            if not self._zone_on_polygon_plane(outline):
                skipped_plane += 1
                continue

            s = self._to_scr(self._uv(outline))
            col = ZONE_COLS[drawn % len(ZONE_COLS)]
            pts = [V2(float(a), float(b)) for a, b in s]
            try:
                dl.add_concave_poly_filled(pts, _c(*col, 55))
            except Exception:
                for k in range(1, len(pts) - 1):
                    dl.add_triangle_filled(pts[0], pts[k], pts[k + 1], _c(*col, 55))
            for k in range(len(pts)):
                dl.add_line(pts[k], pts[(k + 1) % len(pts)], _c(*col, 220), 1.5)

            cen = s.mean(axis=0)
            label = z.get("label", "") if isinstance(z, dict) else getattr(z, "label", "")
            cpe1, cpe10 = cpe_map.get((z_surface, label), (None, None))
            txt = f"{label}"
            if cpe1 is not None:
                try:
                    vals = [float(c) for c in (cpe1 if hasattr(cpe1, "__iter__") else (cpe1,))]
                    txt += "  " + "/".join(f"{c:+.2f}" for c in vals)
                except Exception:
                    pass
            dl.add_text(V2(float(cen[0]) - 20, float(cen[1]) - 7), _c(*col), txt)
            drawn += 1

        if self.drawer == "wind":
            self._status = (f"Yön {key}: {drawn} çizildi | surface dışı {skipped_surface} "
                            f"| düzlem dışı {skipped_plane} | parse {skipped_parse} "
                            f"| toplam {len(zones)}")

    def _zone_on_polygon_plane(self, outline: np.ndarray, tol: float = 0.95) -> bool:
        """Zone düzlemi polygon düzlemine paralel mi?"""
        if len(outline) < 3:
            return False
        a = outline[0]
        best_n, best_len = None, 0.0
        for k in range(1, len(outline) - 1):
            nz = np.cross(outline[k] - a, outline[k + 1] - a)
            nn = float(np.linalg.norm(nz))
            if nn > best_len:
                best_n, best_len = nz, nn
        if best_n is None or best_len < 1e-12:
            return False
        nz = best_n / best_len
        return abs(float(nz @ self._N)) > tol

    def _visible_mask(self) -> np.ndarray:
        n = len(self._ids)
        if n == 0:
            return np.zeros(0, bool)
        d = self.draft
        keep = d.associated | d.excluded
        mark = np.isin(self._ids, list(keep)) if keep else np.zeros(n, bool)
        if self.show_all:
            return np.ones(n, bool)
        ctx_d = max(d.depth * 3.0, 1.0)
        near = (np.minimum(np.abs(self._da), np.abs(self._db)) <= ctx_d) | (self._da * self._db <= 0)
        lo, hi = self._poly_uv.min(axis=0), self._poly_uv.max(axis=0)
        mg = 0.2 * max(hi[0] - lo[0], hi[1] - lo[1], 1e-6)
        inb = ((np.maximum(self._a2[:, 0], self._b2[:, 0]) >= lo[0] - mg)
               & (np.minimum(self._a2[:, 0], self._b2[:, 0]) <= hi[0] + mg)
               & (np.maximum(self._a2[:, 1], self._b2[:, 1]) >= lo[1] - mg)
               & (np.minimum(self._a2[:, 1], self._b2[:, 1]) <= hi[1] + mg))
        return (near & inb) | mark
    
    def _draw_frames(self, dl) -> None:
        self._sa = self._world_to_scr(self._A_world)   # (N,2) ekran
        self._sb = self._world_to_scr(self._B_world)

        d = self.draft
        idx = np.nonzero(self._vis)[0]
        if idx.size > 4000:
            idx = idx[:4000]
        if idx.size:
            assoc_mask = np.isin(self._ids[idx], list(d.associated))
            order = idx[np.argsort(assoc_mask, kind="stable")]
        else:
            order = idx

        for i in order:
            uid = int(self._ids[i])
            a, b = self._sa[i], self._sb[i]
            if not (np.isfinite(a).all() and np.isfinite(b).all()):
                continue
            if uid in d.associated:
                col, th = COL_ASSOC, 2.5
            elif uid in d.excluded:
                col, th = COL_EXCL, 2.0
            else:
                col, th = COL_CTX, 1.0
            pa, pb = V2(float(a[0]), float(a[1])), V2(float(b[0]), float(b[1]))
            short = float(np.hypot(*(b - a))) < 4.0
            if uid in self.sel:
                if short:
                    dl.add_circle_filled(pa, 7, COL_SEL)
                else:
                    dl.add_line(pa, pb, COL_SEL, th + 5)
            if uid == self.hover:
                col = COL_HOVER
            if short:   # düzleme dik frame (ör. duvardaki kolon) -> nokta
                dl.add_circle_filled(pa, 3.5 if th > 1 else 2.5, col)
            else:
                dl.add_line(pa, pb, col, th)
    
    def _hit_frame(self, m: np.ndarray) -> int | None:
        idx = np.nonzero(self._vis)[0]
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
            dx, dy = io.mouse_delta.x, io.mouse_delta.y
            self.pan = self.pan + np.array([dx, -dy]) / self.zoom

        if free and (io.key_shift and imgui.is_mouse_dragging(imgui.MouseButton_.middle, 0)):
            self.cam_yaw += io.mouse_delta.x * 0.01
            self.cam_pitch = float(np.clip(self.cam_pitch + io.mouse_delta.y * 0.01,
                                        math.radians(-89), math.radians(89)))
            
        if free and imgui.is_mouse_clicked(imgui.MouseButton_.left) and not space:
            self._press = m.copy()
            self._rubber_end = m.copy()
        if self._press is not None:
            self._rubber_end = m.copy()
            if imgui.is_mouse_down(imgui.MouseButton_.left):
                if np.abs(self._rubber_end - self._press).max() > 4:
                    x0, y0 = np.minimum(self._press, m)
                    x1, y1 = np.maximum(self._press, m)
                    dl.add_rect_filled(V2(x0, y0), V2(x1, y1), COL_RUBBER_F)
                    dl.add_rect(V2(x0, y0), V2(x1, y1), COL_RUBBER)
            else:
                self._finish_press(m, io)
                self._press = None
        if imgui.is_window_focused() and not io.want_text_input:
            if imgui.is_key_pressed(imgui.Key.delete):
                self.remove_selected()
            if imgui.is_key_pressed(imgui.Key.escape):
                self.sel.clear()
            if imgui.is_key_pressed(imgui.Key.f):
                self._need_fit = True
    
    def _finish_press(self, m, io) -> None:
        start = self._press
        if np.abs(m - start).max() <= 4:                      # tık
            uid = self._hit_frame(start)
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
        lo, hi = np.minimum(start, m), np.maximum(start, m)   # rubber-band
        idx = np.nonzero(self._vis)[0]
        mid = (self._sa[idx] + self._sb[idx]) * 0.5
        inside = lambda P: ((P >= lo) & (P <= hi)).all(axis=1)
        hit = inside(self._sa[idx]) | inside(self._sb[idx]) | inside(mid)
        ids = {int(self._ids[i]) for i in idx[hit]}
        if io.key_ctrl:
            self.sel ^= ids
        elif io.key_shift:
            self.sel |= ids
        else:
            self.sel = ids
    
    def _frame_tooltip(self, uid: int) -> None:
        mm = self._mm()
        fr = mm.frames.get(uid) if mm else None
        d = self.draft
        state = "assoc" if uid in d.associated else ("hariç" if uid in d.excluded else "—")
        k = np.nonzero(self._ids == uid)[0]
        dep = ""
        if k.size:
            da, db = self._da[k[0]], self._db[k[0]]
            dep = f"\nderinlik: {min(da, db):.1f} .. {max(da, db):.1f}"
        imgui.set_tooltip(f"{getattr(fr, 'label', '') or 'Frame'} (id={uid})\ndurum: {state}{dep}")
    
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
    
    def _draw_chrome(self, dl, x0, y0, w, h, blockers) -> None:
        for r in blockers[:4]:
            dl.add_rect_filled(V2(r[0], r[1]), V2(r[0] + r[2], r[1] + r[3]), COL_BAR)
        imgui.push_style_var(imgui.StyleVar_.frame_padding, V2(3, 2))
        imgui.push_style_var(imgui.StyleVar_.item_spacing, V2(3, 2))
        self._top_bar(x0, y0, w)
        self._left_bar(x0, y0, h)
        self._right_bar(x0, y0, w, h)
        self._bottom_bar(x0, y0, w, h)
        imgui.pop_style_var(2)
        if self.drawer:
            self._draw_drawer(x0, y0, w, h)
    
    def _top_bar(self, x0, y0, w) -> None:
        d = self.draft
        imgui.set_cursor_screen_pos(V2(x0 + 3, y0 + 2))
        if self._btn(_ic("auto", "Auto"), "Otomatik assoc (derinlik/açı/dağıtım ile)", w=40):
            self.auto_assoc()
        imgui.same_line()
        if self._btn(_ic("remove", "Çıkar"), "Seçili frame'leri assoc'tan çıkar (hariç listesine) [Del]",
                     enabled=bool(self.sel), w=44):
            self.remove_selected()
        imgui.same_line()
        if self._btn(_ic("add", "Ekle"), "Seçili frame'leri assoc'a ekle (hariçten de düşer)",
                     enabled=bool(self.sel), w=40):
            self.add_selected()
        imgui.same_line()
        if self._btn(_ic("clear", "Temizle"), "Tüm assoc'u temizle", w=54):
            self.clear_assoc()
        changed = False
        imgui.same_line(0, 12)
        imgui.align_text_to_frame_padding()
        imgui.text_disabled("Derinlik")
        imgui.same_line()
        imgui.set_next_item_width(64)
        ch, v = imgui.input_float("##p2d_depth", d.depth, 0.0, 0.0, "%.1f")
        if ch:
            d.depth, changed = max(0.0, float(v)), True
        imgui.same_line()
        imgui.text_disabled("Açı°")
        imgui.same_line()
        imgui.set_next_item_width(48)
        ch, v = imgui.input_float("##p2d_ang", d.angle, 0.0, 0.0, "%.1f")
        if ch:
            d.angle, changed = max(0.0, float(v)), True
        imgui.same_line()
        cur = next((i for i, (dt, _) in enumerate(DIST_ITEMS) if dt == d.dist_type), 0)
        imgui.set_next_item_width(100)
        ch, i = imgui.combo("##p2d_dist", cur, [lbl for _, lbl in DIST_ITEMS])
        if ch:
            d.dist_type, changed = DIST_ITEMS[i][0], True
        imgui.same_line()
        ch, v = imgui.checkbox("Sınır dışı##p2d_ib", d.ignore_bounds)
        if ch:
            d.ignore_bounds, changed = bool(v), True
        if imgui.is_item_hovered():
            imgui.set_tooltip("Polygon sınırlarının dışındaki frame'leri de dahil et (sadece derinlik bandı)")
        imgui.same_line()
        ch, v = imgui.checkbox("Yön##p2d_df", d.dir_filter)
        if ch:
            d.dir_filter, changed = bool(v), True
        if imgui.is_item_hovered():
            imgui.set_tooltip("Dağıtım yönü filtresi (Two way'de etkisiz)")
        imgui.same_line()
        _, self.live = imgui.checkbox("Canlı##p2d_live", self.live)
        if imgui.is_item_hovered():
            imgui.set_tooltip("Parametre değişince otomatik assoc çalıştır")
        if changed and self.live:
            self.auto_assoc()
    
    def _left_bar(self, x0, y0, h) -> None:
        imgui.set_cursor_screen_pos(V2(x0 + 1, y0 + BAR + 2))
        items = [
                    ("Fit", "Sığdır [F]", False, "fit"),
                    ("<",   "90° sola", False, "rotl"),
                    (">",   "90° sağa", False, "rotr"),
                    ("3D",  "3B eğim (orbit)", self.cam_pitch != 0 or self.cam_yaw != 0, "3d"),
                    ("P",   "Perspektif/Ortografik", self.perspective, "persp"),
                    ("Fl",  "Arka yüz", self.flip, "flip"),
                    ("Gr",  "Grid", self.show_grid, "grid"),
                    ("All", "Tüm frame'ler", self.show_all, "all"),
                    ("Z",   "Rüzgar zone'ları", self.show_zones, "zones"),
                    ("R3",  "3B kamerayı sıfırla", False, "cam_reset"),
                    ("Rf",  "Geometriyi yenile", False, "refresh"),
                ]
        for lab, tip, act, key in items:
            if self._btn(lab, tip, active=act):
                if key == "fit":
                    self._need_fit = True
                elif key == "rotl":
                    self.rot_steps = (self.rot_steps + 1) % 4
                    self._need_fit = True
                elif key == "rotr":
                    self.rot_steps = (self.rot_steps - 1) % 4
                    self._need_fit = True
                elif key == "flip":
                    self.flip = not self.flip
                    self._need_fit = True
                elif key == "grid":
                    self.show_grid = not self.show_grid
                elif key == "all":
                    self.show_all = not self.show_all
                elif key == "zones":
                    self.show_zones = not self.show_zones
                elif key == "refresh":
                    self.invalidate()
                elif key == "3d":
                    if self.cam_pitch == 0 and self.cam_yaw == 0:
                        self.cam_pitch = math.radians(-35)
                        self.cam_yaw = math.radians(25)
                    else:
                        self.cam_pitch = self.cam_yaw = 0.0
                    self._need_fit = True
                elif key == "persp":
                    self.perspective = not self.perspective
                    self._need_fit = True
                elif key == "cam_reset":
                    self.cam_yaw = self.cam_pitch = 0.0
                    self._need_fit = True
            imgui.set_cursor_screen_pos(V2(x0 + 1, imgui.get_cursor_screen_pos().y))
    
    def _right_bar(self, x0, y0, w, h) -> None:
        imgui.set_cursor_screen_pos(V2(x0 + w - BAR + 1, y0 + BAR + 2))
        items = [("Yük", "Alan yükü ata / yönet", "load"),
                 ("Rzg", "Rüzgar zone'ları, Cpe / yük", "wind"),
                 ("Akt", "Frame yük aktarımı (tools/polygon_load_transfer)", "transfer")]
        for lab, tip, key in items:
            if self._btn(lab, tip, active=self.drawer == key):
                self.drawer = None if self.drawer == key else key
            imgui.set_cursor_screen_pos(V2(x0 + w - BAR + 1, imgui.get_cursor_screen_pos().y))

    def _bottom_bar(self, x0, y0, w, h) -> None:
        imgui.set_cursor_screen_pos(V2(x0 + 3, y0 + h - BAR + 2))
        if self._btn("Apply", "Projeye uygula", enabled=self.dirty and self.app is not None, w=56):
            self.apply()
        imgui.same_line()
        if self._btn("Reset", "Son uygulanan hale dön", enabled=self.dirty, w=50):
            self.reset()
        imgui.same_line()
        if self._btn("Cancel", "Değişiklikleri at ve kapat", w=56):
            self.cancel()
        d = self.draft
        imgui.same_line(0, 14)
        imgui.align_text_to_frame_padding()
        star = " *" if self.dirty else ""
        step = getattr(self, "_grid_step", 0.0)
        imgui.text_colored(
            imgui.ImVec4(0.55, 0.85, 1.0, 1.0),
            f"Assoc {len(d.associated)} | Hariç {len(d.excluded)} | Seçili {len(self.sel)}"
            f" | grid {step:g}{star}  {self._status}",
        )

    def _begin_child(self, name: str, size) -> bool:
        try:
            return imgui.begin_child(name, size, imgui.ChildFlags_.borders)
        except AttributeError:
            return imgui.begin_child(name, size, True)
        
    def _draw_drawer(self, x0, y0, w, h) -> None:
        dx = x0 + w - BAR - DRAWER_W
        imgui.set_cursor_screen_pos(V2(dx, y0 + BAR))
        imgui.push_style_var(imgui.StyleVar_.window_padding, V2(6, 4))
        vis = self._begin_child("##p2d_drawer", V2(DRAWER_W, h - 2 * BAR))
        if vis:
            self._drawer_content()
        imgui.end_child()
        imgui.pop_style_var()

    def _drawer_content(self) -> None:
        svc, pr = self._svc(), self.project
        if svc is None or pr is None:
            imgui.text_disabled("Proje yok (app= verilmedi).")
            return
        ctx = SimpleNamespace(app=self.app, project=pr)
        poly = self.polygon
        if self.drawer == "load":
            imgui.text_colored(imgui.ImVec4(0.55, 0.85, 1.0, 1.0), "Alan yükü ata (anında uygulanır)")
            self._assign_tab.draw(ctx, poly, svc)
            imgui.separator()
            imgui.text_colored(imgui.ImVec4(0.55, 0.85, 1.0, 1.0), "Atanmış yükler")
            self._load_tab.draw(ctx, poly, svc)
        elif self.drawer == "wind":
            self._wind_tab.draw(ctx, poly)
        elif self.drawer == "transfer":
            if self.dirty:
                imgui.text_colored(imgui.ImVec4(1.0, 0.75, 0.3, 1.0),
                                   "Taslakta uygulanmamış değişiklik var.")
                imgui.text_wrapped("Aktarım hesabı projedeki assoc'u kullanır. Önce Apply edin.")
                return
            self._transfer_tab.draw(ctx, poly, svc)
