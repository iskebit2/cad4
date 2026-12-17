# domain/grid.py
"""
Grid (Aks) sistemi — ortogonal, eğik ve sınır aksları.

Birim: Tüm koordinatlar proje biriminde (mm veya m).
`__unit_schema__` ile birim dönüşümü otomatik yapılır.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterator

import numpy as np

from core.units import Dimension


# ============================================================================
# Sabitler
# ============================================================================

# Snap noktası tekilleştirme toleransı (proje birimi)
SNAP_TOL = 1e-4

# Geometrik tolerans
GEOM_TOL = 1e-9

# Varsayılan grid boyutları (proje birimi — mm)
DEFAULT_X = [0.0, 4000.0, 8000.0]
DEFAULT_Y = [0.0, 5000.0, 10000.0]
DEFAULT_Z = [0.0, 4000.0]


# ============================================================================
# Axis (Tek eksen)
# ============================================================================

@dataclass
class Axis:
    """Tek bir grid ekseni (X, Y, Z, eğik veya sınır)."""
    name: str = ""
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)
    direction: tuple[float, float, float] = (1.0, 0.0, 0.0)
    length: float = 10000.0
    label: str = ""
    color: tuple[float, float, float] = (0.55, 0.55, 0.60)
    visible: bool = True
    kind: str = "custom"           # "ortho_x" | "ortho_y" | "ortho_z" | "oblique" | "boundary"
    parallel_spacing: float = 0.0
    parallel_count: int = 0
    skip_bubble: bool = False

    __unit_schema__ = {
        "origin": Dimension.LENGTH,
        "length": Dimension.LENGTH,
        "parallel_spacing": Dimension.LENGTH,
    }

    def normalized_direction(self) -> np.ndarray:
        d = np.asarray(self.direction, dtype=float)
        n = np.linalg.norm(d)
        return d / n if n > GEOM_TOL else np.array([1.0, 0.0, 0.0])

    def start_point(self) -> np.ndarray:
        return np.asarray(self.origin) - self.normalized_direction() * self.length

    def end_point(self) -> np.ndarray:
        return np.asarray(self.origin) + self.normalized_direction() * self.length


# ============================================================================
# ObliqueAxis (Eğik eksen)
# ============================================================================

@dataclass
class ObliqueAxis:
    """Eğik (diagonal) eksen — XY düzleminde p1-p2 doğrusu."""
    name: str = ""
    p1: tuple[float, float] = (0.0, 0.0)
    p2: tuple[float, float] = (0.0, 0.0)
    color: tuple[float, float, float] = (0.85, 0.65, 0.12)
    visible: bool = True

    __unit_schema__ = {"p1": Dimension.LENGTH, "p2": Dimension.LENGTH}


# ============================================================================
# Grid
# ============================================================================

@dataclass
class Grid:
    """
    Aks sistemi — ortogonal (X, Y, Z) + eğik + sınır.

    Koordinatlar proje biriminde (mm). `__unit_schema__` ile dönüşüm.
    """
    x_coords: list[float] = field(default_factory=list)
    y_coords: list[float] = field(default_factory=list)
    z_coords: list[float] = field(default_factory=list)
    x_labels: list[str] = field(default_factory=list)
    y_labels: list[str] = field(default_factory=list)
    z_labels: list[str] = field(default_factory=list)

    oblique_axes: list[ObliqueAxis] = field(default_factory=list)
    boundary_coords: list[tuple[float, float]] = field(default_factory=list)

    bubble_offset: float = 1000.0
    show_labels: bool = True
    label_position: str = "end"    # "end" | "both_ends" | "middle"
    label_overflow: float = 200.0
    default_color: tuple[float, float, float] = (0.55, 0.55, 0.60)

    color_x: tuple[float, float, float] = (0.70, 0.25, 0.25)
    color_y: tuple[float, float, float] = (0.25, 0.70, 0.25)
    color_z: tuple[float, float, float] = (0.25, 0.45, 0.70)
    color_boundary: tuple[float, float, float] = (0.50, 0.50, 0.55)

    __unit_schema__ = {
        "x_coords": Dimension.LENGTH,
        "y_coords": Dimension.LENGTH,
        "z_coords": Dimension.LENGTH,
        "boundary_coords": Dimension.LENGTH,
        "bubble_offset": Dimension.LENGTH,
        "label_overflow": Dimension.LENGTH,
    }

    # --- İç durum (dataclass field değil) ---
    _axes_cache: list[Axis] | None = field(default=None, init=False, repr=False, compare=False)
    _axes_dirty: bool = field(default=True, init=False, repr=False, compare=False)

    def __post_init__(self):
        if not self.x_coords and not self.y_coords:
            self.create_default()

    def create_default(self):
        self.x_coords = list(DEFAULT_X)
        self.y_coords = list(DEFAULT_Y)
        self.z_coords = list(DEFAULT_Z)
        self.x_labels = ["X1", "X2", "X3"]
        self.y_labels = ["Y1", "Y2", "Y3"]
        self.z_labels = ["Z1", "Z2"]
        self._axes_dirty = True

    def invalidate_axes(self):
        """Eksen cache'ini geçersiz kıl. Koordinat değişince çağrılmalı."""
        self._axes_dirty = True

    # ========================================================================
    # AXES — Ana property (cache'li)
    # ========================================================================

    @property
    def axes(self) -> list[Axis]:
        """Tüm görünür akslar. Cache'lenir."""
        if not self.x_coords or not self.y_coords:
            return []
        if self._axes_dirty or self._axes_cache is None:
            self._axes_cache = self._build_axes()
            self._axes_dirty = False
        return self._axes_cache

    def _build_axes(self) -> list[Axis]:
        """Tüm aksları üretir — iç kullanım."""
        xs = sorted(set(self.x_coords))
        ys = sorted(set(self.y_coords))
        zs = sorted(set(self.z_coords)) or [0.0]
        first_z = zs[0]
        cz = (zs[0] + zs[-1]) / 2.0
        half_z = (zs[-1] - zs[0]) / 2.0

        axes: list[Axis] = []
        axes += self._ortho_axes(xs, zs, first_z, self.color_x, "ortho_x", "X",
                                  self.x_labels, self._y_range, swap=False)
        axes += self._ortho_axes(ys, zs, first_z, self.color_y, "ortho_y", "Y",
                                  self.y_labels, self._x_range, swap=True)
        axes += self._z_axes(xs, ys, cz, half_z)
        axes += self._oblique_axes(zs, first_z)
        axes += self._boundary_axes(zs, first_z, cz, half_z)

        return [a for a in axes if a.visible]

    # ------------------------------------------------------------------------
    # Ortogonal eksenler (X ve Y)
    # ------------------------------------------------------------------------

    def _ortho_axes(self, prim, zs, first_z, color, kind, prefix, labels, range_fn, swap=False):
        """
        Ortogonal X veya Y eksenleri — her koordinat ve Z seviyesi için bir eksen.
        `swap=False` → X ekseni (Y boyunca uzanır).
        `swap=True`  → Y ekseni (X boyunca uzanır).
        """
        out = []
        for i, p in enumerate(prim):
            rng = range_fn(p)
            if rng is None or abs(rng[1] - rng[0]) < GEOM_TOL:
                continue
            label = labels[i] if i < len(labels) and labels[i] else f"{prefix}{i + 1}"
            mid = (rng[0] + rng[1]) / 2.0
            half_len = (rng[1] - rng[0]) / 2.0
            for z in zs:
                origin = (p, mid, z) if not swap else (mid, p, z)
                direction = (0.0, 1.0, 0.0) if not swap else (1.0, 0.0, 0.0)
                out.append(Axis(
                    name=f"{prefix}_{i}_z{z:g}",
                    origin=origin,
                    direction=direction,
                    length=half_len,
                    label=label,
                    kind=kind,
                    color=color,
                    skip_bubble=(z != first_z),
                ))
        return out

    # ------------------------------------------------------------------------
    # Z eksenleri
    # ------------------------------------------------------------------------

    def _z_axes(self, xs, ys, cz, half_z):
        """Z eksenleri — boundary içindeki (x, y) kesişimlerinde."""
        out = []

        if len(self.boundary_coords) < 3:
            # Boundary yok → sadece köşe noktalarda Z ekseni
            points = [
                (xs[0], ys[0]), (xs[-1], ys[0]),
                (xs[-1], ys[-1]), (xs[0], ys[-1]),
            ]
        else:
            points = [(x, y) for x in xs for y in ys if self._in_boundary(x, y)]

        for x, y in points:
            out.append(Axis(
                name=f"Z_{x:g}_{y:g}",
                origin=(x, y, cz),
                direction=(0.0, 0.0, 1.0),
                length=half_z,
                kind="ortho_z",
                color=self.color_z,
                skip_bubble=True,
            ))
        return out

    # ------------------------------------------------------------------------
    # Eğik eksenler
    # ------------------------------------------------------------------------

    def _oblique_axes(self, zs, first_z):
        """Eğik eksenler — boundary'ye kırpılır."""
        out = []
        for i, obl in enumerate(self.oblique_axes):
            if not obl.visible:
                continue
            clipped = self._clip_to_boundary(obl.p1, obl.p2)
            if clipped is None:
                continue
            (x1, y1), (x2, y2) = clipped
            dx, dy = x2 - x1, y2 - y1
            L = math.hypot(dx, dy)
            if L < GEOM_TOL:
                continue
            for z in zs:
                out.append(Axis(
                    name=f"O_{i}_z{z:g}",
                    origin=((x1 + x2) / 2.0, (y1 + y2) / 2.0, z),
                    direction=(dx / L, dy / L, 0.0),
                    length=L / 2.0,
                    label=obl.name,
                    kind="oblique",
                    color=obl.color,
                    skip_bubble=(z != first_z),
                ))
        return out

    # ------------------------------------------------------------------------
    # Sınır eksenleri
    # ------------------------------------------------------------------------

    def _boundary_axes(self, zs, first_z, cz, half_z):
        """Boundary kenarları — her Z seviyesinde yatay + köşelerde dikey."""
        n = len(self.boundary_coords)
        if n < 3:
            return []
        out = []

        for i in range(n):
            p1 = self.boundary_coords[i]
            p2 = self.boundary_coords[(i + 1) % n]
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            L = math.hypot(dx, dy)
            if L < GEOM_TOL:
                continue
            for z in zs:
                out.append(Axis(
                    name=f"B_{i}_z{z:g}",
                    origin=((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, z),
                    direction=(dx / L, dy / L, 0.0),
                    length=L / 2.0,
                    kind="boundary",
                    color=self.color_boundary,
                    skip_bubble=True,
                ))

        # Dikey boundary eksenleri — köşelerde
        if len(zs) > 1:
            for i, (x, y) in enumerate(self.boundary_coords):
                out.append(Axis(
                    name=f"BZ_{i}",
                    origin=(x, y, cz),
                    direction=(0.0, 0.0, 1.0),
                    length=half_z,
                    kind="boundary",
                    color=self.color_boundary,
                    skip_bubble=True,
                ))
        return out

    # ========================================================================
    # Range hesapları (boundary veya grid'den)
    # ========================================================================

    def _y_range(self, x: float) -> tuple[float, float] | None:
        """X koordinatı için Y aralığı (boundary kesişimleri veya Y grid)."""
        return self._scan(x, axis=1)

    def _x_range(self, y: float) -> tuple[float, float] | None:
        """Y koordinatı için X aralığı (boundary kesişimleri veya X grid)."""
        return self._scan(y, axis=0)

    def _scan(self, v: float, axis: int) -> tuple[float, float] | None:
        """
        Boundary ile `v` koordinatındaki kesişim aralığı.
        Boundary yoksa grid koordinatlarının min-max'ı.
        """
        if len(self.boundary_coords) < 3:
            coords = sorted(set(self.y_coords if axis == 1 else self.x_coords))
            return (coords[0], coords[-1]) if coords else None

        vals = []
        n = len(self.boundary_coords)
        for i in range(n):
            a = self.boundary_coords[i]
            b = self.boundary_coords[(i + 1) % n]
            lo, hi = a[axis], b[axis]
            if lo <= v <= hi or hi <= v <= lo:
                other = 1 - axis
                if abs(b[axis] - a[axis]) < GEOM_TOL:
                    vals += [a[other], b[other]]
                else:
                    t = (v - a[axis]) / (b[axis] - a[axis])
                    if -GEOM_TOL <= t <= 1 + GEOM_TOL:
                        vals.append(a[other] + t * (b[other] - a[other]))
        return (min(vals), max(vals)) if vals else None

    # ========================================================================
    # Boundary testleri
    # ========================================================================

    def _in_boundary(self, x: float, y: float) -> bool:
        """Nokta boundary içinde mi? Boundary yoksa True."""
        if len(self.boundary_coords) < 3:
            return True
        n = len(self.boundary_coords)
        # Kenar üzerinde mi?
        for i in range(n):
            x1, y1 = self.boundary_coords[i]
            x2, y2 = self.boundary_coords[(i + 1) % n]
            if self._on_segment(x, y, x1, y1, x2, y2):
                return True
        # Ray casting
        inside = False
        j = n - 1
        for i in range(n):
            xi, yi = self.boundary_coords[i]
            xj, yj = self.boundary_coords[j]
            if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
                inside = not inside
            j = i
        return inside

    @staticmethod
    def _on_segment(px, py, x1, y1, x2, y2, eps=GEOM_TOL) -> bool:
        cross = (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)
        if abs(cross) > eps:
            return False
        return (
            min(x1, x2) - eps <= px <= max(x1, x2) + eps
            and min(y1, y2) - eps <= py <= max(y1, y2) + eps
        )

    def _clip_to_boundary(self, p1, p2) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """
        p1-p2 doğrusunu boundary'ye kırpar. Non-convex boundary'de
        en uzun iç aralığı döner.
        """
        if len(self.boundary_coords) < 3:
            return (tuple(p1), tuple(p2))

        x1, y1 = p1
        x2, y2 = p2
        dx, dy = x2 - x1, y2 - y1
        if math.hypot(dx, dy) < GEOM_TOL:
            return None

        ts = [0.0, 1.0]
        n = len(self.boundary_coords)
        for i in range(n):
            bx1, by1 = self.boundary_coords[i]
            bx2, by2 = self.boundary_coords[(i + 1) % n]
            bdx, bdy = bx2 - bx1, by2 - by1
            denom = dx * bdy - dy * bdx
            if abs(denom) < 1e-12:
                continue
            t = ((bx1 - x1) * bdy - (by1 - y1) * bdx) / denom
            u = ((bx1 - x1) * dy - (by1 - y1) * dx) / denom
            if -GEOM_TOL <= t <= 1 + GEOM_TOL and -GEOM_TOL <= u <= 1 + GEOM_TOL:
                ts.append(max(0.0, min(1.0, t)))
        ts.sort()

        # Tüm iç aralıkları topla
        intervals = []
        for k in range(len(ts) - 1):
            ts_, te = ts[k], ts[k + 1]
            if te - ts_ < GEOM_TOL:
                continue
            tm = (ts_ + te) / 2.0
            if self._in_boundary(x1 + tm * dx, y1 + tm * dy):
                intervals.append((ts_, te))

        if not intervals:
            return None

        # En uzun aralık
        best = max(intervals, key=lambda iv: iv[1] - iv[0])
        return (
            (x1 + best[0] * dx, y1 + best[0] * dy),
            (x1 + best[1] * dx, y1 + best[1] * dy),
        )

    # ========================================================================
    # Snap noktaları
    # ========================================================================

    @property
    def all_oblique_lines(self) -> list[tuple[tuple[float, float], tuple[float, float]]]:
        """Tüm eğik eksen ve boundary kenarları."""
        lines = [(o.p1, o.p2) for o in self.oblique_axes if o.visible]
        n = len(self.boundary_coords)
        for i in range(n):
            lines.append((self.boundary_coords[i], self.boundary_coords[(i + 1) % n]))
        return lines

    def snap_points(self, z_level: float | None = None) -> list[tuple[float, float, float]]:
        """
        Grid kesişim noktaları — ortogonal + eğik + sınır + boundary.
        `z_level` verilmişse sadece o Z'de, yoksa tüm Z'lerde.
        """
        if not self.x_coords or not self.y_coords:
            return []

        xs = sorted(set(self.x_coords))
        ys = sorted(set(self.y_coords))
        zs = [z_level] if z_level is not None else (sorted(set(self.z_coords)) or [0.0])

        pts: list[tuple[float, float, float]] = []

        # Ortogonal kesişimler
        for x in xs:
            for y in ys:
                if self._in_boundary(x, y):
                    pts += [(x, y, z) for z in zs]

        # Eğik eksen × ortogonal
        lines = self.all_oblique_lines
        for p1, p2 in lines:
            for x in xs:
                y = self._line_at(p1, p2, x, axis=0)
                if y is not None and self._in_boundary(x, y):
                    pts += [(x, y, z) for z in zs]
            for y in ys:
                x = self._line_at(p1, p2, y, axis=1)
                if x is not None and self._in_boundary(x, y):
                    pts += [(x, y, z) for z in zs]

        # Eğik × eğik
        for i, (a1, a2) in enumerate(lines):
            for b1, b2 in lines[i + 1:]:
                ipt = self._segment_intersect(a1, a2, b1, b2)
                if ipt and self._in_boundary(*ipt):
                    pts += [(ipt[0], ipt[1], z) for z in zs]

        # Boundary köşeleri
        for x, y in self.boundary_coords:
            pts += [(x, y, z) for z in zs]

        # Eğik eksen uç noktaları
        for o in self.oblique_axes:
            if o.visible:
                for p in (o.p1, o.p2):
                    if self._in_boundary(*p):
                        pts += [(p[0], p[1], z) for z in zs]

        return self._dedupe_points(pts)

    def snap_points_on_ucs(self, ucs, tol: float = SNAP_TOL) -> list[tuple[float, float, float]]:
        """
        UCS düzlemine yakın grid snap noktaları.
        UCS düzlemindeki grid ekseni kesişimlerini de ekler.
        """
        all_pts = self.snap_points()
        if ucs is None:
            return all_pts

        ox, oy, oz = np.asarray(ucs.origin, dtype=float)
        nx, ny, nz = np.asarray(
            getattr(ucs, "normal", getattr(ucs, "w", (0.0, 0.0, 1.0))),
            dtype=float,
        )
        n_norm = math.sqrt(nx * nx + ny * ny + nz * nz)
        if n_norm > GEOM_TOL:
            nx, ny, nz = nx / n_norm, ny / n_norm, nz / n_norm

        # Düzlemdeki mevcut noktalar
        pts = [
            p for p in all_pts
            if abs((p[0] - ox) * nx + (p[1] - oy) * ny + (p[2] - oz) * nz) < tol
        ]

        # Grid eksenleri ile UCS düzlemi kesişimleri
        xs = sorted(set(self.x_coords or []))
        ys = sorted(set(self.y_coords or []))
        zs = sorted(set(self.z_coords or [0.0]))

        def _intersect_ray(px, py, pz, dx, dy, dz):
            denom = dx * nx + dy * ny + dz * nz
            if abs(denom) < GEOM_TOL:
                return None
            t = ((ox - px) * nx + (oy - py) * ny + (oz - pz) * nz) / denom
            ix, iy, iz = px + t * dx, py + t * dy, pz + t * dz
            # UCS düzleminde boundary kontrolü — XY projeksiyonu
            if self._in_boundary(ix, iy):
                return (float(ix), float(iy), float(iz))
            return None

        if abs(nx) > GEOM_TOL:
            for y in ys:
                for z in zs:
                    hit = _intersect_ray(0.0, y, z, 1.0, 0.0, 0.0)
                    if hit:
                        pts.append(hit)
        if abs(ny) > GEOM_TOL:
            for x in xs:
                for z in zs:
                    hit = _intersect_ray(x, 0.0, z, 0.0, 1.0, 0.0)
                    if hit:
                        pts.append(hit)
        if abs(nz) > GEOM_TOL:
            for x in xs:
                for y in ys:
                    hit = _intersect_ray(x, y, 0.0, 0.0, 0.0, 1.0)
                    if hit:
                        pts.append(hit)

        return self._dedupe_points(pts)

    def snap_points_on_plane(self, plane_axis: str, level: float) -> list[tuple[float, float, float]]:
        """Belirli bir düzlemdeki snap noktaları (axis: 'x' | 'y' | 'z')."""
        all_pts = self.snap_points()
        axis = plane_axis.lower()
        if axis == "z":
            return [p for p in all_pts if abs(p[2] - level) < SNAP_TOL]
        if axis == "y":
            return [p for p in all_pts if abs(p[1] - level) < SNAP_TOL]
        if axis == "x":
            return [p for p in all_pts if abs(p[0] - level) < SNAP_TOL]
        return all_pts

    # ========================================================================
    # Yardımcılar
    # ========================================================================

    @staticmethod
    def _line_at(p1, p2, v: float, axis: int) -> float | None:
        """p1-p2 doğrusunun `v` koordinatındaki diğer eksen değeri (segment içinde)."""
        a, b = p1[axis], p2[axis]
        if abs(b - a) < GEOM_TOL:
            return None
        t = (v - a) / (b - a)
        if not (0.0 <= t <= 1.0):
            return None
        other = 1 - axis
        return p1[other] + t * (p2[other] - p1[other])

    @staticmethod
    def _segment_intersect(p1a, p2a, p1b, p2b) -> tuple[float, float] | None:
        """İki 2D segmentin kesişimi (varsa)."""
        x1, y1 = p1a
        x2, y2 = p2a
        x3, y3 = p1b
        x4, y4 = p2b
        denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(denom) < GEOM_TOL:
            return None
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
        u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / denom
        if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
            return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
        return None

    @staticmethod
    def _dedupe_points(pts: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
        """Aynı noktaları tekilleştir — SNAP_TOL ile."""
        seen = set()
        out = []
        for pt in pts:
            k = (
                round(pt[0] / SNAP_TOL),
                round(pt[1] / SNAP_TOL),
                round(pt[2] / SNAP_TOL),
            )
            if k not in seen:
                seen.add(k)
                out.append(pt)
        return out

    # ========================================================================
    # Public API
    # ========================================================================

    def visible_axes(self) -> Iterator[Axis]:
        """Görünür akslar üzerinde iterator. `axes` zaten visible filtreli."""
        return iter(self.axes)

    def get_bounds(self) -> tuple[tuple[float, float, float], float] | None:
        """(merkez, boyut) — grid'in bounding box'ı."""
        if not self.x_coords or not self.y_coords:
            return None
        xs = sorted(set(self.x_coords))
        ys = sorted(set(self.y_coords))
        zs = sorted(set(self.z_coords)) or [0.0]
        mn = np.array([xs[0], ys[0], zs[0]])
        mx = np.array([xs[-1], ys[-1], zs[-1]])
        center = (mn + mx) / 2.0
        size = max(float(np.linalg.norm(mx - mn)), 1000.0)
        return (tuple(float(v) for v in center), size)