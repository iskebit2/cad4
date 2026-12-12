# viewport/viewport_manager.py
from __future__ import annotations

from domain.ucs import UCS
from viewport.viewport import ViewVolume, Viewport, ViewportRenderKind, VolumeClipMode


class ViewportManager:
    def __init__(self, engine) -> None:
        self.engine = engine
        self.viewports: dict[str, Viewport] = {}
        self.active_name: str | None = None
        self._counter = 0

    def create_viewport(
        self,
        name=None,
        width=800,
        height=600,
        preset=None,
        ucs=None,
        volume=None,
        element_filter=None,
        is_2d=False,
        render_kind: ViewportRenderKind | str = ViewportRenderKind.ALL,
        render_mode: str | None = None,
        show_overrides: dict[str, bool] | None = None,
    ) -> Viewport:
        if name is None:
            self._counter += 1
            name = f"Viewport {self._counter}"
        if name in self.viewports:
            raise ValueError(f"Viewport zaten var: {name}")

        if preset and ucs is None:
            ucs = UCS.from_preset(preset)
            if (preset or "").strip().lower() in (
                "xy", "xz", "yz", "top", "front", "right", "side", "plan",
            ):
                is_2d = True

        vp = Viewport(
            name=name,
            width=width,
            height=height,
            ucs=ucs,
            volume=volume,
            element_filter=element_filter,
            is_2d=is_2d,
            render_kind=render_kind,
            render_mode=render_mode,
            show_overrides=show_overrides,
        )
        if preset:
            vp.camera.set_view_preset(preset)

        self.viewports[name] = vp
        self.active_name = name

        eng = self.engine
        b = eng._combined_bounds() if eng else None
        if ucs is not None or volume is not None or preset:
            vp.focus_on_volume(
                fallback_center=b.center if b is not None else None,
                fallback_radius=float(b.size) if b is not None else 2000.0,
            )
        elif b is not None:
            vp.camera.update_bounds(b.center, b.size)
            vp.camera.focus_on_model()

        return vp

    def create_grid_viewport(
        self,
        axis,
        ordinate,
        label=None,
        depth_minus=100.0,
        depth_plus=100.0,
        is_2d=True,
        render_kind: ViewportRenderKind | str = ViewportRenderKind.ALL,
        clip_mode: VolumeClipMode = VolumeClipMode.CLIP,
    ) -> Viewport:
        ax = axis.strip().lower()
        if ax == "x":
            ucs = UCS.from_axes((ordinate, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        elif ax == "y":
            ucs = UCS.from_axes((0.0, ordinate, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        else:
            ucs = UCS.from_axes((0.0, 0.0, ordinate), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))

        volume = ViewVolume(depth_minus=depth_minus, depth_plus=depth_plus, mode=clip_mode)
        base = label or f"{ax.upper()}={ordinate:g}"
        name = self.next_name(base)
        return self.create_viewport(
            name=name,
            ucs=ucs,
            volume=volume,
            is_2d=is_2d,
            render_kind=render_kind,
        )

    def create_shaded_viewport(
        self,
        name: str | None = None,
        preset: str = "iso",
        ucs=None,
        volume=None,
        element_filter=None,
    ) -> Viewport:
        """Yalnızca MathModel (Node, Frame, Area, Link) çizen shaded analiz viewport'u açar."""
        vp_name = self.next_name(name or "3D Shaded")
        return self.create_viewport(
            name=vp_name,
            preset=preset,
            ucs=ucs,
            volume=volume,
            element_filter=element_filter,
            is_2d=False,
            render_kind=ViewportRenderKind.MATH_MODEL,
            render_mode="shaded",
        )

    def next_name(self, base: str) -> str:
        if base not in self.viewports:
            return base
        n = 1
        while f"{base} {n}" in self.viewports:
            n += 1
        return f"{base} {n}"

    def remove_viewport(self, name: str) -> bool:
        vp = self.viewports.pop(name, None)
        if vp is None:
            return False
        renderer = getattr(self.engine, "renderer", None)
        if renderer is not None:
            renderer.remove_viewport(name)
        vp.cleanup()
        if self.active_name == name:
            self.active_name = next(iter(self.viewports), None)
        return True

    def get(self, name: str) -> Viewport | None:
        return self.viewports.get(name)

    @property
    def active(self) -> Viewport | None:
        if self.active_name is None:
            return None
        return self.viewports.get(self.active_name)

    def set_active(self, name: str) -> None:
        if name in self.viewports:
            self.active_name = name

    def invalidate_all(self) -> None:
        for vp in self.viewports.values():
            vp.invalidate()

    def render_all(self) -> None:
        eng = self.engine
        if eng is None:
            return
        math_model = getattr(eng, "math_model", None)
        scene = getattr(eng, "scene", None)
        for vp in self.viewports.values():
            if not vp.visible:
                continue
            vp.rebuild_visible_ids(math_model, scene)
            eng.render_viewport(vp)

    def cleanup(self) -> None:
        renderer = getattr(self.engine, "renderer", None)
        for name, vp in list(self.viewports.items()):
            if renderer is not None:
                renderer.remove_viewport(name)
            vp.cleanup()
        self.viewports.clear()
        self.active_name = None