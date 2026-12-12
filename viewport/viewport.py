# viewport/viewport.py
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import numpy as np
from OpenGL.GL import (
    GL_COLOR_ATTACHMENT1,
    GL_READ_FRAMEBUFFER,
    GL_RED_INTEGER,
    GL_UNSIGNED_INT,
    glBindFramebuffer,
    glReadBuffer,
    glReadPixels,
)

from core.camera import Camera
from render.offscreen_fbo import OffscreenFBO
from tools.filter_query import ElementFilterQuery, ModelFilterEngine
from domain.ucs import UCS as ViewUCS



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

    def __init__(self, vp: "Viewport") -> None:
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

    def __init__(self, vp: "Viewport") -> None:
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


class ViewportFilterProxy:
    """Viewport.element_filter'ı checkbox/str alanlarına açar."""

    def __init__(self, vp: "Viewport") -> None:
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


class Viewport:
    _MATH_ATTRS = ("nodes", "frames", "areas", "links")
    _SCENE_ATTRS = ("points", "lines", "polygons", "solids")

    def __init__(
        self,
        name: str,
        width: int = 800,
        height: int = 600,
        camera: Camera | None = None,
        ucs: ViewUCS | None = None,
        volume: ViewVolume | None = None,
        element_filter: ElementFilterQuery | None = None,
        is_2d: bool = False,
        render_kind: ViewportRenderKind | str = ViewportRenderKind.ALL,
        render_mode: str | None = None,
        show_overrides: dict[str, bool] | None = None,
    ) -> None:
        self.name = name
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.camera = camera if camera is not None else Camera()
        self.camera.set_aspect(self.width, self.height)
        self.fbo = OffscreenFBO(self.width, self.height, with_id=True)
        self.visible = True

        self.ucs: ViewUCS = ucs if ucs is not None else ViewUCS.global_xy(0.0)
        self.volume: ViewVolume = volume if volume is not None else ViewVolume()
        self.element_filter: ElementFilterQuery | None = element_filter
        self.is_2d: bool = bool(is_2d)

        # Her viewport kendi görünüm türünü ve katman geçersiz kılmalarını taşır
        self.render_kind = ViewportRenderKind(render_kind)
        self.render_mode: str | None = render_mode
        self.show_overrides: dict[str, bool] = dict(show_overrides) if show_overrides else {}

        self.visible_ids: set[int] | None = None
        self._dirty: bool = True

        self.ucs_proxy = ViewportUCSProxy(self)
        self.volume_proxy = ViewportVolumeProxy(self)
        self.filter_proxy = ViewportFilterProxy(self)

        self.source_kind: str = "grid"          # "grid" | "story" | "plane"
        self.source_story: str | None = None
        self.source_plane: str | None = None
        self.grid_axis: str = "xy"
        self.grid_level: float | None = None

    # ------------------------------------------------------------------
    # Viewport'a özel render konfigürasyonu
    # ------------------------------------------------------------------
    def set_render_kind(self, kind: ViewportRenderKind | str) -> None:
        self.render_kind = ViewportRenderKind(kind)
        self.invalidate()

    def set_render_mode(self, mode: str | None) -> None:
        self.render_mode = mode
        if mode == "shaded" and self.render_kind == ViewportRenderKind.ALL:
            self.render_kind = ViewportRenderKind.MATH_MODEL
        self.invalidate()

    def set_layer_visible(self, key: str, visible: bool) -> None:
        self.show_overrides[key] = bool(visible)
        self.invalidate()

    def effective_show(self, base_show: dict[str, bool]) -> dict[str, bool]:
        """Engine.show üzerine bu viewport'un kendi render_kind ve show_overrides kurallarını uygular."""
        out = dict(base_show)
        if self.render_kind == ViewportRenderKind.GEOMETRY:
            for k in ("node", "frame", "area", "link", "restraint", "loads"):
                out[k] = False
            for k in ("points", "lines", "polygon", "solid"):
                out[k] = True
        elif self.render_kind == ViewportRenderKind.MATH_MODEL:
            for k in ("points", "lines", "polygon", "solid"):
                out[k] = False
            for k in ("node", "frame", "area", "link"):
                out[k] = True
        out.update(self.show_overrides)
        return out

    # ------------------------------------------------------------------
    # UCS & Hacim & Filtre
    # ------------------------------------------------------------------
    def set_ucs(self, ucs: ViewUCS, refocus: bool = True) -> None:
        self.ucs = ucs
        self.invalidate()
        if refocus:
            self.focus_on_volume()

    def set_volume(
        self,
        u_min: float | None = None,
        u_max: float | None = None,
        v_min: float | None = None,
        v_max: float | None = None,
        depth_minus: float | None = None,
        depth_plus: float | None = None,
        mode: VolumeClipMode | None = None,
        refocus: bool = False,
    ) -> None:
        self.volume.set_bounds(u_min, u_max, v_min, v_max, depth_minus, depth_plus)
        if mode is not None:
            self.volume.mode = mode
        self.invalidate()
        if refocus:
            self.focus_on_volume()

    def set_depth(self, depth_minus: float | None, depth_plus: float | None, refocus: bool = False) -> None:
        self.volume.set_depth(depth_minus, depth_plus)
        self.invalidate()
        if refocus:
            self.focus_on_volume()

    def set_clip_mode(self, mode: VolumeClipMode) -> None:
        self.volume.mode = mode
        self.invalidate()

    def clear_volume(self) -> None:
        self.volume.clear()
        self.invalidate()

    def apply_grid_plane(self, axis, level, depth_minus=100.0, depth_plus=100.0):
        ax = axis.lower()
        lvl = float(level)
        if (self.source_kind == "grid" and self.grid_axis == ax
                and self.grid_level is not None
                and abs(self.grid_level - lvl) < 1e-6):
            self.clear_section()
            return
        dm, dp = float(depth_minus), float(depth_plus)
        if ax == "xy":
            n, p = (0.0, 0.0, 1.0), (0.0, 0.0, lvl)
        elif ax == "xz":
            n, p = (0.0, 1.0, 0.0), (0.0, lvl, 0.0)
        else:
            n, p = (1.0, 0.0, 0.0), (lvl, 0.0, 0.0)
        d = -(n[0]*p[0] + n[1]*p[1] + n[2]*p[2])
        lo = (n[0], n[1], n[2], d + dm)
        hi = (-n[0], -n[1], -n[2], -d + dp)
        self.source_kind = "grid"
        self.grid_axis = ax
        self.grid_level = lvl
        if self.volume is None:
            self.volume = ViewVolume(mode=VolumeClipMode.CLIP)
        self.volume.set_absolute_planes([lo, hi])
        self.volume.mode = VolumeClipMode.CLIP
        self.invalidate()

    def apply_story(self, story) -> None:
        z = float(story.elevation)
        dm = max(float(story.height), 0.0)
        dp = 0.0
        lo = (0.0, 0.0, 1.0, -z + dm)
        hi = (0.0, 0.0, -1.0, z + dp)
        self.source_kind = "story"
        self.source_story = getattr(story, "name", None)
        if self.volume is None:
            self.volume = ViewVolume(mode=VolumeClipMode.CLIP)
        self.volume.set_absolute_planes([lo, hi])
        self.volume.mode = VolumeClipMode.CLIP
        self.invalidate()

    def apply_plane(self, plane) -> None:
        n = plane.normal
        o = plane.origin
        dm, dp = float(plane.depth_minus), float(plane.depth_plus)
        d = -float(np.dot(n, o))
        lo = (float(n[0]), float(n[1]), float(n[2]), d + dm)
        hi = (-float(n[0]), -float(n[1]), -float(n[2]), -d + dp)
        self.source_kind = "plane"
        self.source_plane = getattr(plane, "name", getattr(plane, "plane_id", None))
        if self.volume is None:
            self.volume = ViewVolume(mode=VolumeClipMode.CLIP)
        self.volume.set_absolute_planes([lo, hi])
        self.volume.mode = VolumeClipMode.CLIP
        self.invalidate()

    def clear_section(self) -> None:
        self.source_kind = None
        self.source_story = None
        self.source_plane = None
        self.grid_level = None
        if self.volume is not None:
            self.volume.clear_absolute_planes()
        self.invalidate()

    def fit_volume_to_model(self, math_model, margin_ratio: float = 0.05, min_margin: float = 100.0, include_depth: bool = True) -> None:
        nodes = list(math_model.nodes.values()) if math_model is not None else []
        if not nodes:
            self.volume.clear()
            self.invalidate()
            return
        pts = np.array([self.ucs.world_to_local((n.x, n.y, n.z)) for n in nodes], dtype=float)
        mins = pts.min(axis=0)
        maxs = pts.max(axis=0)
        spans = maxs - mins
        margins = np.maximum(spans * margin_ratio, min_margin)
        d_minus = max(0.0, -(mins[2] - margins[2])) if include_depth else self.volume.depth_minus
        d_plus = max(0.0, maxs[2] + margins[2]) if include_depth else self.volume.depth_plus
        self.volume.set_bounds(
            mins[0] - margins[0],
            maxs[0] + margins[0],
            mins[1] - margins[1],
            maxs[1] + margins[1],
            depth_minus=d_minus,
            depth_plus=d_plus,
        )
        self.invalidate()

    def set_element_filter(self, query: ElementFilterQuery | None) -> None:
        self.element_filter = query
        self.invalidate()

    def set_2d_mode(self, enabled: bool, refocus: bool = True) -> None:
        self.is_2d = bool(enabled)
        self.camera.is_2d = self.is_2d
        self.invalidate()
        if refocus:
            self.focus_on_volume()

    def focus_on_volume(self, fallback_center=None, fallback_radius: float = 2000.0) -> None:
        if self.volume.is_unbounded and fallback_center is not None:
            center = np.asarray(fallback_center, dtype=float)
        else:
            center = self.ucs.local_to_world(self.volume.center_local())
        r = self.volume.radius()
        fit_radius = (r * 1.25) if r is not None else float(fallback_radius)
        if self.is_2d:
            self.camera.look_at_plane(
                origin=center,
                u=self.ucs.u,
                v=self.ucs.v,
                n=self.ucs.normal,
                fit_radius=fit_radius,
            )
        else:
            self.camera.look_at_plane_iso(
                origin=center,
                u=self.ucs.u,
                v=self.ucs.v,
                n=self.ucs.normal,
                fit_radius=fit_radius,
            )

    def clip_planes_4d(self) -> list[tuple[float, float, float, float]]:
        if self.volume is None:
            return []
        if self.volume.absolute_planes:
            return list(self.volume.absolute_planes)
        if self.volume.is_unbounded:
            return []
        if self.volume.mode in (VolumeClipMode.CLIP, VolumeClipMode.INTERSECT):
            return self.volume.clip_planes_4d(self.ucs)
        return []
    
    def invalidate(self) -> None:
        self._dirty = True

    def _active_collections(self, math_model, scene=None) -> list[dict]:
        cols: list[dict] = []
        if math_model is not None and self.render_kind != ViewportRenderKind.GEOMETRY:
            for attr in self._MATH_ATTRS:
                c = getattr(math_model, attr, None)
                if isinstance(c, dict):
                    cols.append(c)
        if self.render_kind != ViewportRenderKind.MATH_MODEL:
            for src in (scene, math_model):
                if src is None:
                    continue
                for attr in self._SCENE_ATTRS:
                    c = getattr(src, attr, None)
                    if isinstance(c, dict) and c not in cols:
                        cols.append(c)
        return cols

    def rebuild_visible_ids(self, math_model, scene=None) -> set[int] | None:
        if not self._dirty:
            return self.visible_ids

        has_volume = self.volume is not None and not self.volume.is_unbounded
        has_filter = self.element_filter is not None and not self.element_filter.is_empty()
        has_kind_split = self.render_kind != ViewportRenderKind.ALL

        # GPU CLIP modunda CPU elemesine gerek yoksa ve filtre/kind ayrımı yoksa tümünü çiz
        cpu_volume_filter = has_volume and self.volume.mode != VolumeClipMode.CLIP

        if not cpu_volume_filter and not has_filter and not has_kind_split:
            self.visible_ids = None
            self._dirty = False
            return None

        if cpu_volume_filter:
            ids = self._compute_volume_ids(math_model, scene)
        else:
            ids = set()
            for col in self._active_collections(math_model, scene):
                ids.update(col.keys())

        if has_filter:
            filter_ids = (
                ModelFilterEngine.filter_to_ids(math_model, self.element_filter)
                if math_model is not None
                else frozenset()
            )
            ids = ids.intersection(filter_ids)

        self.visible_ids = ids
        self._dirty = False
        return ids

    def _iter_geometry_points(self, element) -> list[tuple[float, float, float]]:
        if hasattr(element, "x") and hasattr(element, "y") and hasattr(element, "z"):
            return [(float(element.x), float(element.y), float(element.z))]

        ni = getattr(element, "node_i", None)
        nj = getattr(element, "node_j", None)
        if ni is not None and nj is not None:
            return [
                (float(ni.x), float(ni.y), float(ni.z)),
                (float(nj.x), float(nj.y), float(nj.z)),
            ]

        p1 = getattr(element, "p1", None) or getattr(element, "v1", None)
        p2 = getattr(element, "p2", None) or getattr(element, "v2", None)
        if p1 is not None and p2 is not None:
            return [
                (float(p1.x), float(p1.y), float(p1.z)),
                (float(p2.x), float(p2.y), float(p2.z)),
            ]

        pts = getattr(element, "points", None) or getattr(element, "nodes", None) or ()
        return [(float(p.x), float(p.y), float(p.z)) for p in pts]

    def _compute_volume_ids(self, math_model, scene=None) -> set[int]:
        ids: set[int] = set()
        ucs = self.ucs
        vol = self.volume
        if ucs is None or vol is None:
            return ids

        for col in self._active_collections(math_model, scene):
            for uid, elem in col.items():
                if not getattr(elem, "is_visible", True):
                    continue
                pts = self._iter_geometry_points(elem)
                if not pts:
                    continue
                local_pts = [ucs.world_to_local(p) for p in pts]
                if vol.mode == VolumeClipMode.STRICT:
                    ok = all(vol.contains_local_point(lp) for lp in local_pts)
                elif len(local_pts) == 2:
                    ok = vol.intersects_local_segment(local_pts[0], local_pts[1])
                else:
                    ok = any(vol.contains_local_point(lp) for lp in local_pts)
                if ok:
                    ids.add(uid)
        return ids

    def resize(self, w: int, h: int) -> None:
        w, h = max(1, int(w)), max(1, int(h))
        if (w, h) == (self.width, self.height):
            return
        self.width, self.height = w, h
        self.camera.set_aspect(w, h)
        self.fbo.resize(w, h)

    def bind(self) -> None:
        self.fbo.bind()

    def unbind(self) -> None:
        self.fbo.unbind()

    def texture_id(self) -> int:
        return self.fbo.texture_id()

    def pick_at_neighborhood(self, pick_pass, x_px: int, y_px: int, radius: int = 3):
        if pick_pass is None or self.fbo.id_tex is None:
            return None
        xa = max(0, int(x_px) - radius)
        ya = max(0, int(y_px) - radius)
        xb = min(self.width - 1, int(x_px) + radius)
        yb = min(self.height - 1, int(y_px) + radius)
        ids = pick_pass.pick_rect(
            xa, ya, xb, yb, self.fbo.fbo, (self.width, self.height),
        )
        if not ids:
            return None
        for pid in ids:
            el = pick_pass.get_element(pid)
            if el is not None:
                return el
        return None

    def pick_at(self, pick_pass, x_px: int, y_px: int):
        if pick_pass is None or self.fbo.id_tex is None:
            return None
        x = int(x_px)
        y = self.height - 1 - int(y_px)
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return None
        glBindFramebuffer(GL_READ_FRAMEBUFFER, self.fbo.fbo)
        glReadBuffer(GL_COLOR_ATTACHMENT1)
        buf = np.zeros((1, 1), dtype=np.uint32)
        glReadPixels(x, y, 1, 1, GL_RED_INTEGER, GL_UNSIGNED_INT, buf)
        glBindFramebuffer(GL_READ_FRAMEBUFFER, 0)
        pid = int(buf[0, 0])
        if pid <= 0:
            return None
        return pick_pass.get_element(pid)

    def pick_rect(self, pick_pass, x0, y0, x1, y1) -> list:
        if pick_pass is None or self.fbo.id_tex is None:
            return []
        ids = pick_pass.pick_rect(
            x0, y0, x1, y1, self.fbo.fbo, (self.width, self.height),
        )
        result = []
        for pid in ids:
            el = pick_pass.get_element(pid)
            if el is not None:
                result.append(el)
        return result

    def cleanup(self) -> None:
        if self.fbo is not None:
            self.fbo.cleanup()
            self.fbo = None