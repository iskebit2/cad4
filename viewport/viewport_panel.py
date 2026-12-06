# viewport/viewport_panel.py
from __future__ import annotations

from typing import TYPE_CHECKING

from ui.helpers.schemas import viewport_ucs_schema, viewport_volume_schema, viewport_filter_schema
from imgui_bundle import imgui
import app.commands as cmd
from assets.themes import ICONS
from ui.panels.viewport_view_dialog import ViewportViewDialog

if TYPE_CHECKING:
    from ui.ui_host import UIHost
    from viewport.viewport_manager import ViewportManager


def _vec2(x: float, y: float) -> imgui.ImVec2:
    return imgui.ImVec2(x, y)


def _v4(r: float, g: float, b: float, a: float = 1.0) -> imgui.ImVec4:
    return imgui.ImVec4(r, g, b, a)


def _rgb(hex_color: int, alpha: float = 1.0) -> imgui.ImVec4:
    return imgui.ImVec4(
        ((hex_color >> 16) & 255) / 255.0,
        ((hex_color >> 8) & 255) / 255.0,
        (hex_color & 255) / 255.0,
        alpha,
    )


class ViewportPanel:
    _MIN_W = 64
    _MIN_H = 64
    _TOOLBAR_W = 28
    _BTN_H = 28
    _SPACING = 1

    def __init__(self, host: "UIHost", viewport_name: str,
                 manager: "ViewportManager") -> None:
        self.host = host
        self.viewport_name = viewport_name
        self.manager = manager
        self.title = f"Viewport: {viewport_name}"
        self.visible = True
        self._is_hovered = False
        self._item_min = imgui.ImVec2(0.0, 0.0)
        self._item_size = imgui.ImVec2(0.0, 0.0)

        name = self.viewport_name
        vp = self.manager.get(name)

        def _open_schema(schema, title_suffix: str, proxy_attr: str):
            """Butona basıldığında komut üretir; hedefi (proxy'yi) o an çeker."""
            def _factory():
                current = self.manager.get(name)
                if current is None:
                    return None
                target = getattr(current, proxy_attr, None)
                if target is None:
                    return None
                return cmd.OpenPanel(
                    name="schema_panel",
                    kwargs={
                        "target": target,
                        "schema": schema,
                        "title": f"{title_suffix} ({name})",
                        "live": False,
                    },
                )
            return _factory

        self._buttons = [
            ("fit", "fit", "Fit",
             lambda: cmd.FitView(target=name),
             None),
            ("zoom_extents", "zoom", "Zoom Extents",
             lambda: cmd.ZoomExtents(target=name),
             None),
            ("axes", "axes", "Yerel Eksenler",
             lambda: cmd.ToggleLocalAxes(target=name),
             lambda: bool(getattr(getattr(self.host.app, "engine", None), "scene", None)
                          and self.host.app.engine.scene.show_local_axes)),
            ("grid", "grid", "Grid",
             lambda: cmd.ToggleRenderFlag(
                 "grid", not bool(self.host.app.engine.show.get("grid", True))),
             lambda: bool(self.host.app.engine.show.get("grid", True))),
            ("plane", "plane", "Plane",
             lambda: cmd.ToggleRenderFlag(
                 "plane", not bool(self.host.app.engine.show.get("plane", True))),
             lambda: bool(self.host.app.engine.show.get("plane", True))),
            ("render", "render", "Render modu",
             lambda: cmd.ToggleRenderMode(target=name),
             lambda: False),
            ("view_mode", "2d", "2D / 3D",
             lambda: cmd.Toggle2D(target=name),
             lambda: bool((self.manager.get(name) is not None)
                          and self.manager.get(name).is_2d)),
            ("ucs_panel", "axes", "UCS / Plan",
             _open_schema(viewport_ucs_schema, "UCS", "ucs_proxy"),
             None),
            ("volume_panel", "plane", "Hacim / Clip",
             _open_schema(viewport_volume_schema, "Hacim", "volume_proxy"),
             None),
            ("filter_panel", "command", "Eleman Filtresi",
             _open_schema(viewport_filter_schema, "Filtre", "filter_proxy"),
             None),
        ]
    # ------------------------------------------------------------------
    def _emit(self, command) -> None:
        if command is None:
            return
        app = getattr(self.host, "app", None)
        if app is None:
            return
        self._make_active()
        app.put_command(command)

    def _make_active(self) -> None:
        mgr = self.manager
        if mgr.get(self.viewport_name) is None:
            return
        mgr.set_active(self.viewport_name)

    # ------------------------------------------------------------------
    def draw(self) -> None:
        vp = self.manager.get(self.viewport_name)
        if vp is None:
            return

        flags = (
            imgui.WindowFlags_.no_scrollbar
            | imgui.WindowFlags_.no_scroll_with_mouse
        )
        # Sadece bu viewport penceresinin iç boşluğunu sıfırla (begin öncesi push, hemen sonrası pop)
        imgui.push_style_var(imgui.StyleVar_.window_padding, _vec2(0.0, 0.0))
        expanded, p_open = imgui.begin(
            f"{self.title}###vp_{self.viewport_name}", True, flags
        )
        imgui.pop_style_var(1)

        try:
            avail = imgui.get_content_region_avail()
            avail_w, content_h = avail.x, avail.y

            if imgui.is_window_hovered() or imgui.is_window_focused():
                self._make_active()
            if not p_open:
                self._close()
                return
            if not expanded:
                self._is_hovered = False
                return

            # Lokal stil yalnızca toolbar child penceresine uygulanır
            self._push_toolbar_style()
            try:
                if imgui.begin_child(
                    f"##vp_toolbar_{self.viewport_name}",
                    imgui.ImVec2(self._TOOLBAR_W, content_h),
                    imgui.ChildFlags_.none,
                    imgui.WindowFlags_.no_scrollbar,
                ):
                    self._draw_toolbar()
                imgui.end_child()
            finally:
                self._pop_toolbar_style()

            imgui.same_line(spacing=0.0)
            content_w = max(self._MIN_W, int(avail_w - self._TOOLBAR_W))

            # Render görüntüsü child penceresi kendi izole stiliyle çizilir
            imgui.push_style_var(imgui.StyleVar_.window_padding, _vec2(0.0, 0.0))
            try:
                if imgui.begin_child(
                    f"##vp_content_{self.viewport_name}",
                    imgui.ImVec2(content_w, content_h),
                    imgui.ChildFlags_.none,
                ):
                    self._draw_image(vp)
                imgui.end_child()
            finally:
                imgui.pop_style_var(1)
        finally:
            imgui.end()

    # ------------------------------------------------------------------
    def _push_toolbar_style(self) -> None:
        imgui.push_style_var(imgui.StyleVar_.window_padding, _vec2(0.0, 0.0))
        imgui.push_style_var(imgui.StyleVar_.frame_padding, _vec2(0.0, 0.0))
        imgui.push_style_var(imgui.StyleVar_.item_spacing, _vec2(0.0, self._SPACING))
        imgui.push_style_var(imgui.StyleVar_.child_border_size, 0.0)
        # Tema'daki window_bg rengini okuyarak senkron kal
        win_bg = imgui.get_style_color_vec4(imgui.Col_.window_bg)
        imgui.push_style_color(imgui.Col_.child_bg, win_bg)

    def _pop_toolbar_style(self) -> None:
        imgui.pop_style_color(1)
        imgui.pop_style_var(4)

    # ------------------------------------------------------------------
    def _push_style(self) -> None:
        imgui.push_style_var(imgui.StyleVar_.window_padding, _vec2(0, 0))
        imgui.push_style_var(imgui.StyleVar_.cell_padding, _vec2(0, 0))
        imgui.push_style_var(imgui.StyleVar_.frame_padding, _vec2(0, 0))
        imgui.push_style_var(imgui.StyleVar_.item_spacing, _vec2(0, self._SPACING))
        imgui.push_style_color(imgui.Col_.child_bg, _rgb(0x20242B))

    def _pop_style(self) -> None:
        imgui.pop_style_color(1)
        imgui.pop_style_var(4)

    # ------------------------------------------------------------------
    def _draw_toolbar(self) -> None:
        for key, icon_key, tooltip, cmd_factory, active in self._buttons:
            icon = ICONS.get(icon_key, ICONS.get("add", "?"))
            try:
                is_active = bool(active()) if active is not None else False
            except Exception:
                is_active = False

            if is_active:
                imgui.push_style_color(imgui.Col_.button, imgui.get_style_color_vec4(imgui.Col_.button_active))
                imgui.push_style_color(imgui.Col_.button_hovered, imgui.get_style_color_vec4(imgui.Col_.button_hovered))
                imgui.push_style_color(imgui.Col_.button_active, imgui.get_style_color_vec4(imgui.Col_.button_active))
                pushed = 3
            else:
                imgui.push_style_color(imgui.Col_.button, imgui.get_style_color_vec4(imgui.Col_.window_bg))
                pushed = 1

            clicked = imgui.button(
                f"{icon}##vp_tb_{self.viewport_name}_{key}",
                imgui.ImVec2(-1, self._BTN_H),
            )

            if imgui.is_item_hovered():
                imgui.set_tooltip(tooltip)

            if pushed:
                imgui.pop_style_color(pushed)

            if clicked and cmd_factory is not None:
                self._emit(cmd_factory())

    # ------------------------------------------------------------------
    def _draw_image(self, vp) -> None:
        avail = imgui.get_content_region_avail()
        w = int(avail.x)
        h = int(avail.y)
        if w < self._MIN_W or h < self._MIN_H:
            w = max(self._MIN_W, vp.width)
            h = max(self._MIN_H, vp.height)
        if w < 8 or h < 8:
            return

        # DPI ölçeklemesi: ImGui Bundle'da display_framebuffer_scale
        scale = 1.0
        io = imgui.get_io()
        fb = getattr(io, "display_framebuffer_scale", None)
        if fb is not None:
            scale = float(getattr(fb, "x", 1.0)) or 1.0

        vp.resize(int(w * scale), int(h * scale))

        imgui.image(
            imgui.ImTextureRef(vp.texture_id()),
            imgui.ImVec2(float(w), float(h)),
            imgui.ImVec2(0.0, 1.0),
            imgui.ImVec2(1.0, 0.0),
        )
        self._item_min = imgui.get_item_rect_min()
        self._item_size = imgui.get_item_rect_size()
        self._is_hovered = imgui.is_item_hovered()

    # ------------------------------------------------------------------
    def _close(self) -> None:
        self.manager.remove_viewport(self.viewport_name)
        self.host.on_viewport_panel_closed(self)