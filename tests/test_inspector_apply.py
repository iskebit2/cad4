from types import SimpleNamespace

from app.commands.edit_controller import EditController
from app.commands.registry import dispatch
from domain.definition import AreaSection
from domain.element import Area, Frame, Link, Node, Point, Polygon
from domain.project import Project
from tools.project_catalog import ProjectCatalog
from ui.inspector.controller import InspectorController


class _App:
    def __init__(self):
        project = Project()
        self.project_service = SimpleNamespace(
            project=project,
            catalog=ProjectCatalog(project),
        )
        self.edit_controller = EditController(self)
        self.queued_commands = []

    def put_command(self, command):
        self.queued_commands.append(command)

    def apply_queued_command(self):
        command = self.queued_commands.pop(0)
        return dispatch(self, command)


def test_point_apply_updates_its_node_and_node_properties():
    app = _App()
    point = Point(1, 2, 3, label="Old")
    node = Node(point=point, label="Old")
    app.project_service.project.math_model.add_point(point)
    app.project_service.project.math_model.add_node(node)
    inspector = InspectorController(app, app.project_service.catalog)
    inspector.set_selection([point])
    inspector.set_draft_value("label", "Updated")
    inspector.set_draft_value("x", 10.0)
    inspector.set_draft_value("restraint.ux", True)

    assert inspector.apply()
    result = app.apply_queued_command()

    assert result.handled
    assert point.label == node.label == "Updated"
    assert node.x == 10.0
    assert node.restraint is not None and node.restraint.ux

    assert app.edit_controller.commands.undo().handled
    assert point.label == node.label == "Old"
    assert node.x == 1.0
    assert node.restraint is not None and not node.restraint.ux


def test_node_apply_updates_its_point_and_frame_apply_updates_its_line():
    app = _App()
    node = Node(point=Point(1, 2, 3), label="Node")
    app.project_service.project.math_model.add_node(node)
    inspector = InspectorController(app, app.project_service.catalog)
    inspector.set_selection([node])
    inspector.set_draft_value("label", "Updated Node")
    inspector.set_draft_value("y", 12.0)
    assert inspector.apply()
    assert app.apply_queued_command().handled
    assert node.label == node.point.label == "Updated Node"
    assert node.point.y == 12.0
    assert node.restraint is not None and node.restraint.is_free()

    node_j = Node(point=Point(5, 0, 0))
    frame = Frame(node_i=node, node_j=node_j, label="Frame")
    app.project_service.project.math_model.add_node(node_j)
    app.project_service.project.math_model.add_frame(frame)
    inspector.set_selection([frame])
    inspector.set_draft_value("label", "Updated Frame")
    inspector.set_draft_value("rotation_deg", 30.0)
    assert inspector.apply()
    assert app.apply_queued_command().handled
    assert frame.label == frame.line.label == "Updated Frame"
    assert frame.rotation_deg == 30.0


def test_link_and_area_apply_update_geometry_and_structural_fields():
    app = _App()
    model = app.project_service.project.math_model
    node_i = Node(point=Point(0, 0, 0))
    node_j = Node(point=Point(5, 0, 0))
    node_k = Node(point=Point(0, 5, 0))
    for node in (node_i, node_j, node_k):
        model.add_node(node)

    link = Link(node_i=node_i, node_j=node_j, label="Link")
    model.add_link(link)
    inspector = InspectorController(app, app.project_service.catalog)
    inspector.set_selection([link])
    inspector.set_draft_value("label", "Updated Link")
    inspector.set_draft_value("propname", "LINK2")
    assert inspector.apply()
    assert app.apply_queued_command().handled
    assert link.label == link.line.label == "Updated Link"
    assert link.propname == "LINK2"

    section = AreaSection(name="Slab")
    app.project_service.project.area_sections[section.name] = section
    polygon = Polygon(points=[node_i.point, node_j.point, node_k.point], label="Area")
    area = Area(polygon=polygon, nodes=[node_i, node_j, node_k], label="Area")
    model.add_area(area)
    inspector.set_selection([area])
    inspector.set_draft_value("label", "Updated Area")
    inspector.set_draft_value("section_name", section.name)
    inspector.set_draft_value("thickness", 15.0)
    assert inspector.apply()
    assert app.apply_queued_command().handled
    assert area.label == area.polygon.label == "Updated Area"
    assert area.area_section is section
    assert area.section_name == section.name
    assert area.thickness == 15.0
