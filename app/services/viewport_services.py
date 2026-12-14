# app/services/viewport_services.py
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import numpy as np

from domain.ucs import UCS as ViewUCS
from tools.filter_query import ElementFilterQuery

class VolumeClipMode(str, Enum):
    INTERSECT = "intersect"
    STRICT = "strict"
    CLIP = "clip"


class ViewportRenderKind(str, Enum):
    ALL = "all"                 # Geometri + MathModel birlikte
    GEOMETRY = "geometry"       # Yalnızca Scene (Point, Line, Polygon, Solid)
    MATH_MODEL = "math_model"   # Yalnızca MathModel (Node, Frame, Area, Link - Shaded)


# ----------------------------------------------------------------------
# SchemaPanel hedefleri
# ----------------------------------------------------------------------
class ViewportUCSProxy:
    """Viewport.ucs'i SchemaPanel'in okuyup yazabileceği düz bir görünüme çevirir."""

    def __init__(self, vp= None) -> None:
        self._vp = vp

    def _rebuild(self, origin=None, u=None, v=None) -> None:
        ucs = self._vp.ucs
        o = np.asarray(origin if origin is not None else ucs.origin, dtype=float)
        uu = np.asarray(u if u is not None else ucs.u, dtype=float)
        vv = np.asarray(v if v is not None else ucs.v, dtype=float)
        if np.linalg.norm(uu) < 1e-9 or np.linalg.norm(vv) < 1e-9:
            return
        if np.linalg.norm(np.cross(uu, vv)) < 1e-9:
            return
        try:
            new_ucs = ViewUCS.from_axes(o, uu, vv)
        except Exception:
            return
        self._vp.ucs = new_ucs
        self._vp.invalidate()

    @property
    def origin(self) -> list[float]:
        return [float(x) for x in self._vp.ucs.origin]

    @origin.setter
    def origin(self, value) -> None:
        self._rebuild(origin=value)

    @property
    def u(self) -> list[float]:
        return [float(x) for x in self._vp.ucs.u]

    @u.setter
    def u(self, value) -> None:
        self._rebuild(u=value)

    @property
    def v(self) -> list[float]:
        return [float(x) for x in self._vp.ucs.v]

    @v.setter
    def v(self, value) -> None:
        self._rebuild(v=value)

    @property
    def normal(self) -> list[float]:
        return [float(x) for x in self._vp.ucs.normal]

    @property
    def is_2d(self) -> bool:
        return bool(self._vp.is_2d)

    @is_2d.setter
    def is_2d(self, value) -> None:
        self._vp.set_2d_mode(bool(value), refocus=False)


class ViewportVolumeProxy:
    """ViewVolume alanlarını SchemaPanel'e açar."""

    def __init__(self, vp= None) -> None:
        self._vp = vp

    def _get(self, attr: str) -> float | None:
        return getattr(self._vp.volume, attr)

    def _set(self, attr: str, value) -> None:
        val = None if value is None else abs(float(value))
        setattr(self._vp.volume, attr, val)
        self._vp.invalidate()

    @property
    def u_min(self): return self._get("u_min")
    @u_min.setter
    def u_min(self, v): self._set("u_min", v)

    @property
    def u_max(self): return self._get("u_max")
    @u_max.setter
    def u_max(self, v): self._set("u_max", v)

    @property
    def v_min(self): return self._get("v_min")
    @v_min.setter
    def v_min(self, v): self._set("v_min", v)

    @property
    def v_max(self): return self._get("v_max")
    @v_max.setter
    def v_max(self, v): self._set("v_max", v)

    @property
    def depth_minus(self): return self._get("depth_minus")
    @depth_minus.setter
    def depth_minus(self, v): self._set("depth_minus", v)

    @property
    def depth_plus(self): return self._get("depth_plus")
    @depth_plus.setter
    def depth_plus(self, v): self._set("depth_plus", v)

    @property
    def mode(self) -> str:
        return self._vp.volume.mode.value

    @mode.setter
    def mode(self, value: str) -> None:
        try:
            self._vp.volume.mode = VolumeClipMode(str(value))
        except ValueError:
            return
        self._vp.invalidate()

    @property
    def is_visible(self) -> bool:
        return bool(getattr(self._vp.volume, "is_visible", False))

    @is_visible.setter
    def is_visible(self, v) -> None:
        self._vp.volume.is_visible = bool(v)
        self._vp.invalidate()

    @property
    def is_editable(self) -> bool:
        return bool(getattr(self._vp.volume, "is_editable", False))

    @is_editable.setter
    def is_editable(self, v) -> None:
        self._vp.volume.is_editable = bool(v)
        self._vp.invalidate()

