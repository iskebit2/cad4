from domain.element import Line, Point, Polygon
from domain.project import Project


def test_saves_and_loads_drawing_lines_and_polygons(tmp_path):
    project = Project()
    points = [
        Point(0.0, 0.0, 0.0),
        Point(2.0, 0.0, 1.0),
        Point(1.0, 3.0, 2.0),
    ]
    line = Line(p1=points[0], p2=points[1])
    polygon = Polygon(points=points)
    for point in points:
        project.math_model.add_point(point)
    project.math_model.add_line(line)
    project.math_model.add_polygon(polygon)

    project_path = tmp_path / "drawing.cd4"
    project.save(str(project_path))
    loaded = Project.load(str(project_path))

    loaded_line = loaded.math_model.lines[line.unique_id]
    loaded_polygon = loaded.math_model.polygons[polygon.unique_id]
    loaded_points = loaded.math_model.points

    assert loaded_line.p1.coords == points[0].coords
    assert loaded_line.p2.coords == points[1].coords
    assert [point.coords for point in loaded_polygon.points] == [
        point.coords for point in points
    ]
    assert loaded_line.p1 is loaded_points[points[0].unique_id]
    assert loaded_polygon.points[0] is loaded_line.p1
