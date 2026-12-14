# viewport/viewport_panel.py
from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui
import app.commands as cmd
from assets.themes import ICONS

if TYPE_CHECKING:
    from ui.ui_host import UIHost
    from viewport.viewport_manager import ViewportManager


def _vec2(x: float, y: float) -> imgui.ImVec2:
    return imgui.ImVec2(x, y)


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
                 "grid",
                 not bool(getattr(getattr(self.host.app, "engine", None), "show", {}).get("grid", True)),
                 target=name,
             ),
             lambda: bool(getattr(getattr(self.host.app, "engine", None), "show", {}).get("grid", True))),
            ("plane", "plane", "Plane",
             lambda: cmd.ToggleRenderFlag(
                 "plane",
                 not bool(getattr(getattr(self.host.app, "engine", None), "show", {}).get("plane", True)),
                 target=name,
             ),
             lambda: bool(getattr(getattr(self.host.app, "engine", None), "show", {}).get("plane", True))),
            ("render", "render", "Render modu (Shaded / Simple)",
             lambda: cmd.ToggleRenderMode(target=name),
             lambda: bool((self.manager.get(name) is not None)
                          and self.manager.get(name).render_mode == "shaded")),
            ("view_mode", "2d", "2D / 3D",
             lambda: cmd.Toggle2D(target=name),
             lambda: bool((self.manager.get(name) is not None)
                          and self.manager.get(name).is_2d)),
            ("viewport_settings", "settings", "Viewport Ayarları (UCS / Hacim / Filtre)",
             lambda: cmd.OpenPanel(
                 name="schema_panel",
                 kwargs={
                     "target": self.manager.get(name),
                     "title": f"Viewport ({name})",
                     "live": True,
                 },
             ),
             None),
             ("reset_view", "refresh", "Varsayılan Görünüm (Sıfırla)",
             lambda: cmd.ResetViewport(target=name),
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
        win_bg = imgui.get_style_color_vec4(imgui.Col_.window_bg)
        imgui.push_style_color(imgui.Col_.child_bg, win_bg)

    def _pop_toolbar_style(self) -> None:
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

        imgui.separator()
        self._draw_source_buttons()
        imgui.separator()
        self._draw_filter_button()
        self._draw_volume_button()

    def _draw_volume_button(self):
        # Hacim/sınır ayarları
        vp = self.manager.get(self.viewport_name)
        if imgui.button(f"V##vp_volume_{self.viewport_name}",
                        imgui.ImVec2(-1, self._BTN_H)):
            app = getattr(self.host, "app", None)
            if app is not None:
                app.put_command(cmd.OpenPanel(
                    name="schema_panel",
                    kwargs={
                        "target": vp.volume_proxy,
                        "title": f"Hacim ({self.viewport_name})",
                        "live": True,
                    },
                ))
        if imgui.is_item_hovered():
            imgui.set_tooltip("Kesit hacmi / derinlik")
    
    def _draw_source_buttons(self) -> None:
        app = getattr(self.host, "app", None)
        if app is None:
            return
        proj = getattr(app, "current_project", None)
        if proj is None:
            return

        # --- Grid ---
        vp = self.manager.get(self.viewport_name)
        grid_label = "G"
        if vp is not None and vp.source_kind == "grid" and vp.grid_level is not None:
            grid_label = f"{vp.grid_axis.upper()}{vp.grid_level:g}"
        if imgui.button(f"{grid_label}##vp_grid_{self.viewport_name}",
                        imgui.ImVec2(-1, self._BTN_H)):
            imgui.open_popup(f"##vp_grid_popup_{self.viewport_name}")
        if imgui.is_item_hovered():
            imgui.set_tooltip("Grid düzlemi seç")
        if imgui.begin_popup(f"##vp_grid_popup_{self.viewport_name}"):
            planes = self._grid_planes(proj)
            if not planes:
                imgui.text_disabled("Grid yok")
            for axis, level in planes:
                sel = (vp is not None and vp.source_kind == "grid"
                    and vp.grid_axis == axis and vp.grid_level is not None
                    and abs(vp.grid_level - level) < 1e-6)
                if imgui.menu_item(f"{axis.upper()} @ {level:g}", "", sel)[0]:
                    vp.apply_grid_plane(axis, level)
            imgui.end_popup()

        # --- Story ---
        stories = proj.ordered_stories() if hasattr(proj, "ordered_stories") else []
        label = "S"
        if vp is not None and vp.source_kind == "story" and vp.source_story:
            label = vp.source_story[:6]
        if imgui.button(f"{label}##vp_story_{self.viewport_name}",
                        imgui.ImVec2(-1, self._BTN_H)):
            imgui.open_popup(f"##vp_story_popup_{self.viewport_name}")
        if imgui.is_item_hovered():
            imgui.set_tooltip("Kat seç")
        if imgui.begin_popup(f"##vp_story_popup_{self.viewport_name}"):
            if not stories:
                imgui.text_disabled("Story yok")
            for st in stories:
                sel = (vp is not None and vp.source_story == st.name)
                if imgui.menu_item(st.name, f"{st.elevation:g}", sel)[0]:
                    vp.apply_story(st)
            imgui.end_popup()

        # --- Plane ---
        raw_planes = getattr(proj, "planes", None)
        if isinstance(raw_planes, dict):
            plane_items = list(raw_planes.items())                # [(name, Plane), ...]
        else:
            plane_items = []

        label = "P"
        if vp is not None and vp.source_kind == "plane" and vp.source_plane:
            label = str(vp.source_plane)[:6]

        if imgui.button(f"{label}##vp_plane_{self.viewport_name}",
                        imgui.ImVec2(-1, self._BTN_H)):
            imgui.open_popup(f"##vp_plane_popup_{self.viewport_name}")
        if imgui.is_item_hovered():
            imgui.set_tooltip("Düzlem seç")

        if imgui.begin_popup(f"##vp_plane_popup_{self.viewport_name}"):
            if not plane_items:
                imgui.text_disabled("Plane yok")
            for name, plane in plane_items:
                name_str = str(getattr(plane, "name", name) or name)
                sel = (vp is not None and vp.source_plane == name_str)
                if imgui.menu_item(name_str, "", sel)[0]:
                    if vp is not None:
                        plane.apply_to_viewport(vp)              # ← doğru çağrı
                        if hasattr(vp, "source_kind"):
                            vp.source_kind = "plane"
                        if hasattr(vp, "source_plane"):
                            vp.source_plane = name_str
                    imgui.close_current_popup()
            imgui.end_popup()
        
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

    def _grid_planes(self, proj):
        grid = getattr(proj, "grid", None)
        if grid is None:
            return []
        xs = sorted(set(grid.x_coords))
        ys = sorted(set(grid.y_coords))
        zs = sorted(set(grid.z_coords)) or [0.0]
        out = []
        if xs and ys:
            out += [("xy", float(z)) for z in zs]
        if xs and zs:
            out += [("xz", float(y)) for y in ys]
        if ys and zs:
            out += [("yz", float(x)) for x in xs]
        return out

    def _section_cut_to_plane(self, sc, proj):
        if sc is None:
            return None
        from domain.plane import Plane
        quad = getattr(sc, "quad", None)
        pts = getattr(quad, "points", None) if quad is not None else None
        if not pts or len(pts) < 3:
            return None
        plane = Plane.from_3_points(pts[0], pts[1], pts[2])
        us, vs = [], []
        for p in pts:
            u, v = plane.to_2d(p)
            us.append(u); vs.append(v)
        plane.set_bounds(min(us), max(us), min(vs), max(vs))
        return plane

    def _draw_filter_button(self) -> None:
        vp = self.manager.get(self.viewport_name)
        if vp is None:
            return
        f = vp.element_filter
        active = f is not None and not f.is_empty()
        if active:
            imgui.push_style_color(imgui.Col_.button,
                                imgui.get_style_color_vec4(imgui.Col_.button_active))
        if imgui.button(f"F##vp_filter_{self.viewport_name}",
                        imgui.ImVec2(-1, self._BTN_H)):
            app = getattr(self.host, "app", None)
            if app is not None:
                app.put_command(cmd.OpenPanel(
                    name="schema_panel",
                    kwargs={
                        "target": vp.filter_proxy,
                        "title": f"Filtre ({self.viewport_name})",
                        "live": True,
                    },
                ))
        if active:
            imgui.pop_style_color()
        if imgui.is_item_hovered():
            imgui.set_tooltip("Eleman filtresi (schema panel)")
            
    # ------------------------------------------------------------------
    def _close(self) -> None:
        self.manager.remove_viewport(self.viewport_name)
        self.host.on_viewport_panel_closed(self)