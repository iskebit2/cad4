# ui/helpers/panel_specs.py
from dataclasses import dataclass

from app.settings.categories import Category
from ui.inspector.polygon.frame_assoc_tab import FrameAssocTab
from ui.inspector.polygon.frame_transfer_panel import FrameTransferPanel
from ui.inspector.polygon.polygon_panel import PolygonPanel
from ui.inspector.window import InspectorWindow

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
from ui.panels.stock_panel import StockPanel
from ui.panels.timber_design_panel import TimberDesignPanel
from ui.panels.view_filter_panel import ViewFilterPanel
from ui.panels.view_plane_dialog import ViewPlanePropertiesDialog
from ui.panels.viewport_view_dialog import ViewportViewDialog
from ui.panels.visibility_panel import VisibilityPanel
from ui.panels.wind_analysis_panel import WindAnalysisPanel
from ui.base.schema_panel import SchemaPanel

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
        if self.name is None:
            self.name = getattr(c, "panel_name", None) or c.__name__.lower()
        if self.title is None:
            self.title = getattr(c, "title", None) or self.name
        if self.category is None:
            self.category = getattr(c, "category", Category.TOOLS)
        if self.quick is None:
            self.quick = bool(getattr(c, "quick", False))
        if self.shortcut is None:
            self.shortcut = getattr(c, "shortcut", "")
        if self.menu_label is None:
            self.menu_label = getattr(c, "menu_label", None) or self.title
        if self.icon is None:
            self.icon = getattr(c, "icon", "")
        if self.context is None:
            self.context = tuple(getattr(c, "context", ()))