class ViewportFilterProxy:
    """Viewport.element_filter'ı checkbox/str alanlarına açar."""

    def __init__(self, vp= None) -> None:
        self._vp = vp

    def _state(self) -> dict:
        q = self._vp.element_filter
        if q is None or q.is_empty():
            return {
                "show_nodes": True,
                "show_areas": True,
                "show_links": True,
                "only_beams": False,
                "only_columns": False,
                "only_braces": False,
                "name_pattern": "",
                "sections": "",
                "materials": "",
            }
        subs = set(q.structural_subtypes or ())
        etypes = set(q.element_types or ())
        return {
            "show_nodes": (not etypes) or ("Node" in etypes),
            "show_areas": (not etypes) or ("Area" in etypes),
            "show_links": (not etypes) or ("Link" in etypes),
            "only_beams": "beam" in subs,
            "only_columns": "column" in subs,
            "only_braces": "brace" in subs,
            "name_pattern": q.name_pattern or "",
            "sections": ", ".join(sorted(q.sections)) if q.sections else "",
            "materials": ", ".join(sorted(q.materials)) if q.materials else "",
        }

    def _write(self, **changes) -> None:
        st = self._state()
        st.update(changes)

        subtypes = set()
        if st["only_beams"]:
            subtypes.add("beam")
        if st["only_columns"]:
            subtypes.add("column")
        if st["only_braces"]:
            subtypes.add("brace")

        etypes = set()
        all_types_on = st["show_nodes"] and st["show_areas"] and st["show_links"]
        if subtypes or not all_types_on:
            etypes.add("Frame")
            if st["show_nodes"]:
                etypes.add("Node")
            if st["show_areas"]:
                etypes.add("Area")
            if st["show_links"]:
                etypes.add("Link")
            etypes.update({"Polygon", "Line"})

        sections = {s.strip() for s in st["sections"].split(",") if s.strip()}
        materials = {m.strip() for m in st["materials"].split(",") if m.strip()}
        pattern = st["name_pattern"].strip() or None

        q = ElementFilterQuery(
            name_pattern=pattern,
            element_types=etypes,
            sections=sections,
            materials=materials,
            structural_subtypes=subtypes,
        )
        self._vp.set_element_filter(None if q.is_empty() else q)

    @property
    def show_nodes(self) -> bool: return self._state()["show_nodes"]
    @show_nodes.setter
    def show_nodes(self, v): self._write(show_nodes=bool(v))

    @property
    def show_areas(self) -> bool: return self._state()["show_areas"]
    @show_areas.setter
    def show_areas(self, v): self._write(show_areas=bool(v))

    @property
    def show_links(self) -> bool: return self._state()["show_links"]
    @show_links.setter
    def show_links(self, v): self._write(show_links=bool(v))

    @property
    def only_beams(self) -> bool: return self._state()["only_beams"]
    @only_beams.setter
    def only_beams(self, v): self._write(only_beams=bool(v))

    @property
    def only_columns(self) -> bool: return self._state()["only_columns"]
    @only_columns.setter
    def only_columns(self, v): self._write(only_columns=bool(v))

    @property
    def only_braces(self) -> bool: return self._state()["only_braces"]
    @only_braces.setter
    def only_braces(self, v): self._write(only_braces=bool(v))

    @property
    def name_pattern(self) -> str: return self._state()["name_pattern"]
    @name_pattern.setter
    def name_pattern(self, v): self._write(name_pattern=str(v or ""))

    @property
    def sections(self) -> str: return self._state()["sections"]
    @sections.setter
    def sections(self, v): self._write(sections=str(v or ""))

    @property
    def materials(self) -> str: return self._state()["materials"]
    @materials.setter
    def materials(self, v): self._write(materials=str(v or ""))


