from domain.element import Area, Frame, Line, Link, Node, Point, Polygon


def test_frame_creates_structural_nodes_for_unbound_line_endpoints():
    frame = Frame(line=Line(Point(0, 0, 0), Point(5, 0, 0)))

    assert frame.node_i is not None
    assert frame.node_j is not None
    assert frame.line.p1.structural_node is frame.node_i
    assert frame.line.p2.structural_node is frame.node_j


def test_frame_connects_explicit_nodes_and_creates_its_line():
    node_i = Node(point=Point(0, 0, 0))
    node_j = Node(point=Point(5, 0, 0))

    frame = Frame(node_i=node_i, node_j=node_j)

    assert frame.node_i is node_i
    assert frame.node_j is node_j
    assert frame.line.p1 is node_i.point
    assert frame.line.p2 is node_j.point


def test_link_and_area_create_structural_nodes_for_unbound_points():
    link_line = Line(Point(0, 0, 0), Point(5, 0, 0))
    link = Link(line=link_line)
    polygon = Polygon(points=[Point(0, 0, 0), Point(5, 0, 0), Point(0, 5, 0)])
    area = Area(polygon=polygon)

    assert link.node_i is link_line.p1.structural_node
    assert link.node_j is link_line.p2.structural_node
    assert len(area.nodes) == len(polygon.points)
    assert all(point.structural_node is not None for point in polygon.points)
