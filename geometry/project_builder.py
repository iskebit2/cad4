# geometry/project_builder.py
from __future__ import annotations
from core.units import Dimension, UnitSystem, convert_project_units, convert_value
from data.enums import LinkPropType, MatType
from domain.definition import (
    DEFAULT_MATERIAL,
    AutoSeismicTSC2018,
    LinkProp,
    LinkPropLinear,
    LoadCase,
    LoadCombination,
    LoadPattern,
    Material,
    ModalCase,
    ResponseSpectrumCase,
    SDSection,
    Section,
    SectionCut,
    SpectrumFunction,
)
from domain.element import Area, Frame, Link, Node
from domain.project import Project
from geometry.scenebuilder import SceneBuilder
from logging_config import CadLogger
from tools.grid_tools import sync_grid_from_s2k_lines

logger = CadLogger.get(__name__)


class ProjectBuilder:
    def __init__(self, project: Project, unit_system: UnitSystem):
        self.project = project
        self._orig_unit = project.unit_system
        project.unit_system = unit_system
        self.scene_builder = SceneBuilder(project)

        self.materials: dict[str, Material] = {}
        self.sections: dict[str, Section] = {}
        self.link_props: dict[str, LinkProp] = {}
        self.load_patterns: dict[str, LoadPattern] = {}
        self.load_cases: dict[str, LoadCase] = {}
        self.modal_cases: dict[str, ModalCase] = {}
        self.combinations: dict[str, LoadCombination] = {}
        self.spectrum_functions: dict[str, SpectrumFunction] = {}
        self.response_spectrum_cases: dict[str, ResponseSpectrumCase] = {}
        self.auto_seismics: dict[str, AutoSeismicTSC2018] = {}
        self.section_cuts: dict[str, SectionCut] = {}
        self.sd_sections: dict[str, SDSection] = {}
        self.mass_source_map: dict[str, float] = {}
        self.grid_lines: list[dict] = []
        self.joint_constraints: dict[str, str] = {}
        self.diaphragms: dict[str, dict] = {}

    def set_project_info(self, **kwargs):
        for key, value in kwargs.items():
            if hasattr(self.project.info, key):
                setattr(self.project.info, key, value)
            elif hasattr(self.project.general_info, key):
                setattr(self.project.general_info, key, value)
            elif hasattr(self.project.site_info, key):
                setattr(self.project.site_info, key, value)

    def add_material(
        self, name: str, *, mat_type=None, color=None,
        E1: float = 2.1e5, G12: float = 8.1e4, density: float = 7.85e-6,
        fy: float = 235.0, fu: float = 360.0, nu12: float = 0.3,
        **kwargs,
    ) -> Material:
        mat = Material(
            name=name,
            mat_type=mat_type or MatType.STEEL,
            color=color or (0.8, 0.8, 0.8),
            E1=E1, E2=E1, E3=E1,
            G12=G12, G13=G12, G23=G12,
            nu12=nu12, nu13=nu12, nu23=nu12,
            density=density, fy=fy, fu=fu,
        )
        self.materials[name] = mat
        self.project.materials[name] = mat
        return mat

    def add_section(
        self, name: str, *, profile_type, profile_params: dict,
        material: Material | None = None, color=None, sd_section=None,
        catalog_props: dict | None = None, catalog_source: str = "",
    ) -> Section:
        sec = Section(
            name=name,
            profile_type=profile_type,
            profile_params=dict(profile_params),
            material=material or self._default_material(),
            color=color or (0.8, 0.8, 0.8),
            catalog_props=dict(catalog_props) if catalog_props else {},
            catalog_source=catalog_source,
            sd_section=sd_section,
        )
        self.sections[name] = sec
        self.project.sections[name] = sec
        return sec

    def _default_material(self) -> Material:
        if self.materials:
            return next(iter(self.materials.values()))
        return DEFAULT_MATERIAL

    def add_link_prop(self, name: str, *, prop_type, **kwargs) -> LinkProp:
        if prop_type == LinkPropType.LINEAR:
            prop = LinkPropLinear(name=name, prop_type=prop_type, **kwargs)
        else:
            prop = LinkProp(name=name, prop_type=prop_type)
        self.link_props[name] = prop
        self.project.link_props[name] = prop
        return prop

    def add_load_pattern(self, name: str, *, design_type: str = "Dead",
                         self_wt_mult: float = 0.0) -> LoadPattern:
        lp = LoadPattern(name=name, design_type=design_type, self_wt_mult=self_wt_mult)
        self.load_patterns[name] = lp
        self.project.load_patterns[name] = lp
        return lp

    def add_load_case(self, name: str, **kwargs) -> LoadCase:
        case = LoadCase(name=name, **kwargs)
        self.load_cases[name] = case
        self.project.load_cases[name] = case
        return case

    def add_modal_case(self, name: str, **kwargs) -> ModalCase:
        case = ModalCase(name=name, **kwargs)
        self.modal_cases[name] = case
        self.project.modal_cases[name] = case
        return case

    def add_combination(self, name: str, **kwargs) -> LoadCombination:
        combo = LoadCombination(name=name, **kwargs)
        self.combinations[name] = combo
        self.project.combinations[name] = combo
        return combo

    def add_spectrum_function(self, **kwargs) -> SpectrumFunction:
        spec = SpectrumFunction(**kwargs)
        self.spectrum_functions[spec.name] = spec
        self.project.spectrum_functions[spec.name] = spec
        return spec

    def add_response_spectrum_case(self, **kwargs) -> ResponseSpectrumCase:
        rs = ResponseSpectrumCase(**kwargs)
        self.response_spectrum_cases[rs.name] = rs
        self.project.response_spectrum_cases[rs.name] = rs
        return rs

    def add_auto_seismic(self, **kwargs) -> AutoSeismicTSC2018:
        a = AutoSeismicTSC2018(**kwargs)
        self.auto_seismics[a.load_pattern] = a
        self.project.auto_seismics[a.load_pattern] = a
        return a

    def add_section_cut(self, name: str, **kwargs) -> SectionCut:
        sc = SectionCut(name=name, **kwargs)
        self.section_cuts[name] = sc
        self.project.section_cuts[name] = sc
        return sc

    def add_sd_section(self, name: str, **kwargs) -> SDSection:
        sd = SDSection(name=name, **kwargs)
        self.sd_sections[name] = sd
        return sd

    def create_node(self, x: float, y: float, z: float, label: str = "", restraint=None) -> Node:
        return self.scene_builder.create_node(x, y, z, label=label, restraint=restraint)

    def create_frame(self, node_i: Node, node_j: Node, section_name: str,
                     rotation_deg: float = 0.0, label: str = "") -> Frame:
        return self.scene_builder.create_frame(
            node_i, node_j, section_name, rotation_deg=rotation_deg, label=label,
        )

    def create_area(self, nodes: list[Node], thickness: float, label: str = "") -> Area:
        return self.scene_builder.create_area(nodes, thickness=thickness, label=label)

    def create_link(self, node_i: Node, node_j: Node, prop_name: str, label: str = "") -> Link:
        return self.scene_builder.create_link(node_i, node_j, prop_name=prop_name, label=label)

    def set_grid_lines(self, grid_lines):
        self.grid_lines = grid_lines or []
        sync_grid_from_s2k_lines(self.project, self.grid_lines)

    def set_joint_constraints(self, constraint_definitions: dict[str, str]):
        self.joint_constraints = dict(constraint_definitions)
        self.project.joint_constraints = self.joint_constraints

    def finalize(self):
        math_model = self.scene_builder.math_model
        math_model.units = self.project.unit_system.value
        math_model.mark_dirty()
        self.project.math_model = math_model
        if self.mass_source_map:
            self.project.mass_source_map = dict(self.mass_source_map)
        logger.info(
            "[ProjectBuilder] finalize: %d material, %d section, %d node, %d frame",
            len(self.materials), len(self.sections),
            len(math_model.nodes), len(math_model.frames),
        )
        return self.project

    def finalize_and_convert(self, target: UnitSystem = UnitSystem.N_MM):
        self.finalize()
        from_sys = self.project.unit_system
        n = convert_project_units(self.project, target, reason="ProjectBuilder")
        for sc in self.project.section_cuts.values():
            sc.global_x = convert_value(Dimension.LENGTH, sc.global_x, from_sys, target)
            sc.global_y = convert_value(Dimension.LENGTH, sc.global_y, from_sys, target)
            sc.global_z = convert_value(Dimension.LENGTH, sc.global_z, from_sys, target)
            if sc.quad and sc.quad.points:
                sc.quad.points = [
                    tuple(convert_value(Dimension.LENGTH, v, from_sys, target) for v in pt)
                    for pt in sc.quad.points
                ]
        logger.info("[ProjectBuilder] %d alan dönüştürüldü (%s → %s)",
                    n, from_sys.value, target.value)
        return self.project