"""polygon_loads_to_frame_transfer.py için testler.

Çalıştırma:
    
    pytest tests/test_polygon_loads.py -v

Test edilen modül şu sırayla aranır:
    1. PLFT_PATH ortam değişkeni
    2. bu dosyayla aynı klasör
    3. ../tools ve ../../tools

Modülün dış bağımlılıkları (data.enums, domain.definition, utils.assoc_utils,
utils.geometry_utils) bu dosyadaki küçük SAHTE sınıflarla değiştirilir; böylece
testler projenin geri kalanından bağımsız ve hızlı çalışır. Gerçek sınıflarla
entegrasyon testi için ayrıca proje içinde bir test yazılmalıdır.

Birimler: testlerde uzunluklar mm varsayılmıştır (modülün varsayılan step=200 değeri).
"""
from __future__ import annotations

import importlib.util
import math
import os
import sys
import time
import types
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest

MODULE_FILE = "polygon_loads_to_frame_transfer.py"


# ============================================================================
# SAHTE BAĞIMLILIKLAR
# ============================================================================
class DistType(Enum):
    ONE_WAY = "one_way"
    ONE_WAY_U1 = "one_way_u1"
    ONE_WAY_U2 = "one_way_u2"
    TWO_WAY = "two_way"

    @property
    def is_two_way(self) -> bool:
        return self is DistType.TWO_WAY

    @classmethod
    def from_input(cls, value):
        if isinstance(value, cls):
            return value
        return cls[str(value).upper()]


class LoadDirection(Enum):
    LOCAL_1 = "local_1"
    LOCAL_2 = "local_2"
    LOCAL_3 = "local_3"
    GLOBAL_X = "global_x"
    GLOBAL_Y = "global_y"
    GLOBAL_Z = "global_z"
    GRAVITY = "gravity"


@dataclass(frozen=True)
class AreaUniformLoad:
    pattern_name: str
    direction: LoadDirection
    coordinate_system: str
    value: float


@dataclass
class _Seg:
    x1: float
    x2: float
    q1: float
    q2: float


class FrameDistributedLoad:
    def __init__(self, pattern_name, coord_sys, load_dir, mode="REPLACE",
                 force_or_moment="Force", direction=None, coordinate_system=None,
                 dist_type="one_way"):
        self.pattern_name = pattern_name
        self.coord_sys = coord_sys
        self.load_dir = load_dir
        self.mode = mode
        self.force_or_moment = force_or_moment
        self.direction = direction
        self.coordinate_system = coordinate_system
        self.dist_type = dist_type
        self.segments: list[_Seg] = []

    @property
    def key(self):
        return (self.pattern_name, self.load_dir, self.coord_sys, self.force_or_moment)

    def add_segment(self, x1, x2, q1, q2):
        self.segments.append(_Seg(float(x1), float(x2), float(q1), float(q2)))

    def clear(self):
        self.segments.clear()

    def copy(self):
        new = FrameDistributedLoad(
            self.pattern_name, self.coord_sys, self.load_dir, self.mode,
            self.force_or_moment, self.direction, self.coordinate_system, self.dist_type,
        )
        new.segments = [_Seg(s.x1, s.x2, s.q1, s.q2) for s in self.segments]
        return new


class Node:
    def __init__(self, x, y, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)


class StubFrame:
    def __init__(self, uid, p_i, p_j, R=None):
        self.unique_id = uid
        self.node_i = Node(*p_i)
        self.node_j = Node(*p_j)
        self._R = np.eye(3) if R is None else np.asarray(R, dtype=float)
        self.dist_load_sets: dict = {}
        self.dirty_count = 0
        self.matrix_calls = 0

    def get_transformation_matrix(self):
        self.matrix_calls += 1
        return self._R

    def mark_dirty(self):
        self.dirty_count += 1


class StubPolygon:
    def __init__(self, pts):
        self.points = [Node(*p) for p in pts]


def _polygon_unit_normal(polygon):
    pts = np.array([[n.x, n.y, n.z] for n in polygon.points], dtype=float)
    nxt = np.roll(pts, -1, axis=0)
    normal = np.array([
        np.sum((pts[:, 1] - nxt[:, 1]) * (pts[:, 2] + nxt[:, 2])),
        np.sum((pts[:, 2] - nxt[:, 2]) * (pts[:, 0] + nxt[:, 0])),
        np.sum((pts[:, 0] - nxt[:, 0]) * (pts[:, 1] + nxt[:, 1])),
    ])
    length = np.linalg.norm(normal)
    return normal / length if length > 1e-12 else np.zeros(3)


def _build_stub_modules() -> dict:
    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        return m

    return {
        "data": mod("data"),
        "domain": mod("domain"),
        "utils": mod("utils"),
        "data.enums": mod("data.enums", DistType=DistType, LoadDirection=LoadDirection),
        "domain.definition": mod(
            "domain.definition",
            AreaUniformLoad=AreaUniformLoad,
            FrameDistributedLoad=FrameDistributedLoad,
        ),
        "utils.assoc_utils": mod(
            "utils.assoc_utils",
            frame_endpoints=lambda f: (f.node_i, f.node_j),
            polygon_unit_normal=_polygon_unit_normal,
        ),
        "utils.geometry_utils": mod(
            "utils.geometry_utils",
            coords=lambda n: (n.x, n.y, n.z),
            poly_points=lambda p: p.points,
        ),
    }


def _find_module_path() -> Path:
    env = os.environ.get("PLFT_PATH")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent
    for candidate in (here, here.parent / "tools", here.parent.parent / "tools"):
        if (candidate / MODULE_FILE).exists():
            return candidate / MODULE_FILE
    raise FileNotFoundError(f"{MODULE_FILE} bulunamadı (PLFT_PATH ile belirtin).")


@pytest.fixture(scope="module")
def m():
    """Test edilen modül (sahte bağımlılıklarla yüklenmiş)."""
    path = _find_module_path()
    name = "plft_under_test"
    with mock.patch.dict(sys.modules, _build_stub_modules()):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module        # dataclass'lar için gerekli
        spec.loader.exec_module(module)
    return module


