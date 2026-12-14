# viewport/viewport.py
from __future__ import annotations

from dataclasses import dataclass, field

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

from app.services.viewport_services import ViewVolume, ViewportFilterProxy, ViewportRenderKind, ViewportUCSProxy, ViewportVolumeProxy, VolumeClipMode
from core.camera import Camera
from render.offscreen_fbo import OffscreenFBO
from tools.filter_query import ElementFilterQuery, ModelFilterEngine
from domain.ucs import UCS as ViewUCS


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