# ui/inspector/polygon_tabs_panels.py

from __future__ import annotations

from imgui_bundle import imgui

from tools.area_to_frame import AreaToFrame
from domain.element import Polygon, Frame, Line
from ui.base.inspector_panel import InspectorPanel
from ui.base.panel_base import Category
from ui.inspector.polygon.assign_load_tab import AssignLoadTab
from ui.inspector.polygon.frame_assoc_tab import FrameAssocTab
from ui.inspector.polygon.frame_transfer_tab import FrameTransferTab
from ui.inspector.polygon.load_manager_tab import LoadManagerTab
from ui.inspector.polygon.wind_zones_tab import WindZonesTab
from ui.base.inspector_panel import InspectorContext
_SMALL_BUTTON_SIZE = imgui.ImVec2(26, 22)
_ICON_BUTTON_SIZE = imgui.ImVec2(26, 22)


class TopBar:
    selection_commands: tuple[str, ...] = (
        "selection.delete",
        "selection.copy",
        "selection.duplicate",
        "selection.select_all",
    )
    panel_commands: tuple[str, ...] = ()

    def __init__(
        self,
        *,
        domain: str,
        selection_commands: tuple[str, ...] | None = None,
        panel_commands: tuple[str, ...] | None = None,
    ) -> None:
        self.domain = domain
        if selection_commands is not None:
            self.selection_commands = selection_commands
        if panel_commands is not None:
            self.panel_commands = panel_commands

    def draw(self, ctx: InspectorContext) -> None:
        self._draw_selection_info(ctx)
        imgui.same_line()
        self._draw_selection_actions(ctx)
        imgui.same_line()
        self._draw_domain_actions(ctx)

    def _draw_selection_info(self, ctx: InspectorContext) -> None:
        primary = ctx.primary
        if primary is None:
            imgui.text_disabled("Seçim yok")
            return
        label = getattr(primary, "label", "") or f"{type(primary).__name__}"
        uid = getattr(primary, "unique_id", None)
        count = len(ctx.selection)
        suffix = f"  (+{count - 1})" if count > 1 else ""
        imgui.text_colored(
            imgui.ImVec4(0.55, 0.85, 1.0, 1.0),
            f"{label} (id={uid}){suffix}",
        )

    def _draw_selection_actions(self, ctx: InspectorContext) -> None:
        for command_id in self.selection_commands:
            self._draw_command_button(ctx, command_id, size=_ICON_BUTTON_SIZE)

    def _draw_domain_actions(self, ctx: InspectorContext) -> None:
        for command_id in self.panel_commands:
            self._draw_command_button(ctx, command_id, size=_SMALL_BUTTON_SIZE)

    def _draw_command_button(
        self,
        ctx: InspectorContext,
        command_id: str,
        *,
        size: imgui.ImVec2,
    ) -> None:
        command = self._resolve(ctx, command_id)
        if command is None:
            return
        if command.visible is not None and not command.visible(ctx):
            return
        enabled = command.enabled is None or command.enabled(ctx)
        if not enabled:
            imgui.push_style_color(
                imgui.Col_.button, imgui.ImVec4(0.25, 0.25, 0.25, 1.0)
            )
        label = command.icon or command.label
        clicked = imgui.button(f"{label}##{command_id}", size)
        if not enabled:
            imgui.pop_style_color()
        if imgui.is_item_hovered() and command.tooltip:
            imgui.set_tooltip(command.tooltip)
        if clicked and enabled:
            ctx.run(command_id)

    @staticmethod
    def _resolve(ctx: InspectorContext, command_id: str):
        cmds = ctx.commands()
        if cmds is None:
            return None
        return cmds.get(command_id)


class _BasePolygonToolPanel(InspectorPanel):
    """Tek bir poligon aracını bağımsız pencere olarak açan ortak taban."""
    category = Category.DRAW
    context = ("project", "engine", "selection_polygons")
    width = 560
    height = 520
    pos_first_use = (900.0, 120.0)
    preview_flags = {"zones": False, "polygon": True}

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self.project = None
        self.engine = None
        self.selection_polygons: list[Polygon] = []
        self._forced_polygon_id: int = 0
        self.top_bar = TopBar(domain="polygon")

    def open(self, polygon_id: int = 0, **kwargs) -> None:
        self._forced_polygon_id = int(polygon_id) if polygon_id else 0
        super().open(**kwargs)
        self._sync_target_polygon()

    def _on_context_ready(self) -> None:
        self._sync_target_polygon()

    def _sync_target_polygon(self) -> None:
        if self._forced_polygon_id and self.project is not None:
            poly = self.project.math_model.polygons.get(self._forced_polygon_id)
            if poly is not None:
                self._on_selection_changed([poly])
                self._sync_preview()
                return
        polys = [e for e in (self.selection_polygons or []) if isinstance(e, Polygon)]
        if not polys and self.engine is not None:
            sel_mgr = getattr(self.engine, "sel_mgr", None)
            selected = sel_mgr.get_selected() if sel_mgr and hasattr(sel_mgr, "get_selected") else []
            polys = [e for e in selected if isinstance(e, Polygon)]
        self._on_selection_changed(polys)
        self._sync_preview()

    def on_selection_changed(self, selected: list) -> None:
        self._forced_polygon_id = 0
        polys = [e for e in selected if isinstance(e, Polygon)]
        self._on_selection_changed(polys)
        self._sync_preview()

    def _active_polygon(self) -> Polygon | None:
        return self.ctx.primary if isinstance(self.ctx.primary, Polygon) else None

    def _sync_preview(self) -> None:
        renderer = getattr(self.engine, "renderer", None) if self.engine else None
        if renderer is None:
            return
        preview = self.assoc_tab.build_preview()
        renderer.set_assoc_preview(preview)

    def _clear_preview(self) -> None:
        renderer = getattr(self.engine, "renderer", None) if self.engine else None
        if renderer is not None:
            renderer.set_assoc_preview(None)