# ============================================================================
# YARDIMCILAR
# ============================================================================
RECT_W, RECT_H = 6000.0, 4000.0
RECT = [(0, 0, 0), (RECT_W, 0, 0), (RECT_W, RECT_H, 0), (0, RECT_H, 0)]
# Kiriş yerel eksenleri (satırlar e1, e2, e3):
R_E3_UP = np.eye(3)                                            # e3 = +Z
R_E3_DOWN = np.array([[1, 0, 0], [0, -1, 0], [0, 0, -1]], float)  # e3 = -Z
R_E2_UP = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)     # e2 = +Z


def area_load(value=-1.0, pattern="DEAD", direction=LoadDirection.GRAVITY, cs="Global"):
    return AreaUniformLoad(pattern, direction, cs, value)


def model_of(*frames):
    return SimpleNamespace(frames={f.unique_id: f for f in frames})


def analysis_of(frames, dist=DistType.ONE_WAY, loads=()):
    return SimpleNamespace(
        associated_frame_ids=[f.unique_id for f in frames],
        transfer_dist_type=dist,
        assigned_loads=list(loads),
    )


def run(m_, frames, polygon_pts=RECT, loads=None, dist=DistType.ONE_WAY, **kw):
    loads = [area_load()] if loads is None else loads
    return m_.build_polygon_frame_loads(
        model_of(*frames),
        StubPolygon(polygon_pts),
        loads,
        analysis_data=analysis_of(frames, dist),
        dist_type=dist,
        **kw,
    )


def force_of(load_set, length):
    """Yük setinin toplam kuvveti = L * ∫q dt (segmentler 0..1 bağıl konumda)."""
    return length * sum((s.x2 - s.x1) * 0.5 * (s.q1 + s.q2) for s in load_set.segments)


def total_force(result, frames, key_filter=None):
    """Verilen kirişlere aktarılan toplam kuvvet (sonuçta başka kirişler de olabilir)."""
    total = 0.0
    for f in frames:
        length = float(np.linalg.norm(
            np.array([f.node_j.x - f.node_i.x, f.node_j.y - f.node_i.y, f.node_j.z - f.node_i.z])))
        for key, ls in result.get(f.unique_id, {}).items():
            if key_filter is None or key_filter(key):
                total += force_of(ls, length)
    return total


def two_edge_beams(R=R_E3_UP):
    return [
        StubFrame(1, (0, 0, 0), (RECT_W, 0, 0), R),
        StubFrame(2, (0, RECT_H, 0), (RECT_W, RECT_H, 0), R),
    ]


def four_edge_beams(R=R_E3_UP):
    return two_edge_beams(R) + [
        StubFrame(3, (0, 0, 0), (0, RECT_H, 0), R),
        StubFrame(4, (RECT_W, 0, 0), (RECT_W, RECT_H, 0), R),
    ]


def piecewise_eval(segments, x):
    """normalize_segments çıktısının x'teki değeri (kesikli noktalardan uzakta)."""
    for a, b, qa, qb in segments:
        if a <= x <= b:
            return qa + (qb - qa) * (x - a) / (b - a)
    return 0.0


def raw_eval(raw, x):
    total = 0.0
    for x1, x2, q1, q2 in raw:
        if x2 < x1:
            x1, x2, q1, q2 = x2, x1, q2, q1
        if x1 <= x <= x2 and 0.0 <= x <= 1.0:
            total += q1 + (q2 - q1) * (x - x1) / (x2 - x1)
    return total


# ============================================================================
# normalize_segments
# ============================================================================
class TestNormalizeSegments:
    def test_empty_and_zero(self, m):
        assert m.normalize_segments([]) == []
        assert m.normalize_segments([(0, 1, 0.0, 0.0)]) == []

    def test_single_segment_unchanged(self, m):
        assert m.normalize_segments([(0.0, 1.0, 5.0, 5.0)]) == [(0.0, 1.0, 5.0, 5.0)]

    def test_reversed_endpoints_are_swapped(self, m):
        out = m.normalize_segments([(1.0, 0.0, 8.0, 2.0)])
        assert out == [(0.0, 1.0, 2.0, 8.0)]

    def test_clipped_to_unit_interval(self, m):
        out = m.normalize_segments([(-1.0, 2.0, 0.0, 3.0)])      # q(x) = 1 + x
        assert len(out) == 1
        a, b, qa, qb = out[0]
        assert (a, b) == (0.0, 1.0)
        assert qa == pytest.approx(1.0) and qb == pytest.approx(2.0)

    def test_overlap_is_summed(self, m):
        out = m.normalize_segments([(0, 1, 10, 10), (0.5, 1, 5, 5)])
        assert out == [(0.0, 0.5, 10.0, 10.0), (0.5, 1.0, 15.0, 15.0)]

    def test_collinear_pieces_are_merged(self, m):
        out = m.normalize_segments([(0, 0.5, 0, 5), (0.5, 1, 5, 10)])
        assert len(out) == 1
        assert out[0][0] == 0.0 and out[0][1] == 1.0
        assert out[0][2] == pytest.approx(0.0) and out[0][3] == pytest.approx(10.0)

    def test_step_is_not_merged(self, m):
        out = m.normalize_segments([(0, 0.5, 10, 10), (0.5, 1, 20, 20)])
        assert len(out) == 2

    def test_cancelling_loads_vanish(self, m):
        assert m.normalize_segments([(0, 1, 4, 4), (0, 1, -4, -4)]) == []

    def test_gap_is_preserved(self, m):
        out = m.normalize_segments([(0, 0.25, 3, 3), (0.75, 1, 3, 3)])
        assert out == [(0.0, 0.25, 3.0, 3.0), (0.75, 1.0, 3.0, 3.0)]

    def test_accepts_objects_with_attributes(self, m):
        seg = SimpleNamespace(x1=0.0, x2=1.0, q1=2.0, q2=2.0)
        assert m.normalize_segments([seg]) == [(0.0, 1.0, 2.0, 2.0)]

    def test_simplify_reduces_pieces_within_tolerance(self, m):
        raw = [(i / 10, (i + 1) / 10, 100 + 0.1 * (i % 2), 100 + 0.1 * (i % 2)) for i in range(10)]
        exact = m.normalize_segments(raw)
        simple = m.normalize_segments(raw, simplify_rel=0.01)
        assert len(simple) < len(exact)
        assert len(simple) == 1

    def test_random_inputs_match_pointwise_oracle(self, m):
        rng = np.random.default_rng(1234)
        for _ in range(40):
            n = int(rng.integers(1, 9))
            raw = []
            for _ in range(n):
                x1, x2 = rng.uniform(-0.2, 1.2, 2)
                if abs(x2 - x1) < 1e-3:
                    x2 = x1 + 0.05
                raw.append((float(x1), float(x2), float(rng.uniform(-5, 5)), float(rng.uniform(-5, 5))))
            out = m.normalize_segments(raw, decimals=12)
            for x in rng.uniform(0.001, 0.999, 25):
                assert piecewise_eval(out, x) == pytest.approx(raw_eval(raw, x), abs=1e-6)

    def test_many_segments_performance(self, m):
        rng = np.random.default_rng(7)
        raw = []
        for _ in range(600):
            x1 = float(rng.uniform(0, 0.9))
            raw.append((x1, x1 + float(rng.uniform(0.01, 0.1)), float(rng.uniform(1, 5)), float(rng.uniform(1, 5))))
        t0 = time.perf_counter()
        out = m.normalize_segments(raw)
        assert out
        assert time.perf_counter() - t0 < 5.0


