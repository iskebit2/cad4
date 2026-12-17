# ui/helpers/panel_specs.py
from dataclasses import dataclass

from app.settings.categories import Category
from loads.wind.editor.wind_editor_ui import ZoneEditorUI
from ui.panels.polygon_frame_assoc import PolygonFrameAssocPanel
from ui.panels.polygon_assign_load import PolygonAssignLoadPanel
from ui.panels.polygon_load_manager import PolygonLoadManagerPanel
from ui.panels.polygon_wind_zones import PolygonWindZonesPanel
from ui.panels.polygon_frame_transfer import PolygonFrameTransferPanel
from ui.panels.gq_load_panel import GQLoadPanel
from ui.panels.analysis_panel import AnalysisManagerPanel
from ui.panels.command_panel import CommandPanel
from ui.panels.debug_panel import DebugPanel
from ui.panels.definition_panel import DefinitionPanel
from ui.panels.frame_load_panel import FrameLoadPanel
from ui.panels.grid_panel import GridPanel
from ui.panels.joint_load_panel import JointLoadPanel
from ui.panels.load_assign_panel import LoadAssignPanel
from ui.panels.load_display_panel import LoadDisplayPanel
from ui.panels.load_manager_panel import LoadManagerPanel
from ui.panels.outliner_panel import OutlinerPanel
from ui.panels.plane_manager_panel import PlaneManagerPanel
from ui.panels.project_panels import ProjectConfigPanel, ProjectInfoPanel
from ui.panels.report_panel import ReportPanel
from ui.panels.s2k_panel import S2KPanel
from ui.panels.sap2000_compare_panel import Sap2000ComparePanel
from ui.panels.selection_panel import SelectionPanel
from ui.panels.slab_analysis_panel import SlabAnalysisPanel
from ui.panels.steel_design_panel import SteelDesignPanel
from ui.panels.timber_design_panel import TimberDesignPanel
from ui.panels.tree_panel import TreePanel
from ui.panels.view_filter_panel import ViewFilterPanel
from ui.panels.view_plane_dialog import ViewPlanePropertiesDialog
from ui.panels.viewport_view_dialog import ViewportViewDialog
from ui.panels.visibility_panel import VisibilityPanel
from ui.panels.wind_analysis_panel import WindAnalysisPanel
from ui.base.schema_panel import SchemaPanel
from ui.panels.plane_2d_view import Plane2DView
# from ui.widgets.polygon_2d_view import Polygon2DView
# from ui.widgets.render_panel import RenderPanel

@dataclass
class PanelSpec:
    cls: type
    name: str | None = None
    title: str | None = None
    order: int = 0
    category: Category | None = None
    quick: bool | None = None
    shortcut: str | None = None
    menu_label: str | None = None
    icon: str | None = None
    context: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        c = self.cls
        if self.name is None: self.name = getattr(c, "panel_name", None) or c.__name__.lower()
        if self.title is None: self.title = getattr(c, "title", None) or self.name
        if self.order is None: self.order = getattr(c, "order", 0)
        if self.category is None: self.category = getattr(c, "category", Category.TOOLS)
        if self.quick is None: self.quick = bool(getattr(c, "quick", False))
        if self.shortcut is None: self.shortcut = getattr(c, "shortcut", "")
        if self.menu_label is None: self.menu_label = getattr(c, "menu_label", None) or self.title
        if self.icon is None: self.icon = getattr(c, "icon", "⌘")
        if self.context is None: self.context = tuple(getattr(c, "context", ()))

PANELS:list[PanelSpec]=[
    PanelSpec(cls=Plane2DView,order=5,),
    # PanelSpec(cls=Polygon2DView,order=6,),
    PanelSpec(cls=CommandPanel,order=10,),
    PanelSpec(cls=VisibilityPanel,order=15,),
    PanelSpec(cls=OutlinerPanel,order=16,),
    PanelSpec(cls=GridPanel,order=20,),
    PanelSpec(cls=LoadDisplayPanel,order=30,),
    PanelSpec(cls=LoadManagerPanel,order=40,),
    PanelSpec(cls=ReportPanel,order=50,),
    PanelSpec(cls=S2KPanel,order=60,),
    PanelSpec(cls=WindAnalysisPanel,order=70,),
    PanelSpec(cls=DebugPanel,order=90,),
    PanelSpec(cls=DefinitionPanel,order=100,),
    PanelSpec(cls=FrameLoadPanel,order=110,),
    PanelSpec(cls=JointLoadPanel,order=120,),
    PanelSpec(cls=LoadAssignPanel,order=130,),
    PanelSpec(cls=SelectionPanel,order=160,),
    PanelSpec(cls=ViewFilterPanel,order=180,),
    # PanelSpec(cls=RenderPanel,order=190,),
    PanelSpec(cls=AnalysisManagerPanel,order=200),
    PanelSpec(cls=ProjectInfoPanel,order=210),
    PanelSpec(cls=ProjectConfigPanel,order=220),
    PanelSpec(cls=SteelDesignPanel,order=230),
    PanelSpec(cls=TimberDesignPanel,order=240),
    PanelSpec(cls=SlabAnalysisPanel,order=250),
    PanelSpec(cls=Sap2000ComparePanel,order=260),
    PanelSpec(cls=PlaneManagerPanel,order=270),
    PanelSpec(cls=ViewportViewDialog,order=280,),
    PanelSpec(cls=ViewPlanePropertiesDialog,order=290,),

    PanelSpec(cls=PolygonFrameAssocPanel,order=300,),
    PanelSpec(cls=PolygonAssignLoadPanel,order=301,),
    PanelSpec(cls=PolygonLoadManagerPanel,order=302,),
    PanelSpec(cls=PolygonWindZonesPanel,order=303,),
    PanelSpec(cls=PolygonFrameTransferPanel,order=304,),
    
    PanelSpec(cls=TreePanel,order=400,),
    PanelSpec(cls=SchemaPanel,order=401,),
    PanelSpec(cls=ZoneEditorUI, order=410),
    PanelSpec(cls=GQLoadPanel, order=420),
    ]