@dataclass
class ViewVolume:
    u_min: float | None = None
    u_max: float | None = None
    v_min: float | None = None
    v_max: float | None = None
    depth_minus: float | None = None
    depth_plus: float | None = None
    mode: VolumeClipMode = VolumeClipMode.CLIP
    absolute_planes: list[tuple[float, float, float, float]] = field(default_factory=list)
    is_visible: bool = False
    is_editable: bool = False

    def resolved_bounds_local(self, fallback_extent: float = 2500.0) -> tuple[float, float, float, float, float, float]:
        """None olan sınırları görselleştirme/düzenleme için sonlu değerlere tamamlar."""
        u0 = float(self.u_min) if self.u_min is not None else -fallback_extent
        u1 = float(self.u_max) if self.u_max is not None else fallback_extent
        v0 = float(self.v_min) if self.v_min is not None else -fallback_extent
        v1 = float(self.v_max) if self.v_max is not None else fallback_extent
        w0 = -float(self.depth_minus) if self.depth_minus is not None else -fallback_extent
        w1 = float(self.depth_plus) if self.depth_plus is not None else fallback_extent
        return (min(u0, u1), max(u0, u1), min(v0, v1), max(v0, v1), min(w0, w1), max(w0, w1))

    def corners_local(self, fallback_extent: float = 2500.0) -> list[tuple[float, float, float]]:
        """8 köşe (0..3: alt taban w0, 4..7: üst tavan w1)."""
        u0, u1, v0, v1, w0, w1 = self.resolved_bounds_local(fallback_extent)
        return [
            (u0, v0, w0), (u1, v0, w0), (u1, v1, w0), (u0, v1, w0),
            (u0, v0, w1), (u1, v0, w1), (u1, v1, w1), (u0, v1, w1),
        ]

    def corners_world(self, ucs, fallback_extent: float = 2500.0) -> list[tuple[float, float, float]]:
        return [
            tuple(map(float, ucs.local_to_world(c)))
            for c in self.corners_local(fallback_extent)
        ]

    def set_corner_local(self, corner_idx: int, local_pt: tuple[float, float, float], min_span: float = 10.0) -> None:
        """0..7 indeksli köşeyi yeni (u, v, w) konumuna taşıyarak hacmi günceller."""
        u0, u1, v0, v1, w0, w1 = self.resolved_bounds_local()
        u, v, w = float(local_pt[0]), float(local_pt[1]), float(local_pt[2])

        is_u_max = corner_idx in (1, 2, 5, 6)
        is_v_max = corner_idx in (2, 3, 6, 7)
        is_w_max = corner_idx >= 4

        if is_u_max:
            u1 = max(u, u0 + min_span)
        else:
            u0 = min(u, u1 - min_span)

        if is_v_max:
            v1 = max(v, v0 + min_span)
        else:
            v0 = min(v, v1 - min_span)

        if is_w_max:
            w1 = max(w, w0 + min_span)
        else:
            w0 = min(w, w1 - min_span)

        self.set_bounds(
            u_min=u0,
            u_max=u1,
            v_min=v0,
            v_max=v1,
            depth_minus=max(0.0, -w0),
            depth_plus=max(0.0, w1),
        )

    @property
    def is_unbounded(self) -> bool:
        return (
            self.u_min is None
            and self.u_max is None
            and self.v_min is None
            and self.v_max is None
            and self.depth_minus is None
            and self.depth_plus is None
        )
    def set_absolute_planes(self, planes: list[tuple[float, float, float, float]]) -> None:
        self.absolute_planes = list(planes)

    def clear_absolute_planes(self) -> None:
        self.absolute_planes.clear()

    def set_bounds(
        self,
        u_min: float | None,
        u_max: float | None,
        v_min: float | None,
        v_max: float | None,
        depth_minus: float | None = None,
        depth_plus: float | None = None,
    ) -> None:
        if u_min is not None and u_max is not None and u_min > u_max:
            u_min, u_max = u_max, u_min
        if v_min is not None and v_max is not None and v_min > v_max:
            v_min, v_max = v_max, v_min
        self.u_min = None if u_min is None else float(u_min)
        self.u_max = None if u_max is None else float(u_max)
        self.v_min = None if v_min is None else float(v_min)
        self.v_max = None if v_max is None else float(v_max)
        self.depth_minus = None if depth_minus is None else abs(float(depth_minus))
        self.depth_plus = None if depth_plus is None else abs(float(depth_plus))

    def set_depth(self, depth_minus: float | None, depth_plus: float | None) -> None:
        self.depth_minus = None if depth_minus is None else abs(float(depth_minus))
        self.depth_plus = None if depth_plus is None else abs(float(depth_plus))

    def clear(self) -> None:
        self.u_min = None
        self.u_max = None
        self.v_min = None
        self.v_max = None
        self.depth_minus = None
        self.depth_plus = None

    def bounds_min_max(self) -> tuple[np.ndarray, np.ndarray]:
        lo = np.array([
            -np.inf if self.u_min is None else self.u_min,
            -np.inf if self.v_min is None else self.v_min,
            -np.inf if self.depth_minus is None else -self.depth_minus,
        ], dtype=float)
        hi = np.array([
            np.inf if self.u_max is None else self.u_max,
            np.inf if self.v_max is None else self.v_max,
            np.inf if self.depth_plus is None else self.depth_plus,
        ], dtype=float)
        return lo, hi

    def contains_local_point(self, uvw: np.ndarray, tol: float = 1e-6) -> bool:
        lo, hi = self.bounds_min_max()
        return bool(np.all(uvw >= lo - tol) and np.all(uvw <= hi + tol))

    def intersects_local_segment(self, p0: np.ndarray, p1: np.ndarray, tol: float = 1e-6) -> bool:
        lo, hi = self.bounds_min_max()
        t0, t1 = 0.0, 1.0
        d = p1 - p0
        for i in range(3):
            if abs(d[i]) < 1e-12:
                if p0[i] < lo[i] - tol or p0[i] > hi[i] + tol:
                    return False
            else:
                inv = 1.0 / d[i]
                t_near = (lo[i] - tol - p0[i]) * inv
                t_far = (hi[i] + tol - p0[i]) * inv
                if t_near > t_far:
                    t_near, t_far = t_far, t_near
                t0 = max(t0, t_near)
                t1 = min(t1, t_far)
                if t0 > t1:
                    return False
        return True

    def center_local(self) -> np.ndarray:
        uc = 0.0 if (self.u_min is None or self.u_max is None) else 0.5 * (self.u_min + self.u_max)
        vc = 0.0 if (self.v_min is None or self.v_max is None) else 0.5 * (self.v_min + self.v_max)
        w_lo = 0.0 if self.depth_minus is None else -self.depth_minus
        w_hi = 0.0 if self.depth_plus is None else self.depth_plus
        wc = 0.5 * (w_lo + w_hi)
        return np.array([uc, vc, wc], dtype=float)

    def radius(self) -> float | None:
        spans = []
        if self.u_min is not None and self.u_max is not None:
            spans.append(abs(self.u_max - self.u_min))
        if self.v_min is not None and self.v_max is not None:
            spans.append(abs(self.v_max - self.v_min))
        if not spans:
            return None
        return max(max(spans) * 0.5, 100.0)

    def clip_planes_4d(self, ucs: ViewUCS) -> list[tuple[float, float, float, float]]:
        """render_panel.py ile aynı düzlem denklemleri: dot(vec4(vWorld, 1), plane) >= 0."""
        if self.absolute_planes:
            return list(self.absolute_planes)
        planes: list[tuple[float, float, float, float]] = []
        if self.depth_minus is not None:
            planes.append((
                float(ucs.normal[0]), float(ucs.normal[1]), float(ucs.normal[2]),
                -float(np.dot(ucs.origin, ucs.normal)) + float(self.depth_minus),
            ))
        if self.depth_plus is not None:
            planes.append((
                -float(ucs.normal[0]), -float(ucs.normal[1]), -float(ucs.normal[2]),
                float(np.dot(ucs.origin, ucs.normal)) + float(self.depth_plus),
            ))
        if self.u_min is not None:
            planes.append((
                float(ucs.u[0]), float(ucs.u[1]), float(ucs.u[2]),
                -float(np.dot(ucs.origin, ucs.u)) - float(self.u_min),
            ))
        if self.u_max is not None:
            planes.append((
                -float(ucs.u[0]), -float(ucs.u[1]), -float(ucs.u[2]),
                float(np.dot(ucs.origin, ucs.u)) + float(self.u_max),
            ))
        if self.v_min is not None:
            planes.append((
                float(ucs.v[0]), float(ucs.v[1]), float(ucs.v[2]),
                -float(np.dot(ucs.origin, ucs.v)) - float(self.v_min),
            ))
        if self.v_max is not None:
            planes.append((
                -float(ucs.v[0]), -float(ucs.v[1]), -float(ucs.v[2]),
                float(np.dot(ucs.origin, ucs.v)) + float(self.v_max),
            ))
        return planes