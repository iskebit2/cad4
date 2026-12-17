# ui/widgets/polygon_2d_view.py
from __future__ import annotations
from utils.geometry_utils import calculate_normal
from utils.assoc_utils import refresh_polygon_assoc
import math
from dataclasses import dataclass, replace
from types import SimpleNamespace
import numpy as np
from imgui_bundle import imgui
import app.commands as cmd
from app.settings.categories import Category
from data.enums import DistType
from domain.element import Polygon
from tools.area_to_frame import AreaToFrame
from ui.base.panel_base import PanelBase
from ui.panels.polygon_assign_load import PolygonAssignLoadPanel as AssignLoadTab
from ui.panels.polygon_frame_transfer import PolygonFrameTransferPanel as FrameTransferTab
from ui.panels.polygon_load_manager import PolygonLoadManagerPanel as LoadManagerTab
from ui.panels.polygon_wind_zones import PolygonWindZonesPanel as WindZonesTab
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
    strict: bool
    dist_type: object

    @classmethod
    def from_polygon(cls, p: Polygon | None = None) -> "_Draft":
        return cls(
            associated=set(p.associated),
            excluded=set(p.excluded),
            depth=float(p.assoc_depth),
            angle=float(p.assoc_angle_tol_deg),
            ignore_bounds=bool(p.assoc_ignore_bounds),
            dir_filter=bool(p.assoc_direction_filter),
            strict=bool(getattr(p, "assoc_strict", True)),
            dist_type=p.dist_type,
        )
    def copy(self) -> "_Draft":
        return replace(self, associated=set(self.associated), excluded=set(self.excluded))
    
