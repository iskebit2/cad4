# ui/ui_host.py
from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Callable

from imgui_bundle import imgui

import app.commands as cmd
from app.commands.registry import get_registry
from app.services.toolbar_builder import ToolbarBuilder
from app.settings.layout_store import LayoutStore
from app.settings.shortcut_store import ShortcutStore
from assets.themes import _apply_dark_theme, _load_fonts
from logging_config import CadLogger
from ui.context_menu import ContextMenuManager
from ui.context_resolvers import resolve_context
from ui.inspector.schemas import CatalogAdapter
from ui.widgets.file_dialog import ImGuiFileDialog
from ui.widgets.status_bar import StatusBar
from ui.widgets.toolbar import Toolbar
from ui.widgets.viewport_view_dialog import ViewportViewDialog
from viewport.viewport_panel import ViewportPanel

if TYPE_CHECKING:
    from app.cad_app import CadApp

logger = CadLogger.get(__name__)


class UIHost:
    """Orkestratör: panelleri çizer, olayları dağıtır, servisleri çağırır.
    İş mantığı servislerde; viewport oluşturma ViewService'te, girdi köprüsü InputService'te.
    """

    def __init__(self, app: CadApp):
        self.app = app
        self.toolbar: Toolbar | None = None
        self.status_bar = StatusBar()
        self.file_dialog: ImGuiFileDialog | None = None
        self.viewport_view_dialog: ViewportViewDialog | None = None
        self.inspector = None
        self.context_menu = ContextMenuManager(self.app)

        self._is_resetting = False
        self._viewport_panels: list[ViewportPanel] = []
        self._last_active_viewport_name: str | None = None
        self._initialized = False
        self._last_selection_ids: tuple[int, ...] = ()

    # ------------------------------------------------------------------
    # Yaşam döngüsü
    # ------------------------------------------------------------------
    def init_context(self) -> None:
        imgui.create_context()
        io = imgui.get_io()
        io.config_flags |= imgui.ConfigFlags_.docking_enable
        io.config_windows_move_from_title_bar_only = True
        _load_fonts(font_size=16)
        _apply_dark_theme()

    def on_engine_ready(self) -> None:
        if self._initialized:
            return
        app = self.app
        if app.engine is not None and app.engine.input is not None:
            io = imgui.get_io()
            app.engine.input.set_capture_callbacks(
                mouse_fn=lambda: bool(io.want_capture_mouse),
                keyboard_fn=lambda: bool(io.want_text_input),
            )

        reg = app.panel_registry
        self.file_dialog = ImGuiFileDialog()
        self.viewport_view_dialog = ViewportViewDialog(app)

        self.inspector = reg.instance("inspector_panel") if reg is not None else None
        if self.inspector is not None:
            self.inspector.set_catalog(CatalogAdapter(app))
            self.inspector.set_selection([])

        shortcut_store = getattr(app, "shortcut_store", None) or ShortcutStore()
        app.shortcut_store = shortcut_store

        cmd_reg = getattr(app, "command_registry", None) or get_registry()
        app.command_registry = cmd_reg

        # kısayolları bağla
        from app.input_bindings import apply_shortcuts
        dropped = apply_shortcuts(
            engine_input=app.engine.input,
            command_queue=app.put_command,
            registry=cmd_reg,
            shortcut_store=shortcut_store,
        )
        if dropped:
            logger.warning("[Shortcuts] Bağlanamayan: %s", dropped)
            
        builder = ToolbarBuilder(
            cmd_registry=cmd_reg,
            panel_registry=reg,
            layout_store=LayoutStore(),
            shortcut_store=shortcut_store,
        )
        self.toolbar = Toolbar(
            put_command=app.put_command,
            builder=builder,
            app_getter=lambda: self.app,
        )
        self.status_bar.icon_mgr = self.toolbar.icon_mgr

        self._ensure_default_viewport()
        self._initialized = True
        logger.info("[UIHost] Hazır (%d panel)", len(reg.all()) if reg is not None else 0)

    def shutdown(self) -> None:
        self._viewport_panels.clear()
        self._last_active_viewport_name = None
        self._initialized = False

    # ------------------------------------------------------------------
    # Çizim
    # ------------------------------------------------------------------
    def draw_frame(self, dt: float) -> None:
        if not self._initialized:
            if self.app.engine is not None:
                self.on_engine_ready()
            if not self._initialized:
                return
        # s = imgui.get_style()
        # print("STYLE:", s.window_padding.x, s.window_padding.y, s.frame_padding.x, s.frame_padding.y, flush=True)

        self._draw_dock_space()

        ps = self.app.project_service
        proj = ps.project if ps is not None else None
        if self.toolbar is not None and proj is not None:
            self.toolbar.draw(
                model_text=ps.model_text,
                current_unit=proj.unit_system,
                project=proj,
            )

        self._draw_marquee_overlays()
        if self.file_dialog is not None:
            self.file_dialog.draw()
        if self.viewport_view_dialog is not None:
            self.viewport_view_dialog.draw()

        eng = self.app.engine
        sel_mgr = getattr(eng, "sel_mgr", None) if eng is not None else None
        if sel_mgr is not None:
            selected = list(sel_mgr.get_selected())
            cur_ids = tuple(getattr(e, "unique_id", id(e)) for e in selected)
            if cur_ids != self._last_selection_ids:
                self._last_selection_ids = cur_ids
                self.on_selection_changed(selected)

        for vp_panel in list(self._viewport_panels):
            vp_panel.draw()

        if self.app.panel_registry is not None:
            for _spec, panel in self.app.panel_registry.visible_instances():
                if panel is self.inspector:
                    continue
                panel.draw()

        if self.inspector is not None and getattr(self.inspector, "visible", True):
            self.inspector.draw()

        self._forward_viewport_mouse_events()
        self.status_bar.draw(app=self.app)

    def _draw_dock_space(self) -> None:
        viewport = imgui.get_main_viewport()
        quick_h = self.toolbar._quick_bar_height if self.toolbar is not None else 0.0
        work_pos = imgui.ImVec2(viewport.work_pos.x, viewport.work_pos.y + quick_h)
        work_size = imgui.ImVec2(
            viewport.work_size.x,
            max(1.0, viewport.work_size.y - quick_h - self.status_bar.height),
        )
        imgui.set_next_window_pos(work_pos)
        imgui.set_next_window_size(work_size)
        imgui.push_style_var(imgui.StyleVar_.window_rounding, 0.0)
        imgui.push_style_var(imgui.StyleVar_.window_border_size, 0.0)
        imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(0.0, 0.0))
        flags = (
            imgui.WindowFlags_.no_title_bar
            | imgui.WindowFlags_.no_collapse
            | imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.no_bring_to_front_on_focus
            | imgui.WindowFlags_.no_nav_focus
            | imgui.WindowFlags_.no_docking
            | imgui.WindowFlags_.no_background
        )
        imgui.begin("##DockSpace", None, flags)
        imgui.pop_style_var(3)
        imgui.dock_space(imgui.get_id("DockSpace"))
        self.context_menu.render()
        imgui.end()

    # ------------------------------------------------------------------
    # Viewport panel orkestrasyonu (oluşturma YOK)
    # ------------------------------------------------------------------
    def on_viewport_created(self, viewport_name: str) -> None:
        if any(p.viewport_name == viewport_name for p in self._viewport_panels):
            return
        vm = self.app.viewport_manager
        if vm is None or vm.get(viewport_name) is None:
            return
        self._viewport_panels.append(ViewportPanel(self, viewport_name, vm))

    def open_viewport_panel(self, viewport_name: str) -> None:
        self.on_viewport_created(viewport_name)

    def _ensure_default_viewport(self) -> None:
        name = self.app.view_service.ensure_default_viewport()
        if name is not None:
            self.on_viewport_created(name)

    def on_viewport_panel_closed(self, panel: ViewportPanel) -> None:
        if panel in self._viewport_panels:
            self._viewport_panels.remove(panel)
        if self._last_active_viewport_name == panel.viewport_name:
            self._last_active_viewport_name = None

    def close_all_viewports(self) -> None:
        self.app.view_service.close_all_viewports()
        self._viewport_panels.clear()
        self._last_active_viewport_name = None

    # ------------------------------------------------------------------
    # Girdi köprüsü — mantık InputService'te
    # ------------------------------------------------------------------
    def _forward_viewport_mouse_events(self) -> None:
        self._last_active_viewport_name = self.app.input_service.forward_viewport_pointer(
            self._viewport_panels,
            self._last_active_viewport_name,
        )

    # ------------------------------------------------------------------
    # Çizim yardımcıları (UI işi)
    # ------------------------------------------------------------------
    def _draw_marquee_overlays(self) -> None:
        eng = self.app.engine
        marquee = getattr(eng, "marquee", None) if eng else None
        if not marquee or not marquee.is_active:
            return
        coords = marquee.get_box_coords()
        if not coords:
            return
        panel = next(
            (p for p in self._viewport_panels if p.viewport_name == marquee.viewport_name),
            None,
        )
        if not panel:
            return
        x1, y1, x2, y2 = coords
        min_x, max_x = min(x1, x2), max(x1, x2)
        min_y, max_y = min(y1, y2), max(y1, y2)
        item_min = panel._item_min
        p0 = imgui.ImVec2(item_min.x + min_x, item_min.y + min_y)
        p1 = imgui.ImVec2(item_min.x + max_x, item_min.y + max_y)
        is_crossing = x2 < x1
        fill_color = (
            imgui.ImVec4(0.20, 0.85, 0.20, 0.22)
            if is_crossing
            else imgui.ImVec4(0.20, 0.50, 0.95, 0.22)
        )
        border_color = (
            imgui.ImVec4(0.30, 1.00, 0.30, 0.95)
            if is_crossing
            else imgui.ImVec4(0.40, 0.75, 1.00, 0.95)
        )
        draw_list = imgui.get_foreground_draw_list()
        draw_list.add_rect_filled(p0, p1, imgui.get_color_u32(fill_color))
        draw_list.add_rect(p0, p1, imgui.get_color_u32(border_color))

    # ------------------------------------------------------------------
    # Olay dağıtıcısı (panellere/status bar'a)
    # ------------------------------------------------------------------
    def notify_key(self, key: int, action: int, mods: int) -> None:
        self.status_bar.notify_key(key, action, mods)

    def log_command_result(self, text: str, level: str = "info") -> None:
        reg = getattr(self.app, "panel_registry", None)
        panel = reg.instance("command_panel") if reg is not None else None
        if panel is not None and hasattr(panel, "append_result"):
            panel.append_result(text, level=level)
        self.status_bar.notify_command(text)

    def prepare_panel(self, name: str, panel: Any) -> None:
        reg = getattr(self.app, "panel_registry", None)
        entry = reg.get(name) if reg is not None else None
        if entry is None:
            return
        context = resolve_context(self, self.app, entry.context)
        setter = getattr(panel, "set_context", None)
        if callable(setter):
            setter(context)

    def on_project_changed(self) -> None:
        if self._initialized:
            self._ensure_default_viewport()
        if self.inspector is not None:
            self.inspector.set_catalog(CatalogAdapter(self.app))
        self._dispatch_hook("on_project_changed")

    def on_unit_changed(self) -> None:
        if self.inspector is not None:
            self.inspector.set_catalog(CatalogAdapter(self.app))
        self._dispatch_hook("on_unit_changed")

    def on_wind_analysis_done(self, key: str) -> None:
        self._dispatch_hook("on_wind_analysis_done", key)

    def on_selection_changed(self, selected: list) -> None:
        selected = list(selected or [])
        self._last_selection_ids = tuple(getattr(e, "unique_id", id(e)) for e in selected)
        self.status_bar.notify_selection(selected)
        if self.inspector is not None:
            self.inspector.set_selection(selected)
        reg = getattr(self.app, "panel_registry", None)
        if reg is None:
            return
        for _spec, instance in reg.all_instances():
            if instance is self.inspector:
                continue
            hook = getattr(instance, "on_scene_selection_changed", None) or getattr(
                instance, "on_selection_changed", None
            )
            if callable(hook):
                hook(selected)

    def _dispatch_hook(self, hook_name: str, *args) -> None:
        reg = getattr(self.app, "panel_registry", None)
        if reg is None:
            return
        for _spec, instance in reg.all_instances():
            hook = getattr(instance, hook_name, None)
            if callable(hook):
                hook(*args)

    # ------------------------------------------------------------------
    # Sıfırlama: panel kısmı burada, sahne kısmı ViewService.reset_scene
    # ------------------------------------------------------------------
    def reset_all(self) -> None:
        logger.debug(f"[UI] ui reset_all:")
        if self._is_resetting:
            return
        self._is_resetting = True
        try:
            reg = getattr(self.app, "panel_registry", None)
            logger.debug(f"[UI] after reg")
            # if reg is not None:
            #     for spec, panel in reg.all_instances():
            #         logger.debug(f"[UI] spec: {panel}")
            #         if spec.name == "inspector_panel":
            #             continue
            #         reset = getattr(panel, "reset", None)
            #         if callable(reset):
            #             reset()
            #             continue
            #         if getattr(panel, "visible", False) and hasattr(panel, "close"):
            #             panel.close()
            #         else:
            #             panel.visible = False
            logger.debug(f"[UI] inspector:")
            if self.inspector is not None:
                logger.debug(f"[UI] inspector set_selection:")
                self.inspector.set_selection([])

            logger.debug(f"[UI] reset_scene")
            self.app.view_service.reset_scene()
            self._viewport_panels.clear()
            self._last_active_viewport_name = None
            logger.debug(f"[UI] _ensure_default_viewport")
            self._ensure_default_viewport()
            self.app.put_command(cmd.ClearSelection())
        finally:
            self._is_resetting = False

    # ------------------------------------------------------------------
    # Dosya diyalogları (UI)
    # ------------------------------------------------------------------
    def open_open_dialog(self, on_select: Callable[[str], None] | None = None) -> None:
        if self.file_dialog is not None:
            cb = on_select or (lambda p: self.app.put_command(cmd.OpenProject(p)))
            self.file_dialog.open(
                mode="open",
                filters=[".cd4"],
                title="Proje Aç",
                initial_dir=os.getcwd(),
                on_select=cb,
            )

    def open_save_dialog(self, on_select: Callable[[str], None] | None = None) -> None:
        if self.file_dialog is not None:
            cb = on_select or (lambda p: self.app.put_command(cmd.SaveProjectAs(p)))
            self.file_dialog.open(
                mode="save",
                filters=[".cd4"],
                title="Projeyi Kaydet",
                initial_dir=os.getcwd(),
                default_name="model.cd4",
                on_select=cb,
            )

    def open_export_dialog(
        self,
        on_select: Callable[[str], None],
        default_name: str,
        ext: str,
        title: str = "Dışa Aktar",
    ) -> None:
        if self.file_dialog is not None:
            self.file_dialog.open(
                mode="save",
                filters=[ext],
                title=title,
                initial_dir=os.getcwd(),
                default_name=default_name,
                on_select=on_select,
            )

    def get_panel(self, name: str):
        reg = getattr(self.app, "panel_registry", None)
        return reg.instance(name) if reg is not None else None