PANELS: list[PanelSpec] = [
    PanelSpec(
        cls=CommandPanel,
        name="command_panel",
        title="Komut Satırı",
        category=Category.MANAGEMENT,
        quick=True,
        menu_label="Komut Satırı",
        icon="command_panel",
        shortcut="F1",
        order=10,
    ),
    PanelSpec(
        cls=InspectorWindow,
        name="inspector_panel",
        title="Inspector",
        category=Category.MANAGEMENT,
        quick=True,
        menu_label="Inspector",
        icon="log-in",
        shortcut="F10",
        context=("app",),
        order=15,
    ),
    PanelSpec(
        cls=OutlinerPanel,
        name="outliner",
        title="Outliner",
        category=Category.VIEW,
        quick=True,
        menu_label="Outliner",
        icon="list",
        shortcut="F9",
        context=("app",),
        order=16,
    ),
    PanelSpec(
        cls=GridPanel,
        name="grid",
        title="Grid Settings",
        category=Category.VIEW,
        quick=True,
        menu_label="Grid Settings",
        icon="grid",
        shortcut="CTRL+G",
        context=("project", "scene"),
        order=20,
    ),
    PanelSpec(
        cls=LoadDisplayPanel,
        name="load_display",
        title="Yük Görüntüleme",
        category=Category.VIEW,
        icon="load_display",
        quick=True,
        context=("math_model", "renderer"),
        order=30,
    ),
    PanelSpec(
        cls=LoadManagerPanel,
        name="load_manager",
        title="Load Manager",
        category=Category.LOADS,
        icon="load_manager",
        quick=True,
        context=("project", "scene", "selection_polygons", "selection_frames", "selection_nodes", "patterns"),
        order=40,
    ),
    PanelSpec(
        cls=ReportPanel,
        name="report",
        title="Reports",
        category=Category.MANAGEMENT,
        quick=True,
        menu_label="Reports",
        icon="report",
        context=("scene", "project"),
        order=50,
    ),
    PanelSpec(
        cls=S2KPanel,
        name="s2k_panel",
        title="S2K Import / Export",
        category=Category.FILE,
        quick=True,
        menu_label="S2K Exchange",
        icon="s2k_panel",
        shortcut="F11",
        order=60,
    ),
    PanelSpec(
        cls=WindAnalysisPanel,
        name="wind",
        title="Rüzgar Analizi",
        category=Category.LOADS,
        icon="wind",
        quick=True,
        context=("project", "engine"),
        order=70,
    ),
    PanelSpec(
        cls=FrameAssocTab,
        name="frame_assoc_tab",
        title="Area to Frame",
        category=Category.LOADS,
        icon="area_to_frame",
        context=("project", "engine"),
        order=80,
    ),
    PanelSpec(
        cls=DebugPanel,
        name="debug_panel",
        title="Debug & Input Inspector",
        category=Category.DEBUG,
        icon="debug_panel",
        context=("engine",),
        order=90,
    ),
    PanelSpec(
        cls=DefinitionPanel,
        name="definition",
        title="Definition Manager",
        category=Category.MANAGEMENT,
        icon="definition",
        context=("project",),
        order=100,
    ),
    PanelSpec(
        cls=FrameLoadPanel,
        name="frame_load",
        title="Frame Distributed Load",
        category=Category.LOADS,
        icon="frame_load",
        context=("selection_frames", "patterns", "math_model"),
        order=110,
    ),
    PanelSpec(
        cls=JointLoadPanel,
        name="joint_load",
        title="Noktasal Yük",
        category=Category.LOADS,
        icon="joint_load",
        context=("selection_nodes", "patterns", "math_model"),
        order=120,
    ),
    PanelSpec(
        cls=LoadAssignPanel,
        name="load_assign",
        title="Hazır Alan Yükleri",
        category=Category.LOADS,
        icon="load_assign",
        context=("project", "selection_polygons", "patterns"),
        order=130,
    ),
    
    PanelSpec(
        cls=PolygonPanel,
        name="polygon_properties",
        title="Polygon",
        category=Category.MANAGEMENT,
        icon="polygon_properties",
        context=("project", "engine"),
        order=150,
    ),
    PanelSpec(
            cls=FrameTransferPanel,
            name="frame_transfer",
            title="Frame Transfer",
            category=Category.MANAGEMENT,
            icon="polygon_properties",
            context=("project", "engine"),
            order=155,
        ),
    PanelSpec(
        cls=SelectionPanel,
        name="selection",
        title="Selection Manager",
        category=Category.VIEW,
        icon="selection",
        context=("selection_manager", "selection_policy", "math_model"),
        order=160,
    ),
    PanelSpec(
        cls=ViewFilterPanel,
        name="view_filter",
        title="View Filter",
        category=Category.VIEW,
        menu_label="View Filter",
        icon="view_filter",
        shortcut="F6",
        context=("camera",),
        order=180,
    ),
    PanelSpec(
        cls=VisibilityPanel,
        name="visibility",
        title="Visibility",
        category=Category.VIEW,
        context=("scene",),
        order=190,
    ),
    PanelSpec(
            cls=AnalysisManagerPanel,
            name="analysis_panel",
            title="Analysis Manager",
            category=Category.MANAGEMENT,
            icon="command_panel",
            order = 200
        ),
    PanelSpec(
                cls=ProjectInfoPanel,
                name="project_info_panel",
                title="Project Info Panel",
                category=Category.MANAGEMENT,
                icon="command_panel",
                order = 210
            ),
    PanelSpec(
                cls=ProjectConfigPanel,
                name="project_config_panel",
                title="Project Config Panel",
                category=Category.MANAGEMENT,
                icon="command_panel",
                order = 220
            ),
    PanelSpec(
                    cls=SteelDesignPanel,
                    name="steel_design_panel",
                    title="Steel Design Panel",
                    category=Category.MANAGEMENT,
                    icon="command_panel",
                    order = 230
                ),
    PanelSpec(
                    cls=TimberDesignPanel,
                    name="timber_design",
                    title="Timber Design Panel",
                    category=Category.MANAGEMENT,
                    icon="command_panel",
                    order = 240
                ),
    PanelSpec(
                    cls=SlabAnalysisPanel,
                    name="slab_analysis",
                    title="Slab Analysis Panel",
                    category=Category.MANAGEMENT,
                    icon="command_panel",
                    order = 250
                ),
    PanelSpec(
                    cls=Sap2000ComparePanel,
                    name="sap2000_compare",
                    title="Sap2000 Compare Panel",
                    category=Category.MANAGEMENT,
                    icon="command_panel",
                    order = 260
                ),
    PanelSpec(
                        cls=PlaneManagerPanel,
                        name="plane_manager",
                        title="PlaneM anager Panel",
                        category=Category.MANAGEMENT,
                        icon="command_panel",
                        order = 270
                    ),
    PanelSpec(
        cls=ViewportViewDialog,
        name="viewport_view_dialog",
        title="Viewport View Properties",
        category=Category.VIEW,
        quick=True,
        icon="command_panel",            
        order=280,
        ),
    PanelSpec(
            cls=ViewPlanePropertiesDialog,
            name="view_plane_properties",
            title="View Plane Properties",
            category=Category.VIEW,
            quick=True,
            icon="command_panel",            
            order=290,
        ),
    PanelSpec(
                cls=StockPanel,        
                order=300,
            ),
    PanelSpec(
                cls=SchemaPanel,        
                order=310,
            ),
]