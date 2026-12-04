from pyglm import glm

from core.marquee_selector import MarqueeSelector
from domain.element import Point
from domain.math_model import MathModel


class _Camera:
    def get_projection_matrix(self):
        return glm.mat4(1.0)

    def get_view_matrix(self):
        return glm.mat4(1.0)


class _Engine:
    def __init__(self, math_model):
        self.math_model = math_model
        self.cam = _Camera()
        self.w = 100
        self.h = 100
        self.viewport_manager = None


def test_marquee_selects_drawing_points():
    math_model = MathModel()
    point = Point(0.0, 0.0, 0.0)
    math_model.add_point(point)
    selector = MarqueeSelector(_Engine(math_model), None, None)

    selector.start_selection(45, 45)
    selector.update_selection(55, 55)

    assert selector._get_elements() == [point]