# ============================================================================
# merge_frame_distributed_loads
# ============================================================================
def make_set(m_, pattern="DEAD", load_dir="3", cs="Local", segs=((0, 1, 10, 10),)):
    ls = m_.FrameDistributedLoad(pattern, cs, load_dir)
    for s in segs:
        ls.add_segment(*s)
    return ls


class TestMerge:
    def test_invalid_mode(self, m):
        with pytest.raises(ValueError):
            m.merge_frame_distributed_loads(model_of(), {}, "nonsense")

    def test_replace_creates_and_overwrites(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        s1 = make_set(m, segs=((0, 1, 10, 10),))
        staged = {1: {s1.key: s1}}
        assert m.merge_frame_distributed_loads(model_of(fr), staged, "replace") == [1]
        assert fr.dist_load_sets[s1.key].segments[0].q1 == 10

        s2 = make_set(m, segs=((0, 1, 3, 3),))
        m.merge_frame_distributed_loads(model_of(fr), {1: {s2.key: s2}}, "replace")
        assert [s.q1 for s in fr.dist_load_sets[s2.key].segments] == [3]
        assert fr.dirty_count == 2

    def test_replace_stores_a_copy(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        s1 = make_set(m)
        m.merge_frame_distributed_loads(model_of(fr), {1: {s1.key: s1}}, "replace")
        s1.add_segment(0, 1, 99, 99)
        assert len(fr.dist_load_sets[s1.key].segments) == 1

    def test_add_sums_loads(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        a = make_set(m, segs=((0, 1, 10, 10),))
        b = make_set(m, segs=((0, 0.5, 5, 5),))
        m.merge_frame_distributed_loads(model_of(fr), {1: {a.key: a}}, "add")
        m.merge_frame_distributed_loads(model_of(fr), {1: {b.key: b}}, "add")
        segs = [(s.x1, s.x2, s.q1, s.q2) for s in fr.dist_load_sets[a.key].segments]
        assert segs == [(0.0, 0.5, 15.0, 15.0), (0.5, 1.0, 10.0, 10.0)]

    def test_add_that_cancels_removes_the_empty_set(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        a = make_set(m, segs=((0, 1, 10, 10),))
        b = make_set(m, segs=((0, 1, -10, -10),))
        m.merge_frame_distributed_loads(model_of(fr), {1: {a.key: a}}, "add")
        m.merge_frame_distributed_loads(model_of(fr), {1: {b.key: b}}, "add")
        assert a.key not in fr.dist_load_sets

    def test_all_load_sets_of_a_frame_are_merged(self, m):
        """Regresyon: any(<generator>) ilk True'da durup diğer setleri atlıyordu."""
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        dead = make_set(m, pattern="DEAD")
        live = make_set(m, pattern="LIVE")
        snow = make_set(m, pattern="SNOW", cs="Global", load_dir="7")
        staged = {1: {dead.key: dead, live.key: live, snow.key: snow}}
        touched = m.merge_frame_distributed_loads(model_of(fr), staged, "replace")
        assert touched == [1]
        assert set(fr.dist_load_sets) == {dead.key, live.key, snow.key}
        assert fr.dirty_count == 1          # kiriş başına tek kez işaretlenir

    def test_delete_exact_key(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        a, b = make_set(m, pattern="DEAD"), make_set(m, pattern="LIVE")
        fr.dist_load_sets = {a.key: a.copy(), b.key: b.copy()}
        assert m.merge_frame_distributed_loads(model_of(fr), {1: {a.key: a}}, "delete") == [1]
        assert set(fr.dist_load_sets) == {b.key}

    def test_delete_falls_back_to_pattern(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        stored = make_set(m, pattern="DEAD", load_dir="2")
        fr.dist_load_sets = {stored.key: stored.copy()}
        incoming = make_set(m, pattern="DEAD", load_dir="3")      # farklı yön
        touched = m.merge_frame_distributed_loads(model_of(fr), {1: {incoming.key: incoming}}, "delete")
        assert touched == [1] and fr.dist_load_sets == {}

    def test_delete_missing_is_not_touched(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        a = make_set(m)
        assert m.merge_frame_distributed_loads(model_of(fr), {1: {a.key: a}}, "delete") == []
        assert fr.dirty_count == 0

    def test_unknown_frame_is_ignored(self, m):
        a = make_set(m)
        assert m.merge_frame_distributed_loads(model_of(), {99: {a.key: a}}, "replace") == []

    def test_mode_is_case_insensitive(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        a = make_set(m)
        assert m.merge_frame_distributed_loads(model_of(fr), {1: {a.key: a}}, "REPLACE") == [1]


# ============================================================================
# Geometri yardımcıları
# ============================================================================
SQUARE = np.array([[0, 0], [10, 0], [10, 10], [0, 10]], float)


class TestGeometry:
    def test_polygon_area(self, m):
        assert m._polygon_area(SQUARE) == pytest.approx(100.0)
        assert m._polygon_area(SQUARE[::-1]) == pytest.approx(100.0)
        assert m._polygon_area(SQUARE[:2]) == 0.0

    def test_clean_ring_removes_duplicates_and_closing_point(self, m):
        ring = np.array([[0, 0], [0, 0], [1, 0], [1, 1], [0, 0]], float)
        assert len(m._clean_ring(ring)) == 3

    def test_clean_ring_empty_input(self, m):
        assert len(m._clean_ring(np.empty((0, 2)))) == 0

    def test_points_in_polygon_basic(self, m):
        pts = np.array([[5, 5], [11, 5], [-1, 5], [5, 11], [0, 5], [10, 10], [5, 0]], float)
        assert m._points_in_polygon(pts, SQUARE).tolist() == [True, False, False, False, True, True, True]

    def test_points_in_polygon_concave(self, m):
        ell = np.array([[0, 0], [10, 0], [10, 4], [4, 4], [4, 10], [0, 10]], float)
        pts = np.array([[2, 8], [8, 2], [8, 8], [5, 5]], float)
        assert m._points_in_polygon(pts, ell).tolist() == [True, True, False, False]

    def test_points_in_polygon_large_input_matches_reference(self, m):
        """Büyük nokta kümesi (parçalı hesap) dışbükey çokgende referansla aynı olmalı."""
        k = 40
        ang = np.linspace(0, 2 * np.pi, k, endpoint=False)
        poly = np.column_stack((50 * np.cos(ang), 50 * np.sin(ang)))
        rng = np.random.default_rng(0)
        pts = rng.uniform(-60, 60, (200_000, 2))
        got = m._points_in_polygon(pts, poly)

        nxt = np.roll(poly, -1, axis=0)
        edge = nxt - poly
        rel = pts[:, None, :] - poly[None, :, :]
        cross = edge[None, :, 0] * rel[:, :, 1] - edge[None, :, 1] * rel[:, :, 0]
        ref = (cross >= -1e-9).all(axis=1)
        assert (got == ref).mean() > 0.99999

    def test_clip_axis_halves_area(self, m):
        half = m._clip_axis(list(SQUARE), 0, None, 5.0)
        assert m._polygon_area(half) == pytest.approx(50.0)
        band = m._clip_axis(list(SQUARE), 1, 2.0, 7.0)
        assert m._polygon_area(band) == pytest.approx(50.0)
        assert m._clip_axis(list(SQUARE), 0, 20.0, None) == [] or m._polygon_area(m._clip_axis(list(SQUARE), 0, 20.0, None)) == 0.0

    def test_segment_intervals_through_rectangle(self, m):
        out = m._segment_polygon_intervals(np.array([-5.0, 5.0]), np.array([15.0, 5.0]), SQUARE)
        assert len(out) == 1
        assert out[0][0] == pytest.approx(0.25) and out[0][1] == pytest.approx(0.75)

    def test_segment_intervals_outside(self, m):
        assert m._segment_polygon_intervals(np.array([-5.0, 20.0]), np.array([15.0, 20.0]), SQUARE) == []

    def test_segment_intervals_on_boundary_counts_as_inside(self, m):
        out = m._segment_polygon_intervals(np.array([0.0, 0.0]), np.array([10.0, 0.0]), SQUARE)
        assert out == [(0.0, 1.0)]

    def test_segment_intervals_concave_gives_two_pieces(self, m):
        u_shape = np.array([[0, 0], [10, 0], [10, 10], [7, 10], [7, 3], [3, 3], [3, 10], [0, 10]], float)
        out = m._segment_polygon_intervals(np.array([-1.0, 6.0]), np.array([11.0, 6.0]), u_shape)
        assert len(out) == 2

    def test_segment_through_reflex_vertex_is_one_interval(self, m):
        """Regresyon: poligon köşesinden geçen kiriş bitişik iki aralığa bölünüyordu."""
        ell = np.array([[0, 0], [10, 0], [10, 4], [4, 4], [4, 10], [0, 10]], float)
        out = m._segment_polygon_intervals(np.array([-1.0, 4.0]), np.array([11.0, 4.0]), ell)
        assert len(out) == 1
        assert out[0][0] == pytest.approx(1 / 12) and out[0][1] == pytest.approx(11 / 12)

    def test_zero_length_segment(self, m):
        assert m._segment_polygon_intervals(np.array([1.0, 1.0]), np.array([1.0, 1.0]), SQUARE) == []


class TestBuildPlane:
    def test_horizontal_square(self, m):
        plane, outline = m._build_plane(StubPolygon(RECT))
        assert np.allclose(plane.normal, [0, 0, 1])
        assert np.allclose(plane.u, [1, 0, 0]) and np.allclose(plane.v, [0, 1, 0])
        assert m._polygon_area(outline) == pytest.approx(RECT_W * RECT_H)

    def test_tilted_plane_area_is_preserved(self, m):
        pts = [(0, 0, 0), (4000, 0, 0), (4000, 3000, 1500), (0, 3000, 1500)]
        plane, outline = m._build_plane(StubPolygon(pts))
        assert m._polygon_area(outline) == pytest.approx(4000 * math.hypot(3000, 1500))
        assert abs(plane.normal @ plane.u) < 1e-12

    def test_duplicate_first_vertex(self, m):
        """Regresyon: ilk iki nokta çakışıksa 'ilk kenar geçersiz' hatası veriyordu."""
        pts = [(0, 0, 0)] + RECT
        plane, outline = m._build_plane(StubPolygon(pts))
        assert m._polygon_area(outline) == pytest.approx(RECT_W * RECT_H)

    def test_degenerate_polygon(self, m):
        with pytest.raises(ValueError):
            m._build_plane(StubPolygon([(0, 0, 0), (1, 0, 0), (2, 0, 0)]))

    def test_strongly_non_planar(self, m):
        pts = [(0, 0, 0), (1000, 0, 0), (1000, 1000, 600), (0, 1000, 0), (500, 500, -600)]
        with pytest.raises(ValueError):
            m._build_plane(StubPolygon(pts))

    def test_slightly_non_planar_is_projected(self, m):
        pts = [(0, 0, 0), (1000, 0, 0), (1000, 1000, 0.5), (0, 1000, 0)]
        plane, outline = m._build_plane(StubPolygon(pts))
        assert len(outline) == 4


class TestProjectFrame:
    def setup_method(self):
        self.outline = SQUARE.copy()
        self.plane = SimpleNamespace()

    def _plane(self, m):
        return m._Plane(np.zeros(3), np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0]))

    def test_frame_inside(self, m):
        fr = StubFrame(1, (0, 5, 0), (10, 5, 0))
        proj = m._project_frame(fr, self._plane(m), self.outline)
        assert proj.effective_length == pytest.approx(10.0)
        assert proj.full_length == pytest.approx(10.0)
        assert proj.midpoint == pytest.approx([5.0, 5.0])

    def test_frame_partially_inside(self, m):
        fr = StubFrame(1, (-10, 5, 0), (10, 5, 0))
        proj = m._project_frame(fr, self._plane(m), self.outline)
        assert proj.effective_length == pytest.approx(10.0)
        assert proj.full_length == pytest.approx(20.0)
        assert proj.midpoint == pytest.approx([5.0, 5.0])

    def test_frame_off_plane_or_outside_or_degenerate(self, m):
        plane = self._plane(m)
        assert m._project_frame(StubFrame(1, (0, 5, 100), (10, 5, 100)), plane, self.outline) is None
        assert m._project_frame(StubFrame(2, (20, 5, 0), (30, 5, 0)), plane, self.outline) is None
        assert m._project_frame(StubFrame(3, (5, 5, 0), (5, 5, 0)), plane, self.outline) is None

    def test_frame_without_nodes(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        fr.node_i = None
        assert m._project_frame(fr, self._plane(m), self.outline) is None


# ============================================================================
# Profil yardımcıları
# ============================================================================
class TestSmoothing:
    def test_uniform_is_constant(self, m):
        assert np.allclose(m._smooth_nodes(np.full(6, 5.0)), 5.0)

    def test_single_bin(self, m):
        assert np.allclose(m._smooth_nodes(np.array([3.0])), [3.0, 3.0])

    def test_integral_is_conserved(self, m):
        q = np.array([1.0, 2.0, 5.0, 9.0, 4.0, 1.0])
        nodes = m._smooth_nodes(q)
        integral = float((0.5 * (nodes[:-1] + nodes[1:])).sum())
        assert integral == pytest.approx(q.sum())

    def test_zero_net_mixed_sign_profile_is_not_erased(self, m):
        """Regresyon: net toplamı 0 olan (+/−) profil sıfırla çarpılıp siliniyordu."""
        q = np.array([4.0, 1.0, -2.0, -3.0])          # toplam = 0, simetrik değil
        nodes = m._smooth_nodes(q)
        assert np.abs(nodes).max() > 0.5
        assert nodes[0] > 0 > nodes[-1]

    def test_edge_node_never_flips_sign(self, m):
        assert m._edge_node(1.0, 5.0) == 0.0
        assert m._edge_node(2.0, 1.0) == 3.0


class TestEffectiveMapping:
    def test_single_interval_identity(self, m):
        segs = [(0.0, 0.5, 2.0, 2.0), (0.5, 1.0, 4.0, 4.0)]
        out = m._effective_to_relative(segs, [(0.0, 1.0)])
        assert out == [(0.0, 0.5, 2.0, 2.0), (0.5, 1.0, 4.0, 4.0)]

    def test_two_intervals_are_mapped_and_gap_kept(self, m):
        out = m._effective_to_relative([(0.0, 1.0, 6.0, 6.0)], [(0.0, 0.25), (0.75, 1.0)])
        assert [(round(a, 9), round(b, 9)) for a, b, *_ in out] == [(0.0, 0.25), (0.75, 1.0)]

    def test_effective_position_skips_gaps(self, m):
        proj = SimpleNamespace(intervals=[(0.0, 0.25), (0.75, 1.0)], full_length=100.0)
        pos = m._effective_position(np.array([0.0, 0.25, 0.5, 0.75, 1.0]), proj)
        assert pos.tolist() == pytest.approx([0.0, 25.0, 25.0, 25.0, 50.0])


# ============================================================================
# Yön eşleme
# ============================================================================
class TestFrameDirections:
    def plane(self, m):
        return m._Plane(np.zeros(3), np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0]))

    def test_global_directions(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        assert m._frame_directions(fr, LoadDirection.GRAVITY, self.plane(m)) == [(("Global", "7"), 1.0)]
        assert m._frame_directions(fr, LoadDirection.GLOBAL_X, self.plane(m)) == [(("Global", "4"), 1.0)]

    def test_local_3_same_and_opposite(self, m):
        up = StubFrame(1, (0, 0, 0), (1, 0, 0), R_E3_UP)
        down = StubFrame(2, (0, 0, 0), (1, 0, 0), R_E3_DOWN)
        assert m._frame_directions(up, LoadDirection.LOCAL_3, self.plane(m)) == [(("Local", "3"), 1.0)]
        assert m._frame_directions(down, LoadDirection.LOCAL_3, self.plane(m)) == [(("Local", "3"), -1.0)]

    def test_local_2_axis_is_chosen_when_closer(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0), R_E2_UP)
        assert m._frame_directions(fr, LoadDirection.LOCAL_3, self.plane(m)) == [(("Local", "2"), 1.0)]

    def test_inclined_frame_split_and_single(self, m):
        c = math.sqrt(0.5)
        R = np.array([[1, 0, 0], [0, c, c], [0, -c, c]], float)
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0), R)
        single = m._frame_directions(fr, LoadDirection.LOCAL_3, self.plane(m))
        assert len(single) == 1
        split = m._frame_directions(fr, LoadDirection.LOCAL_3, self.plane(m), split_local_axes=True)
        assert {k for k, _ in split} == {("Local", "2"), ("Local", "3")}

    def test_axial_only_direction_gives_nothing(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0), R_E3_UP)
        assert m._frame_directions(fr, LoadDirection.LOCAL_1, self.plane(m)) == []

    def test_unsupported_direction(self, m):
        fr = StubFrame(1, (0, 0, 0), (1, 0, 0))
        with pytest.raises(ValueError):
            m._frame_directions(fr, "bogus", self.plane(m))


# ============================================================================
# Tributary alan (tek yönlü) 
# ============================================================================
def projections_for(m_, frames, pts=RECT):
    plane, outline = m_._build_plane(StubPolygon(pts))
    return outline, [m_._project_frame(f, plane, outline) for f in frames]


class TestTributary:
    def test_edge_beams_split_area_equally(self, m):
        outline, projs = projections_for(m, two_edge_beams())
        areas = m._tributary_areas(outline, projs, DistType.ONE_WAY)
        assert areas[1] == pytest.approx(RECT_W * RECT_H / 2)
        assert areas[2] == pytest.approx(RECT_W * RECT_H / 2)

    def test_total_area_is_conserved(self, m):
        frames = [StubFrame(i + 1, (0, y, 0), (RECT_W, y, 0)) for i, y in enumerate((300, 1500, 2100, 3900))]
        outline, projs = projections_for(m, frames)
        areas = m._tributary_areas(outline, projs, DistType.ONE_WAY)
        assert sum(areas.values()) == pytest.approx(RECT_W * RECT_H)

    def test_collinear_beams_share_strip_by_length(self, m):
        """Regresyon: v'si 1e-8 farklı eş doğrultulu kirişler ayrı grup sayılıyordu."""
        b1 = StubFrame(1, (0, 2000, 0), (2000, 2000, 0))
        b2 = StubFrame(2, (2000, 2000 + 1e-8, 0), (6000, 2000 + 1e-8, 0))
        outline, projs = projections_for(m, [b1, b2])
        areas = m._tributary_areas(outline, projs, DistType.ONE_WAY)
        q1 = areas[1] / projs[0].effective_length
        q2 = areas[2] / projs[1].effective_length
        assert q1 == pytest.approx(q2, rel=1e-6)          # aynı şerit -> aynı çizgisel yük
        assert q1 == pytest.approx(RECT_H, rel=1e-6)


# ============================================================================
# Uçtan uca: build_polygon_frame_loads
# ============================================================================
GRAVITY_KEY = ("DEAD", "7", "Global", "Force")


class TestBuildErrors:
    def test_missing_arguments(self, m):
        with pytest.raises(ValueError):
            m.build_polygon_frame_loads(None, StubPolygon(RECT), analysis_data=SimpleNamespace())
        with pytest.raises(ValueError):
            m.build_polygon_frame_loads(model_of(), None, analysis_data=SimpleNamespace())

    def test_polygon_with_two_points(self, m):
        with pytest.raises(ValueError, match="üç nokta"):
            m.build_polygon_frame_loads(model_of(), StubPolygon(RECT[:2]), analysis_data=SimpleNamespace())

    def test_requires_analysis_data(self, m):
        with pytest.raises(ValueError, match="PolygonAnalysisData"):
            m.build_polygon_frame_loads(model_of(), StubPolygon(RECT))

    def test_no_loads(self, m):
        frames = two_edge_beams()
        with pytest.raises(ValueError, match="alan yükü yok"):
            run(m, frames, loads=[])

    def test_no_frames_selected(self, m):
        ad = analysis_of([], DistType.ONE_WAY)
        with pytest.raises(ValueError, match="frame"):
            m.build_polygon_frame_loads(model_of(), StubPolygon(RECT), [area_load()], analysis_data=ad)

    def test_missing_frame(self, m):
        ad = SimpleNamespace(associated_frame_ids=[1, 42], transfer_dist_type=DistType.ONE_WAY, assigned_loads=[])
        fr = StubFrame(1, (0, 0, 0), (RECT_W, 0, 0))
        with pytest.raises(ValueError, match="42"):
            m.build_polygon_frame_loads(model_of(fr), StubPolygon(RECT), [area_load()], analysis_data=ad)

    def test_frames_off_plane(self, m):
        fr = StubFrame(1, (0, 0, 500), (RECT_W, 0, 500))
        with pytest.raises(ValueError, match="kesişmiyor"):
            run(m, [fr])

    def test_no_supporting_frames_for_direction(self, m):
        # tek yönlü (v ekseni) dağılımda yalnız Y'ye paralel kirişler var -> taşıyıcı yok
        fr = StubFrame(1, (0, 0, 0), (0, RECT_H, 0))
        with pytest.raises(ValueError, match="taşıyıcı"):
            run(m, [fr])

    def test_non_area_load_type(self, m):
        with pytest.raises(TypeError):
            run(m, two_edge_beams(), loads=[object()])

    def test_empty_pattern_name(self, m):
        with pytest.raises(ValueError, match="Pattern"):
            run(m, two_edge_beams(), loads=[area_load(pattern="")])


class TestOneWay:
    def test_edge_beams_get_half_each(self, m):
        frames = two_edge_beams()
        res = run(m, frames, loads=[area_load(-2.0)])
        assert set(res) == {1, 2}
        for fid in (1, 2):
            (ls,) = res[fid].values()
            assert len(ls.segments) == 1
            s = ls.segments[0]
            # tributary genişlik 2000 mm, değer -2 -> q = -4000
            assert (s.x1, s.x2) == (0.0, 1.0)
            assert s.q1 == pytest.approx(-4000.0) and s.q2 == pytest.approx(-4000.0)
        assert GRAVITY_KEY in res[1]

    def test_total_force_equals_pressure_times_area(self, m):
        frames = [StubFrame(i + 1, (0, y, 0), (RECT_W, y, 0)) for i, y in enumerate((0, 1000, 2500, 4000))]
        res = run(m, frames, loads=[area_load(-3.0)])
        assert total_force(res, frames) == pytest.approx(-3.0 * RECT_W * RECT_H, rel=1e-9)

    def test_multiple_loads_accumulate_under_distinct_keys(self, m):
        frames = two_edge_beams()
        res = run(m, frames, loads=[area_load(-1.0, "DEAD"), area_load(-0.5, "LIVE"), area_load(-0.25, "DEAD")])
        keys = set(res[1])
        assert keys == {("DEAD", "7", "Global", "Force"), ("LIVE", "7", "Global", "Force")}
        dead = res[1][("DEAD", "7", "Global", "Force")].segments[0]
        assert dead.q1 == pytest.approx(-1.25 * RECT_H / 2)

    def test_local_3_sign_follows_frame_orientation(self, m):
        up = run(m, two_edge_beams(R_E3_UP), loads=[area_load(-1.0, direction=LoadDirection.LOCAL_3, cs="Local")])
        down = run(m, two_edge_beams(R_E3_DOWN), loads=[area_load(-1.0, direction=LoadDirection.LOCAL_3, cs="Local")])
        k = ("DEAD", "3", "Local", "Force")
        assert up[1][k].segments[0].q1 < 0 < down[1][k].segments[0].q1

    def test_local_2_key_for_rotated_frames(self, m):
        res = run(m, two_edge_beams(R_E2_UP), loads=[area_load(-1.0, direction=LoadDirection.LOCAL_3, cs="Local")])
        assert ("DEAD", "2", "Local", "Force") in res[1]

    def test_partial_beam_inside_polygon(self, m):
        # kiriş poligonun dışına taşıyor: yük yalnız iç kısma bağıl konumda uygulanır
        fr = StubFrame(1, (-3000, RECT_H / 2, 0), (RECT_W + 3000, RECT_H / 2, 0))
        res = run(m, [fr], loads=[area_load(-1.0)])
        (ls,) = res[1].values()
        lo = min(s.x1 for s in ls.segments)
        hi = max(s.x2 for s in ls.segments)
        assert lo == pytest.approx(3000 / 12000) and hi == pytest.approx(9000 / 12000)
        assert total_force(res, [fr]) == pytest.approx(-RECT_W * RECT_H)

    def test_dist_type_label(self, m):
        res = run(m, two_edge_beams())
        assert res[1][GRAVITY_KEY].dist_type == "one_way"

    def test_zone_field_uniform_matches_area_load(self, m):
        frames = two_edge_beams()
        zone = (RECT, area_load(-2.0))
        res = m.build_polygon_frame_loads(
            model_of(*frames), StubPolygon(RECT), [], analysis_data=analysis_of(frames),
            dist_type=DistType.ONE_WAY, zone_fields=[zone],
        )
        assert total_force(res, frames) == pytest.approx(-2.0 * RECT_W * RECT_H, rel=1e-9)

    def test_zone_field_partial_conserves_force(self, m):
        frames = two_edge_beams()
        left_half = [(0, 0, 0), (3000, 0, 0), (3000, RECT_H, 0), (0, RECT_H, 0)]
        res = m.build_polygon_frame_loads(
            model_of(*frames), StubPolygon(RECT), [], analysis_data=analysis_of(frames),
            dist_type=DistType.ONE_WAY, zone_fields=[(left_half, area_load(-2.0))],
        )
        assert total_force(res, frames) == pytest.approx(-2.0 * 3000 * RECT_H, rel=1e-6)
        ls = res[1][GRAVITY_KEY]
        first = piecewise_eval([(s.x1, s.x2, s.q1, s.q2) for s in ls.segments], 0.05)
        last = piecewise_eval([(s.x1, s.x2, s.q1, s.q2) for s in ls.segments], 0.97)
        assert first < 0 and abs(last) < abs(first) * 0.05

    def test_zero_net_zone_loads_do_not_disappear(self, m):
        """Regresyon: +/− bölge yükleri toplamda 0 ise profil tamamen siliniyordu."""
        frames = [StubFrame(1, (0, RECT_H / 2, 0), (RECT_W, RECT_H / 2, 0))]
        left = [(0, 0, 0), (3000, 0, 0), (3000, RECT_H, 0), (0, RECT_H, 0)]
        right = [(3000, 0, 0), (RECT_W, 0, 0), (RECT_W, RECT_H, 0), (3000, RECT_H, 0)]
        res = m.build_polygon_frame_loads(
            model_of(*frames), StubPolygon(RECT), [], analysis_data=analysis_of(frames),
            dist_type=DistType.ONE_WAY,
            zone_fields=[(left, area_load(-2.0)), (right, area_load(+2.0))],
        )
        assert 1 in res
        segs = [(s.x1, s.x2, s.q1, s.q2) for s in res[1][GRAVITY_KEY].segments]
        assert piecewise_eval(segs, 0.1) < 0 < piecewise_eval(segs, 0.9)


class TestTwoWay:
    def test_total_force_and_symmetry(self, m):
        frames = four_edge_beams()
        res = run(m, frames, loads=[area_load(-1.5)], dist=DistType.TWO_WAY)
        assert total_force(res, frames) == pytest.approx(-1.5 * RECT_W * RECT_H, rel=1e-9)
        # eşit uzunluktaki karşılıklı kirişler eşit yük almalı
        f = {fid: total_force(res, [fr]) for fid, fr in ((1, frames[0]), (2, frames[1]), (3, frames[2]), (4, frames[3]))}
        assert f[1] == pytest.approx(f[2]) and f[3] == pytest.approx(f[4])

    def test_square_slab_four_beams_equal_quarters(self, m):
        pts = [(0, 0, 0), (4000, 0, 0), (4000, 4000, 0), (0, 4000, 0)]
        frames = [
            StubFrame(1, (0, 0, 0), (4000, 0, 0)), StubFrame(2, (0, 4000, 0), (4000, 4000, 0)),
            StubFrame(3, (0, 0, 0), (0, 4000, 0)), StubFrame(4, (4000, 0, 0), (4000, 4000, 0)),
        ]
        res = run(m, frames, polygon_pts=pts, loads=[area_load(-1.0)], dist=DistType.TWO_WAY)
        for fr in frames:
            assert total_force(res, [fr]) == pytest.approx(-4000 * 4000 / 4, rel=1e-9)
        assert res[1][GRAVITY_KEY].dist_type == "two_way"

    def test_triangle_conserves_force_approximately(self, m):
        tri = [(0, 0, 0), (6000, 0, 0), (0, 4000, 0)]
        frames = [StubFrame(1, (0, 0, 0), (6000, 0, 0)), StubFrame(2, (0, 0, 0), (0, 4000, 0)),
                  StubFrame(3, (6000, 0, 0), (0, 4000, 0))]
        res = run(m, frames, polygon_pts=tri, loads=[area_load(-1.0)], dist=DistType.TWO_WAY, step=100.0)
        assert total_force(res, frames) == pytest.approx(-0.5 * 6000 * 4000, rel=0.02)

    def test_profile_is_smooth_and_non_negative_for_positive_pressure(self, m):
        frames = four_edge_beams()
        res = run(m, frames, loads=[area_load(+1.0)], dist=DistType.TWO_WAY)
        for sets in res.values():
            for ls in sets.values():
                assert all(s.q1 >= -1e-9 and s.q2 >= -1e-9 for s in ls.segments)
                assert ls.segments[0].x1 == 0.0 and ls.segments[-1].x2 == pytest.approx(1.0)


class TestMiscBehaviour:
    def test_split_local_axes_creates_two_keys(self, m):
        c = math.sqrt(0.5)
        R = np.array([[1, 0, 0], [0, c, c], [0, -c, c]], float)
        frames = two_edge_beams(R)
        load = area_load(-1.0, direction=LoadDirection.LOCAL_3, cs="Local")
        one = run(m, frames, loads=[load])
        two = run(m, frames, loads=[load], split_local_axes=True)
        assert len(one[1]) == 1 and len(two[1]) == 2

    def test_direction_lookup_is_cached_per_frame(self, m):
        frames = two_edge_beams()
        loads = [area_load(-1.0, f"P{i}", LoadDirection.LOCAL_3, "Local") for i in range(6)]
        run(m, frames, loads=loads)
        assert all(f.matrix_calls <= 1 for f in frames)

    def test_dist_type_from_analysis_data_when_not_given(self, m):
        frames = four_edge_beams()
        res = m.build_polygon_frame_loads(
            model_of(*frames), StubPolygon(RECT), [area_load(-1.0)],
            analysis_data=analysis_of(frames, DistType.TWO_WAY),
        )
        assert total_force(res, frames) == pytest.approx(-RECT_W * RECT_H, rel=1e-9)

    def test_loads_default_to_assigned_loads(self, m):
        frames = two_edge_beams()
        ad = analysis_of(frames, DistType.ONE_WAY, loads=[area_load(-1.0)])
        res = m.build_polygon_frame_loads(model_of(*frames), StubPolygon(RECT), analysis_data=ad)
        assert total_force(res, frames) == pytest.approx(-RECT_W * RECT_H)

    def test_result_can_be_merged_into_model(self, m):
        frames = two_edge_beams()
        res = run(m, frames, loads=[area_load(-1.0, "DEAD"), area_load(-1.0, "LIVE")])
        touched = m.merge_frame_distributed_loads(model_of(*frames), res, "replace")
        assert sorted(touched) == [1, 2]
        for fr in frames:
            assert len(fr.dist_load_sets) == 2     # DEAD ve LIVE birlikte aktarılmış olmalı

    def test_rotated_polygon_plane(self, m):
        """Düşey düzlemdeki (XZ) poligon ve kirişler de çalışmalı."""
        pts = [(0, 0, 0), (6000, 0, 0), (6000, 0, 4000), (0, 0, 4000)]
        frames = [StubFrame(1, (0, 0, 0), (6000, 0, 0)), StubFrame(2, (0, 0, 4000), (6000, 0, 4000))]
        res = run(m, frames, polygon_pts=pts, loads=[area_load(-1.0)])
        assert total_force(res, frames) == pytest.approx(-6000 * 4000, rel=1e-9)


class TestGridSafety:
    def test_huge_polygon_with_tiny_step_is_capped(self, m):
        """Hücre sayısı sınırsız büyümemeli (bellek/zaman koruması)."""
        big = [(0, 0, 0), (1e6, 0, 0), (1e6, 1e6, 0), (0, 1e6, 0)]
        frames = [StubFrame(1, (0, 0, 0), (1e6, 0, 0)), StubFrame(2, (0, 1e6, 0), (1e6, 1e6, 0)),
                  StubFrame(3, (0, 0, 0), (0, 1e6, 0)), StubFrame(4, (1e6, 0, 0), (1e6, 1e6, 0))]
        t0 = time.perf_counter()
        res = run(m, frames, polygon_pts=big, loads=[area_load(-1.0)], dist=DistType.TWO_WAY, step=1.0)
        assert time.perf_counter() - t0 < 30.0
        assert total_force(res, frames) == pytest.approx(-1e12, rel=1e-6)

    def test_non_positive_step_uses_default(self, m):
        frames = four_edge_beams()
        res = run(m, frames, loads=[area_load(-1.0)], dist=DistType.TWO_WAY, step=0.0)
        assert total_force(res, frames) == pytest.approx(-RECT_W * RECT_H, rel=1e-9)

    def test_nearest_frames_weights_sum_to_one(self, m):
        outline, projs = projections_for(m, four_edge_beams())
        rng = np.random.default_rng(3)
        centers = np.column_stack((rng.uniform(0, RECT_W, 500), rng.uniform(0, RECT_H, 500)))
        w, t = m._nearest_frames(centers, projs, DistType.TWO_WAY, 100.0)
        assert np.allclose(w.sum(axis=0), 1.0)
        assert w.shape == (4, 500) and t.shape == (4, 500)