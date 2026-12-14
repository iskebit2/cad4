# geometry/scenebuilder.py
from __future__ import annotations
from data.enums import LinkPropType, MatType, SectionType
from domain.definition import (
    LinkProp,
    LinkPropLinear,
    Material,
    Restraint,
    Section,
)
from domain.element import Area, Frame, Line, Link, Node, Point, Polygon
from domain.project import Project


class SceneBuilder:
    def __init__(self, project: Project):
        self.project = project
        self.scene = getattr(project, "scene", None)
        self.math_model = project.math_model
        self._node_cache: dict[str, Node] = {}

    # ------------------------------------------------------------------
    # TANIMLAR
    # ------------------------------------------------------------------
    def create_material(
        self, name: str, mat_type: MatType,
        E: float = 2.0e8, density: float = 7850,
        color: tuple[float, float, float] = (0.8, 0.8, 0.8),
    ) -> Material:
        material = Material(
            name=name, mat_type=mat_type, E1=E,
            density=density, color=color,
        )
        self.project.add_material(material)
        return material

    def create_section(
        self, name: str, profile_type: SectionType,
        profile_params: dict[str, float],
        material: Material | None = None,
        color: tuple[float, float, float] = (0.8, 0.8, 0.8),
    ) -> Section:
        section = Section(
            name=name, profile_type=profile_type,
            profile_params=profile_params,
            material=material, color=color,
        )
        self.project.add_section(section)
        return section

    def create_link_prop(
        self, name: str, prop_type: LinkPropType = LinkPropType.LINEAR,
        Ke: dict | None = None, Ce: dict | None = None,
    ) -> LinkProp:
        if prop_type == LinkPropType.LINEAR:
            kwargs = {}
            if Ke is not None:
                kwargs["Ke"] = Ke
            if Ce is not None:
                kwargs["Ce"] = Ce
            prop = LinkPropLinear(name=name, **kwargs)
        else:
            prop = LinkProp(name=name, prop_type=prop_type)
        self.project.add_link_prop(prop)
        return prop

    # ------------------------------------------------------------------
    # SAF GEOMETRİ (Scene)
    # ------------------------------------------------------------------
    def create_point(self, x: float, y: float, z: float, label: str = "") -> Point:
        pt = Point(x=x, y=y, z=z, label=label)
        if self.scene is not None and hasattr(self.scene, "add_point"):
            self.scene.add_point(pt)
        return pt

    def create_line(self, p1: Point, p2: Point, label: str = "") -> Line:
        line = Line(p1=p1, p2=p2, label=label)
        if self.scene is not None and hasattr(self.scene, "add_line"):
            self.scene.add_line(line)
        return line

    def create_polygon(self, points: list[Point], label: str = "") -> Polygon:
        poly = Polygon(points=points, label=label)
        if self.scene is not None and hasattr(self.scene, "add_polygon"):
            self.scene.add_polygon(poly)
        return poly

    # ------------------------------------------------------------------
    # YAPISAL ELEMANLAR (Scene + MathModel)
    # ------------------------------------------------------------------
    def create_node(
        self, x: float, y: float, z: float,
        label: str = "",
        restraint: dict[str, bool] | Restraint | None = None,
    ) -> Node:
        restraint_obj = Restraint(**restraint) if isinstance(restraint, dict) else restraint
        pt = self.create_point(x, y, z, label=label)
        node = Node(point=pt, label=label, restraint=restraint_obj)
        self.math_model.add_node(node)
        if label:
            self._node_cache[label] = node
        return node

    def create_frame(
        self, node_i: Node | str, node_j: Node | str, section_name: str,
        rotation_deg: float = 0.0, label: str = "",
    ) -> Frame:
        if isinstance(node_i, str):
            node_i = self._node_cache[node_i]
        if isinstance(node_j, str):
            node_j = self._node_cache[node_j]

        section = self.project.get_section_by_name(section_name)
        if section is None:
            raise ValueError(f"Section '{section_name}' not found in Project!")

        pi = getattr(node_i, "point", None)
        pj = getattr(node_j, "point", None)
        line = self.create_line(pi, pj, label=label) if (pi is not None and pj is not None) else None

        frame = Frame(
            line=line, node_i=node_i, node_j=node_j, section=section,
            rotation_deg=rotation_deg, label=label,
        )
        self.math_model.add_frame(frame)
        return frame

    def create_area(
        self, nodes: list, thickness: float, label: str = "",
    ) -> Area:
        area_nodes = [
            self._node_cache[n] if isinstance(n, str) else n
            for n in nodes
        ]
        pts = [getattr(nd, "point", None) for nd in area_nodes]
        poly = self.create_polygon(pts, label=label) if all(p is not None for p in pts) else None

        area = Area(polygon=poly, nodes=area_nodes, thick_over=thickness, label=label)
        self.math_model.add_area(area)
        return area

    def create_link(
        self, node_i: Node | str, node_j: Node | str,
        prop_name: str = "LINK1", label: str = "",
    ) -> Link:
        if isinstance(node_i, str):
            node_i = self._node_cache[node_i]
        if isinstance(node_j, str):
            node_j = self._node_cache[node_j]

        pi = getattr(node_i, "point", None)
        pj = getattr(node_j, "point", None)
        line = self.create_line(pi, pj, label=label) if (pi is not None and pj is not None) else None

        link = Link(line=line, node_i=node_i, node_j=node_j, propname=prop_name, label=label)
        self.math_model.add_link(link)
        return link