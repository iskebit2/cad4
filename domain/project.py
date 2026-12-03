#domain/project.py
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.units import Dimension, UnitSystem, convert_value
from data.enums import SectionCutDefinedBy, SectionCutResultType
from data.serializer import load_project_file, save_project_file
from domain.definition import (
    AnalysisManager, AreaSection, AutoSeismicTSC2018, ConstraintDefinition,
    GeneralProjectInfo, LinkProp, LoadCase, LoadCombination, LoadManager,
    LoadPattern, Material, ModalCase, ProjectConfig, ProjectInfo,
    QuadDefinition, ReportManager, ResponseSpectrumCase, ResponseSpectrumLoadAssignment, Section, SectionCut,
    SiteInformation, SpectrumFunction, SpectrumSourceType, SteelMemberSpec,
    StoryDefinition, TimberFloorSpec, get_tsc2018_site_coefficients,
)
from domain.grid import Grid
from domain.line import Line
from domain.math_model import MathModel, PolygonAnalysisData
from domain.polygon import Polygon
from domain.scene import Scene


@dataclass
class Project:
    info: ProjectInfo = field(default_factory=ProjectInfo)
    general_info: GeneralProjectInfo = field(default_factory=GeneralProjectInfo)
    site_info: SiteInformation = field(default_factory=SiteInformation)
    config: ProjectConfig = field(default_factory=ProjectConfig)
    math_model: MathModel = field(default_factory=MathModel)
    scene: Scene = field(default_factory=Scene)
    loads: LoadManager = field(default_factory=LoadManager)
    analysis: AnalysisManager = field(default_factory=AnalysisManager)
    report: ReportManager = field(default_factory=ReportManager)
    unit_system: UnitSystem = UnitSystem.N_MM

    analysis_results_path: str | None = None

    materials: dict[str, Material] = field(default_factory=dict)
    sections: dict[str, Section] = field(default_factory=dict)
    area_sections: dict[str, AreaSection] = field(default_factory=dict)
    link_props: dict[str, LinkProp] = field(default_factory=dict)
    constraints: dict[str, ConstraintDefinition] = field(default_factory=dict)
    section_cuts: dict[str, SectionCut] = field(default_factory=dict)
    stories: dict[str, StoryDefinition] = field(default_factory=dict)

    load_patterns: dict[str, LoadPattern] = field(default_factory=dict)
    load_cases: dict[str, LoadCase] = field(default_factory=dict)
    combinations: dict[str, LoadCombination] = field(default_factory=dict)
    spectrum_functions: dict[str, SpectrumFunction] = field(default_factory=dict)

    modal_cases: dict[str, ModalCase] = field(default_factory=dict)
    response_spectrum_cases: dict[str, ResponseSpectrumCase] = field(default_factory=dict)
    auto_seismics: dict[str, AutoSeismicTSC2018] = field(default_factory=dict)
    joint_constraints: dict[str, str] = field(default_factory=dict)
    mass_source_map: dict[str, float] = field(default_factory=dict)
    grid_lines: list[dict] = field(default_factory=list)

    timber_floors: list[TimberFloorSpec] = field(default_factory=list)
    steel_specs: dict[int, SteelMemberSpec] = field(default_factory=dict)
    steel_design_results: dict[int, Any] = field(default_factory=dict)
    steel_design_path: str | None = None
    steel_design_warning: str | None = None
    steel_design_hash: str | None = None

    transfer_grid_step: float = 0.0
    transfer_grid_bins: int = 12
    ui_dirty: bool = field(default=False, repr=False, compare=False)

    def __post_init__(self):
        if self.scene.grid is not None:
            self.scene.grid.scene = self.scene
        self.math_model.units = self.unit_system.value

    @property
    def grid(self) -> Grid:
        return self.scene.grid

    @grid.setter
    def grid(self, value: Grid) -> None:
        value.scene = self.scene
        self.scene.grid = value
        self.scene.mark_dirty()

    @property
    def polygons(self) -> dict[int, Polygon]:
        return self.math_model.polygons

    @polygons.setter
    def polygons(self, value: dict[int, Polygon]) -> None:
        self.math_model.polygons = value
        self.math_model.mark_dirty()

    @property
    def lines(self) -> dict[int, Line]:
        return self.math_model.lines

    @lines.setter
    def lines(self, value: dict[int, Line]) -> None:
        self.math_model.lines = value
        self.math_model.mark_dirty()

    def add_polygon(self, polygon: Polygon) -> None:
        self.math_model.add_polygon(polygon)

    def remove_polygon(self, polygon_id: int) -> bool:
        polygon = self.math_model.polygons.pop(polygon_id, None)
        if polygon is None:
            return False
        self.math_model.mark_dirty()
        if self.math_model.polygon_analysis.pop(polygon_id, None) is not None:
            self.math_model.mark_dirty()
        return True

    def add_line(self, line: Line) -> None:
        self.math_model.add_line(line)

    def remove_line(self, line_id: int) -> bool:
        if self.math_model.lines.pop(line_id, None) is None:
            return False
        self.math_model.mark_dirty()
        return True

    def polygon_analysis_data(
        self, polygon: Polygon | int, *, create: bool = True,
    ) -> PolygonAnalysisData | None:
        polygon_id = polygon if isinstance(polygon, int) else polygon.unique_id
        data = self.math_model.polygon_analysis.get(polygon_id)
        if data is None and create:
            data = PolygonAnalysisData()
            self.math_model.polygon_analysis[polygon_id] = data
            self.math_model.mark_dirty()

        if data is not None and not isinstance(polygon, int):
            data.transfer_dist_type = polygon.dist_type.value

        return data

    def _add(self, registry: dict, obj, key: str = "name") -> None:
        registry[getattr(obj, key)] = obj

    def add_material(self, m: Material) -> None:
        self._add(self.materials, m)

    def add_section(self, s: Section) -> None:
        self._add(self.sections, s)

    def add_area_section(self, a: AreaSection) -> None:
        self._add(self.area_sections, a)

    def add_link_prop(self, lp: LinkProp) -> None:
        self._add(self.link_props, lp)

    def add_constraint(self, c: ConstraintDefinition) -> None:
        self._add(self.constraints, c)

    def add_section_cut(self, sc: SectionCut) -> None:
        self._add(self.section_cuts, sc)

    def add_load_pattern(self, lp: LoadPattern) -> None:
        self._add(self.load_patterns, lp)

    def add_load_case(self, lc: LoadCase) -> None:
        self._add(self.load_cases, lc)

    def add_combination(self, comb: LoadCombination) -> None:
        self._add(self.combinations, comb)

    def add_spectrum_function(self, fn: SpectrumFunction) -> None:
        self._add(self.spectrum_functions, fn)

    def add_auto_seismic(self, a: AutoSeismicTSC2018) -> None:
        self.loads.auto_seismic[a.load_pattern] = a

    def add_story(self, story: StoryDefinition) -> None:
        self._add(self.stories, story)

    def remove_story(self, name: str) -> bool:
        return self.stories.pop(name, None) is not None

    def get_story(self, name: str) -> StoryDefinition | None:
        return self.stories.get(name)

    def get_section_by_name(self, name: str) -> Section | None:
        return self.sections.get(name)

    def get_material_by_name(self, name: str) -> Material | None:
        return self.materials.get(name)

    def get_link_prop_by_name(self, name: str) -> LinkProp | None:
        return self.link_props.get(name)

    def ordered_stories(self) -> list[StoryDefinition]:
        return sorted(self.stories.values(), key=lambda s: float(s.elevation))

    def sync_story_section_cuts(self, z_offset: float = 10.0) -> list[SectionCut]:
        ordered = self.ordered_stories()
        if not ordered:
            return []
        xs = sorted(set(self.grid.x_coords)) or [-1e6, 1e6]
        ys = sorted(set(self.grid.y_coords)) or [-1e6, 1e6]
        pad = max(abs(xs[-1] - xs[0]), abs(ys[-1] - ys[0]), 1000.0) * 0.1
        x0, x1 = xs[0] - pad, xs[-1] + pad
        y0, y1 = ys[0] - pad, ys[-1] + pad

        created: list[SectionCut] = []
        for idx, st in enumerate(ordered):
            if st.is_mezzanine:
                continue
            prev_z = ordered[idx - 1].elevation if idx > 0 else (st.elevation - st.height)
            z_cut = float(prev_z) + float(z_offset)
            cut_name = st.section_cut_name or f"SCUT_{st.name}"
            st.section_cut_name = cut_name
            scut = SectionCut(
                name=cut_name,
                defined_by=SectionCutDefinedBy.QUAD,
                group="All",
                result_type=SectionCutResultType.ANALYSIS,
                default_loc=False,
                global_x=0.5 * (x0 + x1),
                global_y=0.5 * (y0 + y1),
                global_z=z_cut,
                elem_side="Positive",
                quad=QuadDefinition(
                    points=[
                        (x0, y0, z_cut),
                        (x1, y0, z_cut),
                        (x1, y1, z_cut),
                        (x0, y1, z_cut),
                    ]
                ),
            )
            self.add_section_cut(scut)
            created.append(scut)
        return created

    def add_timber_floor(self, spec: TimberFloorSpec) -> None:
        self.timber_floors.append(spec)

    def remove_timber_floor(self, index: int) -> bool:
        if 0 <= index < len(self.timber_floors):
            self.timber_floors.pop(index)
            return True
        return False

    def get_or_create_steel_spec(self, frame_id: int) -> SteelMemberSpec:
        spec = self.steel_specs.get(frame_id)
        if spec is None:
            frame = self.math_model.frames.get(frame_id)
            length = frame.get_length() if frame is not None else 0.0
            spec = SteelMemberSpec(frame_id=frame_id, lbx=length, lby=length)
            self.steel_specs[frame_id] = spec
        return spec

    def grid_levels(self) -> list[float]:
        return sorted(set(self.grid.z_coords))

    def build_tsc2018_spectrum(
        self, name="TSC2018_DD2", ss=1.0, s1=0.3, soil_class="ZC",
    ) -> SpectrumFunction:
        fn = SpectrumFunction.from_tsc2018(
            name=name, ss=ss, s1=s1, site_class=soil_class,
        )
        self.add_spectrum_function(fn)
        return fn

    def build_tsc2018_seismic_loads(
        self, ss=1.0, s1=0.3, soil_class="ZC",
        rx=8.0, ry=8.0, importance=1.0,
    ) -> list[AutoSeismicTSC2018]:
        created = []
        for dir_label, r_val in (("EX", rx), ("EY", ry)):
            lp = LoadPattern(name=dir_label, design_type="Quake", self_wt_mult=0.0)
            self.add_load_pattern(lp)
            auto = AutoSeismicTSC2018(
                load_pattern=dir_label,
                direction=dir_label,
                ss=ss,
                s1=s1,
                r_coeff=r_val,
                i_coeff=importance,
                site_class=soil_class,
            )
            self.add_auto_seismic(auto)
            created.append(auto)
        return created

    def ensure_modal_case(self, name: str = "MODAL", max_modes: int = 12) -> ModalCase:
        existing = self.load_cases.get(name)
        if isinstance(existing, ModalCase):
            return existing
        mc = ModalCase(name=name, max_modes=max_modes)
        self.add_load_case(mc)
        return mc

    def build_response_spectrum_case(
        self, name, direction, function_name,
        scale_factor=9806.65, modal_case="MODAL",
    ) -> ResponseSpectrumCase:
        self.ensure_modal_case(modal_case)
        rs = ResponseSpectrumCase(
            name=name,
            modal_combo=modal_case,
            assignments=[
                ResponseSpectrumLoadAssignment(
                    load_name=direction,
                    function_name=function_name,
                    angle=0.0,
                    sf=scale_factor,
                )
            ],
        )
        self.add_load_case(rs)
        return rs

    def save(self, filepath: str) -> None:
        path = Path(filepath)
        if path.suffix != ".cd4":
            path = path.with_suffix(".cd4")
        save_project_file(self, path)

    @classmethod
    def load(cls, filepath: str) -> "Project":
        path = Path(filepath)
        if not path.exists():
            return cls()
        return load_project_file(path)

    def sync_grid_from_s2k_lines(self, grid_lines: list[dict]) -> None:
        from tools.grid_tools import sync_grid_from_s2k_lines as _sync
        _sync(self, grid_lines)

    def invalidate_grid_planes(self) -> None:
        pass

    def _migrate_materials(self):
        pass

    def __repr__(self) -> str:
        return (f"<Project unit={self.unit_system.value} "
                f"materials={len(self.materials)} sections={len(self.sections)} "
                f"patterns={len(self.load_patterns)} cases={len(self.load_cases)}>")

    def summary(self) -> str:
        return (
            f"Project [{self.unit_system.value}]\n"
            f"  Materials: {len(self.materials)}\n"
            f"  Sections: {len(self.sections)}\n"
            f"  AreaSections: {len(self.area_sections)}\n"
            f"  LinkProps: {len(self.link_props)}\n"
            f"  LoadPatterns: {len(self.load_patterns)}\n"
            f"  LoadCases: {len(self.load_cases)}\n"
            f"  Combinations: {len(self.combinations)}\n"
            f"{self.math_model.summary()}\n"
            f"{self.scene.summary()}"
        )


class ProjectCatalog:
    def __init__(self, project: Project):
        self.project = project

    def list_sections(self) -> list[str]:
        return sorted(self.project.sections.keys())

    def get_section(self, name: str) -> Section | None:
        return self.project.sections.get(name)