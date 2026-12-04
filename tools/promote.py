# tools/promote.py
from __future__ import annotations
from domain.definition import Restraint
from domain.element import Area, Frame, Link, Node, SolidElement
from domain.element import Line, Point, Polygon, Solid


def promote_point_to_node(
    scene,
    math_model,
    point: Point,
    *,
    restraint: Restraint | None = None,
) -> Node:
    """Point'i analiz düğümüne (Node) terfi ettirir; zaten varsa mevcut Node'u döndürür."""
    if point.structural_node is not None:
        node = point.structural_node
        if restraint is not None:
            node.restraint = restraint
        return node

    node = Node(point=point, label=point.label, restraint=restraint)
    math_model.add_node(node)
    return node


def promote_line_to_frame(
    scene,
    math_model,
    line: Line,
    *,
    section=None,
    rotation_deg: float = 0.0,
) -> Frame:
    """Saf 1B Line elemanını uç Point'leriyle birlikte Frame'e terfi ettirir."""
    if isinstance(line.structural_elem, Frame):
        if section is not None:
            line.structural_elem.section = section
        return line.structural_elem

    ni = promote_point_to_node(scene, math_model, line.p1)
    nj = promote_point_to_node(scene, math_model, line.p2)
    frame = Frame(
        line=line,
        node_i=ni,
        node_j=nj,
        section=section,
        rotation_deg=rotation_deg,
        label=line.label,
    )
    math_model.add_frame(frame)
    return frame


def promote_line_to_link(
    scene,
    math_model,
    line: Line,
    *,
    propname: str = "LINK1",
) -> Link:
    """Saf 1B Line elemanını Link'e terfi ettirir."""
    if isinstance(line.structural_elem, Link):
        return line.structural_elem

    ni = promote_point_to_node(scene, math_model, line.p1)
    nj = promote_point_to_node(scene, math_model, line.p2)
    link = Link(line=line, node_i=ni, node_j=nj, propname=propname, label=line.label)
    math_model.add_link(link)
    return link


def promote_polygon_to_area(
    scene,
    math_model,
    polygon: Polygon,
    *,
    area_section=None,
    thickness: float | None = None,
) -> Area:
    """Saf 2B Polygon elemanını köşe Point'leriyle birlikte Area'ya terfi ettirir."""
    if isinstance(polygon.structural_elem, Area):
        return polygon.structural_elem

    nodes = [promote_point_to_node(scene, math_model, pt) for pt in polygon.points]
    area = Area(
        polygon=polygon,
        nodes=nodes,
        area_section=area_section,
        thickness=thickness,
        label=polygon.label,
    )
    math_model.add_area(area)
    return area


def promote_solid_to_element(
    scene,
    math_model,
    solid: Solid,
    *,
    material=None,
    solid_prop: str = "",
) -> SolidElement:
    """Stok 3B Solid elemanını 3B sonlu elemana terfi ettirir."""
    if isinstance(solid.structural_elem, SolidElement):
        return solid.structural_elem

    nodes = [promote_point_to_node(scene, math_model, pt) for pt in solid.points]
    elem = SolidElement(
        solid=solid,
        nodes=nodes,
        material=material,
        solid_prop=solid_prop,
        label=solid.label,
    )
    math_model.add_solid(elem)
    return elem