class FrameAssocPanel(_BasePolygonToolPanel):
    panel_name = "frame_assoc_panel"
    title = "Frame Assoc"
    width = 560
    height = 540

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self.tab = FrameAssocTab()

    def on_selection_changed(self, selected: list) -> None:
        # Açıkken sahneden çubuk seçilirse aktif poligonu bozma
        if self.visible:
            return
        super().on_selection_changed(selected)

    def _release_assoc_mode(self) -> None:
        self._clear_preview()
        if self.engine and getattr(self.engine, "input", None):
            self.engine.input.set_context_pick_handler(None)

    def close(self) -> None:
        self._release_assoc_mode()
        super().close()

    def draw(self) -> None:
        super().draw()
        # Pencere X tuşuyla kapatıldıysa dispatch kilidini anında bırak
        if not self.visible:
            self._release_assoc_mode()

    def _viewport_assoc_click(self, hit_elem, modifiers=None) -> bool:

        poly = self._active_polygon()
        if poly is None or self.project is None or hit_elem is None:
            return False

        frame_uid = None
        if isinstance(hit_elem, Frame):
            frame_uid = int(hit_elem.unique_id)
        elif isinstance(hit_elem, Line) and getattr(hit_elem, "structural_elem", None) is not None:
            frame_uid = int(hit_elem.structural_elem.unique_id)

        if frame_uid is None:
            return False

        service = AreaToFrame(self.project)
        ad = self.project.polygon_analysis_data(poly)
        if frame_uid in ad.associated_frame_ids:
            service.dissociate_frames(poly, [frame_uid])
        else:
            service.associate_frames(poly, [frame_uid])
        self._sync_preview()
        return True

    def draw_content(self) -> None:
        if self.project is None:
            self._release_assoc_mode()
            return
        self.top_bar.draw(self.ctx)
        imgui.separator()
        poly = self._active_polygon()
        if poly is None:
            self._release_assoc_mode()
            imgui.text_disabled("Sahnede bir polygon seçin.")
            return

        if self.engine and getattr(self.engine, "input", None):
            self.engine.input.set_context_pick_handler(self._viewport_assoc_click)

        service = AreaToFrame(self.project)
        if self.tab.draw(self.ctx, poly, service):
            self._sync_preview()


class PolygonAssignLoadPanel(_BasePolygonToolPanel):
    panel_name = "polygon_assign_load"
    title = "Polygon — Yük Ata"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self.tab = AssignLoadTab()

    def draw_content(self) -> None:
        if self.project is None:
            return
        self.top_bar.draw(self.ctx)
        imgui.separator()
        poly = self._active_polygon()
        if poly is None:
            imgui.text_disabled("Sahnede bir polygon seçin.")
            return
        self.tab.draw(self.ctx, poly, AreaToFrame(self.project))


class PolygonLoadManagerPanel(_BasePolygonToolPanel):
    panel_name = "polygon_load_manager"
    title = "Polygon — Yük Yönetimi"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self.tab = LoadManagerTab()

    def draw_content(self) -> None:
        if self.project is None:
            return
        self.top_bar.draw(self.ctx)
        imgui.separator()
        poly = self._active_polygon()
        if poly is None:
            imgui.text_disabled("Sahnede bir polygon seçin.")
            return
        self.tab.draw(self.ctx, poly, AreaToFrame(self.project))


class PolygonWindZonesPanel(_BasePolygonToolPanel):
    panel_name = "polygon_wind_zones"
    title = "Polygon — Rüzgar & Zone"
    preview_flags = {"zones": True, "polygon": True}

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self.tab = WindZonesTab()

    def draw_content(self) -> None:
        if self.project is None:
            return
        self.top_bar.draw(self.ctx)
        imgui.separator()
        poly = self._active_polygon()
        if poly is None:
            imgui.text_disabled("Sahnede bir polygon seçin.")
            return
        self.tab.draw(self.ctx, poly)


class FrameTransferPanel(_BasePolygonToolPanel):
    panel_name = "frame_transfer_panel"
    title = "Polygon — Frame Aktarım"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self.tab = FrameTransferTab()

    def draw_content(self) -> None:
        if self.project is None:
            return
        self.top_bar.draw(self.ctx)
        imgui.separator()
        poly = self._active_polygon()
        if poly is None:
            imgui.text_disabled("Sahnede bir polygon seçin.")
            return
        self.tab.draw(self.ctx, poly, AreaToFrame(self.project))