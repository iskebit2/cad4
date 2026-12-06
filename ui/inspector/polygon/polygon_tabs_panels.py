# ui/inspector/polygon/polygon_tabs_panels.py
from __future__ import annotations

from imgui_bundle import imgui

from app.settings.categories import Category
from domain.element import Point, Line, Polygon
from tools.area_to_frame import AreaToFrame
from ui.base.inspector_panel import InspectorPanel
from ui.inspector.polygon.assign_load_tab import AssignLoadTab
from ui.inspector.polygon.frame_assoc_tab import FrameAssocTab
from ui.inspector.polygon.frame_transfer_tab import FrameTransferTab
from ui.inspector.polygon.geometry_tab import GeometryTab
from ui.inspector.polygon.load_manager_tab import LoadManagerTab
from ui.inspector.polygon.wind_zones_tab import WindZonesTab


class _PolygonTabPanelBase(InspectorPanel):
    context = ("project", "engine", "selection_polygons")
    width = 560
    height = 620
    pos_first_use = (900.0, 100.0)
    _polygon_id: int = 0

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self.project = None
        self.engine = None
        self.selection_polygons: list[Polygon] = []

    def open(self, polygon_id: int = 0, **kwargs) -> None:
        super().open(**kwargs)
        if polygon_id:
            self._polygon_id = int(polygon_id)
        elif self.selection_polygons:
            self._polygon_id = int(self.selection_polygons[0].unique_id)

    def _polygon(self) -> Polygon | None:
        if not self.project or not self._polygon_id:
            return None
        return self.project.math_model.polygons.get(self._polygon_id)

    def _service(self) -> AreaToFrame | None:
        if self.project is None:
            return None
        return AreaToFrame(self.project)

    def draw_content(self) -> None:
        poly = self._polygon()
        if poly is None:
            imgui.text_disabled("Polygon bulunamadı. Lütfen bir polygon seçin.")
            return
        service = self._service()
        if service is None:
            return
        self._draw_tab(self.ctx, poly, service)

    def _draw_tab(self, ctx, poly, service) -> None:
        raise NotImplementedError


class FrameAssocPanel(_PolygonTabPanelBase):
    panel_name = "frame_assoc_panel"
    title = "Frame İlişkileri"
    category = Category.DRAW
    menu_label = "Frame Assoc"
    icon = "link"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self._tab = FrameAssocTab()

    def _draw_tab(self, ctx, poly, service) -> None:
        if self._tab.draw(ctx, poly, service):
            renderer = getattr(self.engine, "renderer", None) if self.engine else None
            if renderer is not None:
                renderer.set_assoc_preview(self._tab.build_preview())

    def close(self) -> None:
        renderer = getattr(self.engine, "renderer", None) if self.engine else None
        if renderer is not None:
            renderer.set_assoc_preview(None)
        super().close()


class AssignLoadPanel(_PolygonTabPanelBase):
    panel_name = "assign_load_panel"
    title = "Yük Ata"
    category = Category.DRAW
    menu_label = "Yük Ata"
    icon = "plus"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self._tab = AssignLoadTab()

    def _draw_tab(self, ctx, poly, service) -> None:
        self._tab.draw(ctx, poly, service)


class LoadManagerPanel(_PolygonTabPanelBase):
    panel_name = "load_manager_panel"
    title = "Yük Yönetimi"
    category = Category.DRAW
    menu_label = "Yük Yönetimi"
    icon = "list"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self._tab = LoadManagerTab()

    def _draw_tab(self, ctx, poly, service) -> None:
        self._tab.draw(ctx, poly, service)


class WindZonesPanel(_PolygonTabPanelBase):
    panel_name = "wind_zones_panel"
    title = "Rüzgar & Zone"
    category = Category.DRAW
    menu_label = "Rüzgar Zones"
    icon = "wind"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self._tab = WindZonesTab()

    def _draw_tab(self, ctx, poly, service) -> None:
        self._tab.draw(ctx, poly)


class FrameTransferPanelTab(_PolygonTabPanelBase):
    panel_name = "frame_transfer_tab_panel"
    title = "Frame Aktarım"
    category = Category.DRAW
    menu_label = "Frame Aktarım"
    icon = "transfer"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self._tab = FrameTransferTab()

    def _draw_tab(self, ctx, poly, service) -> None:
        self._tab.draw(ctx, poly, service)


class GeometryPanel(_PolygonTabPanelBase):
    panel_name = "polygon_geometry_panel"
    title = "Polygon Geometri"
    category = Category.DRAW
    menu_label = "Polygon Geometri"
    icon = "shape"

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self._tab = GeometryTab()

    def _draw_tab(self, ctx, poly, service) -> None:
        self._tab.draw(ctx, poly)