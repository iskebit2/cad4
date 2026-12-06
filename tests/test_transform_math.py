import math

import pytest

from app.commands.transform_math import (
    collect_movables,
    rotation,
    signed_angle_deg,
    translation,
    ucs_normal,
)


class N:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class F:
    def __init__(self, a, b):
        self.node_i, self.node_j = a, b


class A:
    def __init__(self, nodes):
        self.nodes = nodes


class U:
    u = (1, 0, 0)
    v = (0, 1, 0)


def close(p, q, tol=1e-9):
    return all(abs(a - b) < tol for a, b in zip(p, q))


def test_translation():
    assert translation(1, 2, 3)((1, 1, 1)) == (2, 3, 4)


def test_rotation_z_90():
    assert close(rotation((0, 0, 0), (0, 0, 1), 90)((1, 0, 0)), (0, 1, 0))


def test_rotation_about_center():
    assert close(rotation((1, 1, 0), (0, 0, 1), 180)((2, 1, 0)), (0, 1, 0))


def test_rotation_axis_points_unchanged():
    assert close(rotation((0, 0, 0), (1, 1, 0), 37)((2, 2, 0)), (2, 2, 0))


def test_rotation_zero_axis():
    with pytest.raises(ValueError):
        rotation((0, 0, 0), (0, 0, 0), 10)


def test_signed_angle():
    assert abs(signed_angle_deg((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)) - 90) < 1e-9
    assert abs(signed_angle_deg((0, 0, 0), (1, 0, 0), (0, -1, 0), (0, 0, 1)) + 90) < 1e-9
    assert abs(abs(signed_angle_deg((0, 0, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1))) - 180) < 1e-9


def test_signed_angle_degenerate():
    with pytest.raises(ValueError):
        signed_angle_deg((0, 0, 0), (0, 0, 0), (1, 0, 0), (0, 0, 1))


def test_ucs_normal():
    assert close(ucs_normal(U()), (0, 0, 1))
    assert close(ucs_normal(None), (0, 0, 1))


def test_collect_dedupes_shared_nodes():
    a, b, c = N(0, 0, 0), N(1, 0, 0), N(2, 0, 0)
    out = collect_movables([F(a, b), F(b, c), A([a, b, c]), a])
    assert len(out) == 3 and set(map(id, out)) == {id(a), id(b), id(c)}


def test_collect_ignores_none_and_unknown():
    assert collect_movables([None, object()]) == []
