from domain.element import Line, Point, Polygon
from domain.math_model import MathModel
from domain.scene import Scene
from geometry.geometry_processor import GeometryProcessor


def test_processed_geometry_includes_math_model_lines_and_polygons():
    scene = Scene()
    scene.points = {}
    scene.lines = {}
    scene.polygons = {}
    scene.solids = {}

    model = MathModel()
    p1 = Point(0, 0, 0)
    p2 = Point(100, 0, 0)
    p3 = Point(100, 100, 0)
    p4 = Point(0, 100, 0)
    model.add_line(Line(p1, p2))
    model.add_polygon(Polygon([p1, p2, p3, p4]))

    result = GeometryProcessor.process(scene, None, model)

    assert len(result.lines) == 1
    assert len(result.polygons) == 1