class Polygon2DView(PanelBase):
    title = "Polygon 2D"
    panel_name = "polygon_2d_view"
    category = Category.TOOLS
    context = ("polygon", "app")

    width = 760
    height = 740
    pos_first_use = (20.0, 20.0)
    drawer_width = 760
    bounds_drawer_width = 300

    def __init__(self, app=None, polygon: Polygon | None = None, project=None, title: str | None = None, **overrides):
        super().__init__(app=app, **overrides)
        self.polygon = polygon
        self.app = app
        self._project = project
        if title:
            self.title = title
        # self.visible = True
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
        self.sel: set[int] = set()
        self.hover: int | None = None
        self._press: np.ndarray | None = None
        self._press_space = False
        self._rubber_end: np.ndarray | None = None
        self.drawer: str | None = None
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
        self.show_loads = True
        self.load_pattern_filter: str = "ALL"   # "ALL" veya seçili pattern adı ("DEAD", "WIND", vb.)
        self.load_scale_px: float = 42.0        # Maksimum yükün piksel yüksekliği

    def initialize(self):
        if self.polygon is None:
            return
        self.base = _Draft.from_polygon(self.polygon)
        self.draft = self.base.copy()
        self._assign_tab = AssignLoadTab()
        self._load_tab = LoadManagerTab()
        self._wind_tab = WindZonesTab()
        self._transfer_tab = FrameTransferTab()
        self._service: AreaToFrame | None = None

        pts = self.polygon.points
        self._poly_world = np.array([[p.x, p.y, p.z] for p in pts], float) if pts else np.zeros((0, 3))
        self._A_world = np.zeros((0, 3))
        self._B_world = np.zeros((0, 3))
        self._cache_key = None
        self._mask_key = None
        self._need_fit = True
        self.sel.clear()
        self.hover = None

    @property
    def project(self):
        return self._project or getattr(self.app, "current_project", None)

    def open(self, polygon: Polygon | None = None, polygon_id: int = 0, project=None, title: str | None = None, **kw) -> None:
        if project is not None:
            self._project = project
        elif self._project is None and self.app is not None:
            self._project = getattr(self.app, "current_project", None)

        pr = self.project
        if polygon is not None:
            self.polygon = polygon
        elif polygon_id and pr is not None:
            mm = getattr(pr, "math_model", None)
            scn = getattr(pr, "scene", None)
            self.polygon = (
                (getattr(mm, "polygons", {}) or {}).get(int(polygon_id))
                or (getattr(scn, "polygons", {}) or {}).get(int(polygon_id))
            )
        elif self.polygon is None and pr is not None:
            mm = getattr(pr, "math_model", None)
            polys = getattr(mm, "polygons", None) or {}
            self.polygon = next(iter(polys.values()), None)

        if title:
            self.title = title
        elif self.polygon is not None:
            self.title = f"Polygon 2D — {getattr(self.polygon, 'label', '') or self.polygon.unique_id}"

        self.initialize()
        super().open(**kw)
            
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
        # 90° adımlarını yaw'a ekle
        yaw = self.cam_yaw + math.radians(90.0 * self.rot_steps)
        pitch = self.cam_pitch

        u0, v0, n0 = self._U, self._Vv, self._N
        cy, sy = math.cos(yaw), math.sin(yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)

        # 1) Düzlem normali (n0) etrafında yaw dönüşü
        right = cy * u0 + sy * v0
        up_plane = -sy * u0 + cy * v0

        # 2) Ekran yatay ekseni (right) etrafında pitch (tilt) dönüşü
        up = cp * up_plane + sp * n0
        normal_cam = -sp * up_plane + cp * n0
        # Kameradan sahneye bakış yönü: -normal_cam
        return right, up, -normal_cam

    def _world_to_scr(self, P: np.ndarray) -> np.ndarray:
        """Dünya (N,3) -> ekran (N,2)."""
        P = np.atleast_2d(P)
        if self._cam_target is None:
            self._cam_target = self._origin.copy()
        R, up, fwd = self._cam_basis()
        d = P - self._cam_target
        # Kamera uzayı: X=sağ, Y=yukarı, Z=kameraya doğru (-fwd)
        cx = d @ R
        cy = d @ up
        cz = d @ (-fwd)

        if self.perspective:
            z = np.maximum(self.cam_dist + cz, 1e-3)
            f = self.zoom * self.cam_dist
            s = np.column_stack([cx / z * f, -cy / z * f])
        else:
            s = np.column_stack([cx * self.zoom, -cy * self.zoom])
        return s + self._center + self.pan

    def _zoom_at(self, wheel: float, m: np.ndarray) -> None:
        f = 1.15 if wheel > 0 else 1.0 / 1.15
        new_zoom = float(np.clip(self.zoom * f, 1e-6, 1e6))
        ratio = new_zoom / max(self.zoom, 1e-12)
        # Fare imleci (m) altındaki noktayı sabit tut
        rel = m - self._center
        self.pan = rel + (self.pan - rel) * ratio
        self.zoom = new_zoom

    def _build_basis(self) -> None:
        pts = self.polygon.points
        P = np.array([[p.x, p.y, p.z] for p in pts], float)
        self._poly_world = P   # (N,3) dünya
        nv = calculate_normal(pts)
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
    
    
    def auto_assoc(self) -> None:
        mm, p, d = self._mm(), self.polygon, self.draft
        if mm is None:
            return
        saved = (
            p.assoc_depth, p.assoc_angle_tol_deg, p.assoc_ignore_bounds,
            p.assoc_direction_filter, getattr(p, "assoc_strict", True), p.dist_type,
        )
        try:
            p.assoc_depth = d.depth
            p.assoc_angle_tol_deg = d.angle
            p.assoc_ignore_bounds = d.ignore_bounds
            p.assoc_direction_filter = d.dir_filter
            p.assoc_strict = d.strict
            p.dist_type = d.dist_type
            res = refresh_polygon_assoc(p, 
                mm, force=True, write=False,
                excluded_override=set(d.excluded), strict=d.strict,
            )
        finally:
            (
                p.assoc_depth, p.assoc_angle_tol_deg, p.assoc_ignore_bounds,
                p.assoc_direction_filter, p.assoc_strict, p.dist_type,
            ) = saved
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
        if self.polygon is None:
            self.visible = False
            return
        if not hasattr(self, "draft"):
            self.initialize()
        imgui.set_next_window_size(V2(1000, 700), imgui.Cond_.first_use_ever)
        imgui.push_style_var(imgui.StyleVar_.window_padding, V2(0, 0))
        flags = (imgui.WindowFlags_.no_scrollbar
                 | imgui.WindowFlags_.no_scroll_with_mouse
                 | imgui.WindowFlags_.no_collapse)
        expanded, opened = imgui.begin(f"{self.title}###p2dview_{id(self)}", True, flags)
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
        if self.show_loads or self.drawer == "transfer":
            self._draw_transferred_loads(dl)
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
        if len(self._ids) == 0 or len(self._A_world) != len(self._ids):
            return
        self._sa = self._world_to_scr(self._A_world)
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

        is_orbit = free and io.key_shift and imgui.is_mouse_dragging(imgui.MouseButton_.middle, 0)
        is_pan = free and not is_orbit and (
            imgui.is_mouse_dragging(imgui.MouseButton_.middle, 0)
            or imgui.is_mouse_dragging(imgui.MouseButton_.right, 0)
            or (space and imgui.is_mouse_dragging(imgui.MouseButton_.left, 0))
        )

        if is_orbit:
            self.cam_yaw -= io.mouse_delta.x * 0.01
            self.cam_pitch = float(
                np.clip(self.cam_pitch + io.mouse_delta.y * 0.01, math.radians(-89), math.radians(89))
            )
        elif is_pan:
            self.pan = self.pan + np.array([io.mouse_delta.x, io.mouse_delta.y], float)
            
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
        

        load_lines = []
        if fr is not None:
            for key, dload in (getattr(fr, "dist_load_sets", None) or {}).items():
                pat = getattr(dload, "pattern_name", None) or (key[0] if isinstance(key, tuple) else key)
                segs = getattr(dload, "segments", None) or []
                if segs:
                    s_txt = ", ".join(f"[{s.x1:.2f}-{s.x2:.2f}]: {s.q1:g}->{s.q2:g}" for s in segs)
                    load_lines.append(f"  {pat}: {s_txt}")
        loads_str = ("\nYükler:\n" + "\n".join(load_lines)) if load_lines else ""
        imgui.set_tooltip(f"{getattr(fr, 'label', '') or 'Frame'} (id={uid})\ndurum: {state}{dep} Loads: {loads_str}")
    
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

    def _collect_project_polygons(self) -> list[Polygon]:
        pr = self.project
        if pr is None:
            return []
        mm = getattr(pr, "math_model", None)
        scn = getattr(pr, "scene", None)
        pool: dict[int, Polygon] = {}
        for src in (getattr(mm, "polygons", None), getattr(scn, "polygons", None)):
            if isinstance(src, dict):
                for uid, poly in src.items():
                    if poly is not None:
                        pool[int(uid)] = poly
        return sorted(pool.values(), key=lambda p: int(getattr(p, "unique_id", 0)))

    def _switch_polygon(self, poly: Polygon) -> None:
        if poly is None or poly is self.polygon:
            return
        self.polygon = poly
        p_id = int(getattr(poly, "unique_id", 0))
        lbl = getattr(poly, "label", "") or f"Polygon_{p_id}"
        self.title = f"Polygon 2D — {lbl}"
        self.initialize()
        self._need_fit = True
        if self.app is not None and p_id:
            self.app.put_command(cmd.SelectElements(uids=[p_id]))
        

    def _top_bar(self, x0, y0, w) -> None:
        d = self.draft
        imgui.set_cursor_screen_pos(V2(x0 + 3, y0 + 2))

        # --- Proje Poligon Seçici ---
        polys = self._collect_project_polygons()
        if polys:
            labels = [
                f"{getattr(p, 'label', '') or 'Polygon'} (#{getattr(p, 'unique_id', 0)})"
                for p in polys
            ]
            cur_uid = int(getattr(self.polygon, "unique_id", -1))
            cur_idx = next(
                (idx for idx, p in enumerate(polys) if int(getattr(p, "unique_id", -2)) == cur_uid),
                0,
            )
            imgui.set_next_item_width(135)
            ch_poly, new_idx = imgui.combo("##p2d_poly_pick", cur_idx, labels)
            if ch_poly and 0 <= new_idx < len(polys):
                self._switch_polygon(polys[new_idx])
                d = self.draft
            if imgui.is_item_hovered():
                imgui.set_tooltip("Projedeki aktif poligonu değiştir")
            imgui.same_line(0, 8)
            imgui.text_disabled("|")
            imgui.same_line(0, 8)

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
        ch, v = imgui.checkbox("Strict##p2d_strict", d.strict)
        if ch:
            d.strict, changed = bool(v), True
        if imgui.is_item_hovered():
            imgui.set_tooltip("Açık: çubuğun iki ucu da poligon içinde olmalı | Kapalı: kesişenler dahil")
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
        if self.show_loads:
            imgui.same_line(0, 10)
            pats = ["ALL"] + sorted(self._collect_frame_load_patterns())
            if self.load_pattern_filter not in pats:
                self.load_pattern_filter = "ALL"
            imgui.set_next_item_width(88)
            p_idx = pats.index(self.load_pattern_filter)
            ch_p, new_p = imgui.combo("##p2d_lpat", p_idx, pats)
            if ch_p:
                self.load_pattern_filter = pats[new_p]
    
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
                    ("Ld",  "Aktarılan frame yükleri", self.show_loads, "loads"),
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
                elif key == "loads":
                    self.show_loads = not self.show_loads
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

    def _collect_frame_load_patterns(self) -> set[str]:
        mm = self._mm()
        if mm is None:
            return set()
        pats: set[str] = set()
        for uid in self.draft.associated:
            fr = mm.frames.get(uid)
            if fr is None:
                continue
            for key, dload in (getattr(fr, "dist_load_sets", None) or {}).items():
                pat = getattr(dload, "pattern_name", None) or (key[0] if isinstance(key, tuple) else str(key))
                if pat:
                    pats.add(str(pat))
        return pats

    def _iter_assoc_frame_loads(self):
        """(uid, index_in_cache, pattern_name, FrameDistributedLoad) üretir."""
        mm = self._mm()
        if mm is None or len(self._ids) == 0:
            return
        id_to_idx = {int(uid): i for i, uid in enumerate(self._ids)}
        for uid in self.draft.associated:
            i = id_to_idx.get(int(uid))
            if i is None or not self._vis[i]:
                continue
            fr = mm.frames.get(int(uid))
            if fr is None:
                continue
            for key, dload in (getattr(fr, "dist_load_sets", None) or {}).items():
                pat = str(getattr(dload, "pattern_name", None) or (key[0] if isinstance(key, tuple) else key))
                if self.load_pattern_filter != "ALL" and pat != self.load_pattern_filter:
                    continue
                if getattr(dload, "segments", None):
                    yield int(uid), i, pat, dload

    def _draw_transferred_loads(self, dl) -> None:
        if len(self._sa) != len(self._ids) or len(self._ids) == 0:
            return

        entries = list(self._iter_assoc_frame_loads())
        if not entries:
            return

        # Ekranda orantılı ölçeklemek için maksimum |q| değerini bul
        max_q = 0.0
        for _, _, _, dload in entries:
            for seg in dload.segments:
                max_q = max(max_q, abs(float(seg.q1)), abs(float(seg.q2)))
        if max_q < 1e-12:
            return

        scale = self.load_scale_px / max_q
        col_fill = _c(255, 165, 60, 48)
        col_edge = _c(255, 185, 75, 225)
        col_txt = _c(255, 220, 140, 245)

        for uid, i, pat, dload in entries:
            a = self._sa[i]
            b = self._sb[i]
            if not (np.isfinite(a).all() and np.isfinite(b).all()):
                continue
            ab = b - a
            L_px = float(np.hypot(ab[0], ab[1]))
            if L_px < 8.0:
                continue

            # Ekran düzleminde çubuğa dik birim vektör (yukarı doğru)
            t_hat = ab / L_px
            n_hat = np.array([t_hat[1], -t_hat[0]], float)
            if n_hat[1] > 0:
                n_hat = -n_hat

            # Gerçek çubuk uzunluğu (is_relative=False ise normalize etmek için)
            fr = self._mm().frames.get(uid)
            phys_len = float(fr.get_length()) if (fr and hasattr(fr, "get_length")) else 1.0
            phys_len = max(phys_len, 1e-9)
            is_rel = bool(getattr(dload, "is_relative", True))

            for seg in dload.segments:
                if getattr(seg, "is_zero", False):
                    continue
                u1 = float(seg.x1) if is_rel else float(seg.x1) / phys_len
                u2 = float(seg.x2) if is_rel else float(seg.x2) / phys_len
                u1, u2 = np.clip(u1, 0.0, 1.0), np.clip(u2, 0.0, 1.0)
                if abs(u2 - u1) < 1e-6:
                    continue

                q1, q2 = float(seg.q1), float(seg.q2)
                p1 = a + ab * u1
                p2 = a + ab * u2
                h1 = p1 + n_hat * (abs(q1) * scale)
                h2 = p2 + n_hat * (abs(q2) * scale)

                v_p1, v_p2 = V2(float(p1[0]), float(p1[1])), V2(float(p2[0]), float(p2[1]))
                v_h1, v_h2 = V2(float(h1[0]), float(h1[1])), V2(float(h2[0]), float(h2[1]))

                # Yamuk / üçgen yük alanı dolgusu
                dl.add_quad_filled(v_p1, v_p2, v_h2, v_h1, col_fill)
                # Üst zarf ve yan dikmeler
                dl.add_line(v_h1, v_h2, col_edge, 1.6)
                dl.add_line(v_p1, v_h1, col_edge, 1.1)
                dl.add_line(v_p2, v_h2, col_edge, 1.1)

                # Orta dikme + ok ucu
                mid_p = 0.5 * (p1 + p2)
                mid_h = 0.5 * (h1 + h2)
                if np.hypot(*(mid_h - mid_p)) > 10.0:
                    tip = mid_p if q1 + q2 <= 0 else mid_h
                    tail = mid_h if q1 + q2 <= 0 else mid_p
                    d_vec = tip - tail
                    d_len = max(float(np.hypot(*d_vec)), 1e-9)
                    u_dir = d_vec / d_len
                    perp = np.array([-u_dir[1], u_dir[0]])
                    dl.add_line(V2(*tail), V2(*tip), col_edge, 1.1)
                    dl.add_triangle_filled(
                        V2(*tip),
                        V2(*(tip - u_dir * 5.5 + perp * 2.8)),
                        V2(*(tip - u_dir * 5.5 - perp * 2.8)),
                        col_edge,
                    )

                # Yük şiddeti etiketi (hover'da veya seçili/yeterince uzun çubukta)
                if uid == self.hover or uid in self.sel or L_px > 55.0:
                    q_txt = (
                        f"{q1:g}" if abs(q1 - q2) < 1e-4 else f"{q1:g}..{q2:g}"
                    )
                    lbl = f"{pat}: {q_txt}" if self.load_pattern_filter == "ALL" else q_txt
                    dl.add_text(V2(float(mid_h[0]) - 18.0, float(mid_h[1]) - 14.0), col_txt, lbl)
