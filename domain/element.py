# domain/element.py
from __future__ import annotations
import math
import weakref
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, Iterator

import numpy as np
from pyglm import glm

from core.id_manager import IDManager
from core.units import Dimension
from enum import Enum
from data import enums as E
from domain import definition as D
from tools.polygon_frame_assoc import (
    angle_to_axis_deg,
    passes_direction_filter,
    segment_hits_band_and_box,
)
from domain.serializable import encode_value
_ELEMENT_INIT_KEYS = frozenset({
    "label",
    "is_selected",
    "is_visible",
    "needs_update",
    "color",
    "show_axes_override",
    "unique_id",
    "pick_id",
    "element_type",
})


def _coords(v) -> tuple[float, float, float]:
    return (v.x, v.y, v.z)


def _ensure_structural_node(point: Point) -> Node:
    node = getattr(point, "structural_node", None)
    if node is None:
        node = Node(point=point, label=getattr(point, "label", ""))
    return node


def _split_element_kwargs(kwargs: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Element taban sınıfına ait alanlarla alt sınıfa/klonlamaya ait ekstra alanları ayırır."""
    elem_kwargs = {k: kwargs.pop(k) for k in list(kwargs) if k in _ELEMENT_INIT_KEYS}
    return elem_kwargs, kwargs


def _apply_extra_attrs(target: Any, extras: dict[str, Any]) -> None:
    """Birim dönüşümü veya serileştirme sırasında gelen ekstra alanları (mat_prop vb.) kaybetmeden korur."""
    for k, v in extras.items():
        if k.startswith("__"):
            continue
        setattr(target, k, v)

# ============================================================================
# BASE: ELEMENT
# ============================================================================
@dataclass(eq=False, init=False)
class Element:
    label: str = ""
    story: str = ""  # StoryDefinition.name referansı (boşsa Z kotundan otomatik çözümlenir)
    is_selected: bool = False
    is_visible: bool = True
    needs_update: bool = True
    color: list | tuple | None = None
    show_axes_override: bool | None = None
    unique_id: int = field(default_factory=IDManager.generate_id)
    pick_id: int = 0
    element_type: str = "Element"

    __hash__ = object.__hash__
    __eq__ = object.__eq__

    def __init__(
        self,
        label: str = "",
        story: str = "",
        is_selected: bool = False,
        is_visible: bool = True,
        needs_update: bool = True,
        color: list | tuple | None = None,
        show_axes_override: bool | None = None,
        unique_id: int | None = None,
        pick_id: int = 0,
        element_type: str = "Element",
        **ignored_kwargs,
    ) -> None:
        self.label = label
        self.story = str(story or "")
        self.is_selected = bool(is_selected)
        self.is_visible = bool(is_visible)
        self.needs_update = bool(needs_update)
        self.color = color
        self.show_axes_override = show_axes_override
        self.unique_id = int(unique_id) if unique_id is not None else IDManager.generate_id()
        self.pick_id = int(pick_id) if pick_id else self.unique_id
        self.element_type = element_type

    def __post_init__(self):
        if getattr(self, "pick_id", 0) == 0:
            self.pick_id = self.unique_id

    def toggle_selection(self) -> None:
        self.is_selected = not self.is_selected

    def mark_dirty(self) -> None:
        self.needs_update = True

    def __getstate__(self) -> dict[str, Any]:
        state = self.__dict__.copy()
        state.pop("_dependents", None)
        state["is_selected"] = False
        state["needs_update"] = True
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        from weakref import WeakSet
        self.__dict__.update(state)
        self._dependents = WeakSet()    


# ============================================================================
# 0B: POINT (Tek Koordinat Kaynağı)
# ============================================================================
@dataclass(eq=False, init=False)
class Point(Element):
    __unit_schema__ = {
        "_x": Dimension.LENGTH,
        "_y": Dimension.LENGTH,
        "_z": Dimension.LENGTH,
    }

    def __init__(
        self,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        label: str = "",
        **kwargs,
    ) -> None:
        raw_x = kwargs.pop("_x", x)
        raw_y = kwargs.pop("_y", y)
        raw_z = kwargs.pop("_z", z)
        st_node = kwargs.pop("structural_node", None)
        kwargs.pop("_dependents", None)

        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "Point")
        super().__init__(label=label, **elem_kwargs)

        self._x = float(raw_x)
        self._y = float(raw_y)
        self._z = float(raw_z)
        self.element_type = "Point"
        if self.color is None:
            self.color = [0.75, 0.85, 1.0]
        self._dependents: weakref.WeakSet[Element] = weakref.WeakSet()
        self.structural_node: Node | None = st_node
        _apply_extra_attrs(self, extras)

    def _ensure_dependents(self) -> weakref.WeakSet[Element]:
        deps = self.__dict__.get("_dependents")
        if deps is None:
            deps = weakref.WeakSet()
            self._dependents = deps
        return deps

    def register_dependent(self, elem: Element) -> None:
        if elem is not None and elem is not self:
            self._ensure_dependents().add(elem)

    def unregister_dependent(self, elem: Element) -> None:
        self._ensure_dependents().discard(elem)

    def _notify_moved(self) -> None:
        self.mark_dirty()
        st = getattr(self, "structural_node", None)
        if st is not None:
            st.mark_dirty()
        for dep in list(self._ensure_dependents()):
            dep.mark_dirty()

    @property
    def x(self) -> float:
        return self._x

    @x.setter
    def x(self, v: float) -> None:
        self._x = float(v)
        self._notify_moved()

    @property
    def y(self) -> float:
        return self._y

    @y.setter
    def y(self, v: float) -> None:
        self._y = float(v)
        self._notify_moved()

    @property
    def z(self) -> float:
        return self._z

    @z.setter
    def z(self, v: float) -> None:
        self._z = float(v)
        self._notify_moved()

    @property
    def coords(self) -> tuple[float, float, float]:
        return (self._x, self._y, self._z)

    def set_coords(self, x: float, y: float, z: float) -> None:
        self._x, self._y, self._z = float(x), float(y), float(z)
        self._notify_moved()

    @property
    def is_structural(self) -> bool:
        return getattr(self, "structural_node", None) is not None

    def distance_to(self, other: "Point") -> float:
        return math.dist(self.coords, other.coords)

    def copy(self) -> "Point":
        return Point(self._x, self._y, self._z, label=self.label)


# ============================================================================
# 1B: LINE (Saf 1B Geometri — Kesit/Analiz Alanı Yok)
# ============================================================================
@dataclass(eq=False, init=False)
class Line(Element):
    p1: Point
    p2: Point
    width: float = 1.0
    style: str = "solid"
    is_column: bool = False
    element_type: str = "Line"

    def __init__(
        self,
        p1: Point | None = None,
        p2: Point | None = None,
        width: float = 1.0,
        style: str = "solid",
        is_column: bool = False,
        label: str = "",
        **kwargs,
    ) -> None:
        v1 = kwargs.pop("v1", None)
        v2 = kwargs.pop("v2", None)
        st_elem = kwargs.pop("structural_elem", None)

        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "Line")
        super().__init__(label=label, **elem_kwargs)

        self.p1: Point = p1 if p1 is not None else (v1 if v1 is not None else Point())
        self.p2: Point = p2 if p2 is not None else (v2 if v2 is not None else Point())
        self.width = float(width)
        self.style = str(style)
        self.is_column = bool(is_column)
        self.element_type = "Line"

        if self.color is None:
            self.color = (1.0, 1.0, 1.0)
        elif isinstance(self.color, list):
            self.color = tuple(self.color[:3])

        self._bind_points()
        self.structural_elem: Element | None = st_elem
        _apply_extra_attrs(self, extras)

    def _bind_points(self) -> None:
        if isinstance(self.p1, Point):
            self.p1.register_dependent(self)
        if isinstance(self.p2, Point):
            self.p2.register_dependent(self)

    def set_endpoints(self, p1: Point, p2: Point) -> None:
        if isinstance(self.p1, Point):
            self.p1.unregister_dependent(self)
        if isinstance(self.p2, Point):
            self.p2.unregister_dependent(self)
        self.p1 = p1
        self.p2 = p2
        self._bind_points()
        self.mark_dirty()

    def mark_dirty(self) -> None:
        super().mark_dirty()
        if getattr(self, "structural_elem", None) is not None:
            self.structural_elem.mark_dirty()

    @property
    def v1(self) -> Point:
        return self.p1

    @v1.setter
    def v1(self, pt: Point) -> None:
        self.set_endpoints(pt, self.p2)

    @property
    def v2(self) -> Point:
        return self.p2

    @v2.setter
    def v2(self, pt: Point) -> None:
        self.set_endpoints(self.p1, pt)

    @property
    def vertices(self) -> tuple[Point, Point]:
        return (self.p1, self.p2)

    @property
    def is_structural(self) -> bool:
        return getattr(self, "structural_elem", None) is not None

    @property
    def length(self) -> float:
        return self.p1.distance_to(self.p2)

    def midpoint(self) -> tuple[float, float, float]:
        return (
            (self.p1.x + self.p2.x) * 0.5,
            (self.p1.y + self.p2.y) * 0.5,
            (self.p1.z + self.p2.z) * 0.5,
        )

    def direction(self) -> tuple[float, float, float]:
        dx = self.p2.x - self.p1.x
        dy = self.p2.y - self.p1.y
        dz = self.p2.z - self.p1.z
        L = math.hypot(dx, dy, dz)
        return (1.0, 0.0, 0.0) if L < 1e-9 else (dx / L, dy / L, dz / L)

    def endpoints(self):
        return (self.p1.coords, self.p2.coords)

    def copy(self) -> "Line":
        return Line(
            p1=self.p1.copy(),
            p2=self.p2.copy(),
            color=self.color,
            width=self.width,
            style=self.style,
            label=self.label,
            is_column=self.is_column,
        )

    def to_dict(self) -> dict[str, Any]:
        d = super().to_dict()
        d.update({
            "p1_id": int(self.p1.unique_id) if self.p1 is not None else None,
            "p2_id": int(self.p2.unique_id) if self.p2 is not None else None,
            "width": float(self.width),
            "style": self.style,
            "is_column": bool(self.is_column),
        })
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any], points: dict[int, Point]) -> "Line":
        p1 = points.get(int(data["p1_id"])) if data.get("p1_id") is not None else Point()
        p2 = points.get(int(data["p2_id"])) if data.get("p2_id") is not None else Point()
        ln = cls(
            p1=p1,
            p2=p2,
            width=float(data.get("width", 1.0)),
            style=str(data.get("style", "solid")),
            is_column=bool(data.get("is_column", False)),
        )
        cls._apply_base_dict(ln, data)
        return ln

# ============================================================================
# 2B: POLYGON (Saf 2B Geometri — Kalınlık/Malzeme Yok)
# ============================================================================
@dataclass(eq=False, init=False)
class Polygon(Element):
    points: list[Point]
    poly_type: E.PolygonType = E.PolygonType.GENERIC
    dist_type: E.DistType = E.DistType.TWO_WAY
    is_temporary: bool = False
    zone_children_by_direction: dict = field(default_factory=dict)
    show_zones_direction: str | None = None
    associated: set[int] = field(default_factory=set)
    element_type: str = "Polygon"

    # Assoc
    assoc_auto: bool = True
    assoc_depth: float = 500.0
    assoc_ignore_bounds: bool = False
    assoc_direction_filter: bool = True
    assoc_angle_tol_deg: float = 10.0
    excluded: set[int] = field(default_factory=set)
    association_revision: int = 0


    def __init__(
        self,
        points: list[Point] | None = None,
        nodes: list[Point] | None = None,
        **kwargs,
    ):
        pts = points if points is not None else (nodes if nodes is not None else [])
        st_elem = kwargs.pop("structural_elem", None)

        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "Polygon")
        super().__init__(**elem_kwargs)

        self.points: list[Point] = list(pts)
        self.poly_type = extras.pop("poly_type", E.PolygonType.GENERIC)
        self.dist_type = extras.pop("dist_type", E.DistType.TWO_WAY)
        self.is_temporary = bool(extras.pop("is_temporary", False))
        self.zone_children_by_direction = dict(extras.pop("zone_children_by_direction", None) or {})
        self.show_zones_direction = extras.pop("show_zones_direction", None)

        self.assoc_auto = bool(extras.pop("assoc_auto", True))
        self.assoc_depth = float(extras.pop("assoc_depth", 500.0))
        self.assoc_ignore_bounds = bool(extras.pop("assoc_ignore_bounds", False))
        self.assoc_direction_filter = bool(extras.pop("assoc_direction_filter", True))
        self.assoc_angle_tol_deg = float(extras.pop("assoc_angle_tol_deg", 10.0))
        self.associated = set(extras.pop("associated", None) or ())
        self.excluded = set(extras.pop("excluded", None) or ())
        self.association_revision = int(extras.pop("association_revision", 0))
        self.element_type = "Polygon"

        _apply_extra_attrs(self, extras)

        if self.color is None or len(self.color) < 4:
            self.color = [0.8, 0.3, 0.8, 0.6]
        self._bind_points()
        self.structural_elem: Element | None = st_elem

    def mark_dirty(self) -> None:
        super().mark_dirty()
        if getattr(self, "structural_elem", None) is not None:
            self.structural_elem.mark_dirty()

    def _bind_points(self) -> None:
        for pt in self.__dict__.get("points", ()):
            if isinstance(pt, Point):
                pt.register_dependent(self)

    def set_points(self, points: list[Point]) -> None:
        old_pts = self.__dict__.get("points") or []
        for pt in old_pts:
            if isinstance(pt, Point):
                pt.unregister_dependent(self)
        self.points = list(points)
        self._bind_points()
        self.mark_dirty()

    @property
    def nodes(self) -> list[Point]:
        if "points" not in self.__dict__:
            self.points = []
        return self.points

    @nodes.setter
    def nodes(self, pts: list[Point]) -> None:
        self.set_points(pts)

    def is_valid(self) -> bool:
        return len(self.__dict__.get("points") or ()) >= 3

    @property
    def is_structural(self) -> bool:
        return getattr(self, "structural_elem", None) is not None

    def centroid(self) -> tuple[float, float, float]:
        if not self.points:
            return (0.0, 0.0, 0.0)
        n = len(self.points)
        return (
            sum(p.x for p in self.points) / n,
            sum(p.y for p in self.points) / n,
            sum(p.z for p in self.points) / n,
        )

    @staticmethod
    def calculate_normal(nodes, use_newell: bool = True) -> glm.vec3:
        n = glm.vec3(0, 0, 0)
        if use_newell:
            N = len(nodes)
            for i in range(N):
                a = _coords(nodes[i])
                b = _coords(nodes[(i + 1) % N])
                n.x += (a[1] - b[1]) * (a[2] + b[2])
                n.y += (a[2] - b[2]) * (a[0] + b[0])
                n.z += (a[0] - b[0]) * (a[1] + b[1])
        else:
            if len(nodes) < 3:
                return glm.vec3(0, 0, 1)
            a, b, c = _coords(nodes[0]), _coords(nodes[1]), _coords(nodes[2])
            v1 = glm.vec3(b[0] - a[0], b[1] - a[1], b[2] - a[2])
            v2 = glm.vec3(c[0] - a[0], c[1] - a[1], c[2] - a[2])
            n = glm.cross(v1, v2)
        L = glm.length(n)
        return n / L if L > 1e-9 else glm.vec3(0, 0, 1)

    @staticmethod
    def calculate_plane_axes(nodes) -> tuple[glm.vec3, glm.vec3, glm.vec3]:
        N = Polygon.calculate_normal(nodes)
        a = _coords(nodes[0])
        b = _coords(nodes[1])
        u = glm.vec3(b[0] - a[0], b[1] - a[1], b[2] - a[2])
        u = u - N * glm.dot(u, N)
        if glm.length(u) < 1e-6:
            u = glm.vec3(1, 0, 0) - N * N.x
        u = glm.normalize(u)
        v = glm.normalize(glm.cross(N, u))
        return u, v, N

    def get_plane_frame(self):
        if len(self.points) < 3:
            return (glm.vec3(0), glm.vec3(1, 0, 0), glm.vec3(0, 1, 0), glm.vec3(0, 0, 1))
        u, v, n = self.calculate_plane_axes(self.points)
        cx, cy, cz = self.centroid()
        return glm.vec3(cx, cy, cz), u, v, n

    def is_load_transfer(self) -> bool:
        return self.poly_type in E.LOAD_TRANSFER_POLYGON_TYPES

    def assoc_plane(self, *, depth: float | None = None):
        from domain.plane import Plane
        pl = Plane.from_polygon(self)
        d = self.assoc_depth if depth is None else float(depth)
        pl.depth_minus = pl.depth_plus = d
        us = [pl.to_2d(_coords(n))[0] for n in self.points]
        vs = [pl.to_2d(_coords(n))[1] for n in self.points]
        pl.set_bounds(min(us), max(us), min(vs), max(vs), recenter=False)
        return pl

    def _assoc_tolerance(self, pl, world_pts) -> float:
        scale = max(1.0, abs(pl.u_min), abs(pl.u_max), abs(pl.v_min), abs(pl.v_max), pl.depth_minus, pl.depth_plus)
        world = max(1.0, max(float(np.max(np.abs(p))) for p in world_pts))
        return max(scale * 1e-9, world * 32.0 * np.finfo(float).eps)

    def refresh_assoc(
        self,
        math_model,
        *,
        force: bool = False,
        write: bool = True,
        excluded_override: set[int] | None = None,
    ) -> set[int]:
        if not force and not self.assoc_auto:
            return self.associated
        excluded = self.excluded if excluded_override is None else excluded_override
        pl = self.assoc_plane()
        lower = np.array((pl.u_min, pl.v_min, -pl.depth_minus))
        upper = np.array((pl.u_max, pl.v_max, pl.depth_plus))
        tol = self._assoc_tolerance(pl, [np.asarray(_coords(n), float) for n in self.points])
        apply_direction = self.assoc_direction_filter and self.dist_type != E.DistType.TWO_WAY
        associated: set[int] = set()
        for uid, fr in (math_model.frames.items() if math_model else ()):
            p1 = np.asarray(_coords(fr.node_i), float)
            p2 = np.asarray(_coords(fr.node_j), float)
            a = pl.world_to_local(p1)
            b = pl.world_to_local(p2)
            if not segment_hits_band_and_box(a, b, lower, upper, ignore_bounds=self.assoc_ignore_bounds, tol=tol):
                continue
            if apply_direction and not passes_direction_filter(p2 - p1, pl.u, pl.v, self.dist_type, self.assoc_angle_tol_deg):
                continue
            if uid in excluded:
                continue
            associated.add(int(uid))
        if write:
            self.associated = associated
            self.association_revision += 1
        return associated

    def set_dist_type(self, dist_type) -> None:
        self.dist_type = dist_type
        self.mark_dirty()

    def to_dict(self) -> dict[str, Any]:
        d = super().to_dict()
        d.update({
            "point_ids": [int(p.unique_id) for p in self.points],
            "poly_type": encode_value(self.poly_type),
            "dist_type": encode_value(getattr(self, "dist_type", None)),
            "associated": sorted(int(x) for x in self.associated),
            "excluded": sorted(int(x) for x in self.excluded),
            "show_zones_direction": self.show_zones_direction,
            "zone_children_by_direction": encode_value(self.zone_children_by_direction),
        })
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any], points: dict[int, Point]) -> "Polygon":
        pts = [points[int(pid)] for pid in data.get("point_ids", []) if int(pid) in points]
        poly = cls(points=pts)
        cls._apply_base_dict(poly, data)
        raw_pt = data.get("poly_type")
        if isinstance(raw_pt, dict) and "value" in raw_pt:
            poly.poly_type = E.PolygonType(raw_pt["value"])
        elif raw_pt is not None:
            poly.poly_type = E.PolygonType(raw_pt)
        poly.associated = {int(x) for x in data.get("associated", [])}
        poly.excluded = {int(x) for x in data.get("excluded", [])}
        poly.show_zones_direction = data.get("show_zones_direction")
        poly.zone_children_by_direction = data.get("zone_children_by_direction") or {}
        return poly
    
# ============================================================================
# 3B: SOLID (Stok 3B Hacim Geometrisi)
# ============================================================================
@dataclass(eq=False, init=False)
class Solid(Element):
    points: list[Point]
    faces: list[Polygon]
    element_type: str = "Solid"

    def __init__(
        self,
        points: list[Point] | None = None,
        faces: list[Polygon] | None = None,
        label: str = "",
        **kwargs,
    ) -> None:
        st_elem = kwargs.pop("structural_elem", None)
        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "Solid")
        super().__init__(label=label, **elem_kwargs)

        self.points: list[Point] = list(points) if points is not None else []
        self.faces: list[Polygon] = list(faces) if faces is not None else []
        self.element_type = "Solid"
        if self.color is None:
            self.color = [0.45, 0.75, 0.85, 0.75]
        self._bind_points()
        self.structural_elem: Element | None = st_elem
        _apply_extra_attrs(self, extras)

    def _bind_points(self) -> None:
        for pt in self.__dict__.get("points", ()):
            if isinstance(pt, Point):
                pt.register_dependent(self)

    def set_points(self, points: list[Point]) -> None:
        for pt in self.__dict__.get("points") or ():
            if isinstance(pt, Point):
                pt.unregister_dependent(self)
        self.points = list(points)
        self._bind_points()
        self.mark_dirty()

    def mark_dirty(self) -> None:
        super().mark_dirty()
        if getattr(self, "structural_elem", None) is not None:
            self.structural_elem.mark_dirty()

    @property
    def is_structural(self) -> bool:
        return getattr(self, "structural_elem", None) is not None

    def centroid(self) -> tuple[float, float, float]:
        if not self.points:
            return (0.0, 0.0, 0.0)
        n = len(self.points)
        return (
            sum(p.x for p in self.points) / n,
            sum(p.y for p in self.points) / n,
            sum(p.z for p in self.points) / n,
        )

    def to_dict(self) -> dict[str, Any]:
        d = super().to_dict()
        d.update({
            "point_ids": [int(p.unique_id) for p in self.points],
            "faces": [list(f) for f in self.faces],
        })
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any], points: dict[int, Point]) -> "Solid":
        pts = [points[int(pid)] for pid in data.get("point_ids", []) if int(pid) in points]
        faces = [tuple(int(i) for i in f) for f in data.get("faces", [])]
        solid = cls(points=pts, faces=faces)
        cls._apply_base_dict(solid, data)
        return solid
    
# ============================================================================
# NODE -> Point Sarmalayıcısı (0B Analiz Düğümü)
# ============================================================================
@dataclass(eq=False, init=False)
class Node(Element):
    DOF_ORDER = ("ux", "uy", "uz", "rx", "ry", "rz")
    __unit_schema__ = {}

    def __init__(
        self,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        *,
        point: Point | None = None,
        label: str = "",
        restraint: D.Restraint | None = None,
        spring: D.Spring | None = None,
        mass: D.NodalMass | None = None,
        added_mass: D.NodalMass | None = None,
        dof_indices=None,
        connected=None,
        loads=None,
        coord_sys: str = "GLOBAL",
        coord_type: str = "Cartesian",
        special_jt: bool = False,
        constraint_name: str | None = None,
        mass_coord_sys: str = "Joint Local",
        load_pattern: str = "",
        **kwargs,
    ):
        raw_x = kwargs.pop("_x", x)
        raw_y = kwargs.pop("_y", y)
        raw_z = kwargs.pop("_z", z)

        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "Node")
        super().__init__(label=label, **elem_kwargs)

        self.point: Point = (
            point if point is not None
            else Point(x=raw_x, y=raw_y, z=raw_z, label=label)
        )
        self.point.structural_node = self

        self.restraint = restraint if restraint is not None else D.Restraint()
        self.spring = spring if spring is not None else D.Spring()
        self.mass = mass if mass is not None else D.NodalMass()
        self.added_mass = added_mass if added_mass is not None else D.NodalMass()

        self.dof_indices = list(dof_indices) if dof_indices is not None else [None] * 6
        self.connected = list(connected) if connected is not None else []
        self.loads = list(loads) if loads is not None else []

        self.coord_sys = coord_sys
        self.coord_type = coord_type
        self.special_jt = bool(special_jt)
        self.constraint_name = constraint_name
        self.mass_coord_sys = mass_coord_sys
        self.load_pattern = load_pattern
        self.element_type = "Node"
        _apply_extra_attrs(self, extras)

    @property
    def x(self) -> float:
        return self.point.x

    @x.setter
    def x(self, v: float) -> None:
        self.point.x = float(v)

    @property
    def y(self) -> float:
        return self.point.y

    @y.setter
    def y(self, v: float) -> None:
        self.point.y = float(v)

    @property
    def z(self) -> float:
        return self.point.z

    @z.setter
    def z(self, v: float) -> None:
        self.point.z = float(v)

    @property
    def coords(self) -> tuple[float, float, float]:
        return self.point.coords

    def set_coords(self, x: float, y: float, z: float) -> None:
        self.point.set_coords(x, y, z)

    def distance_to(self, other: "Node | Point") -> float:
        return math.dist(self.coords, other.coords)

    def is_restrained(self) -> bool:
        return self.has_any_restraint()

    def is_free(self) -> bool:
        return self.restraint is None or self.restraint.is_free()

    def has_any_restraint(self) -> bool:
        return self.restraint is not None and not self.restraint.is_free()

    def enumerate_dofs(self, start_index: int) -> int:
        current = start_index
        for i, name in enumerate(self.DOF_ORDER):
            restrained = getattr(self.restraint, name, False) if self.restraint else False
            if restrained:
                self.dof_indices[i] = None
            else:
                self.dof_indices[i] = current
                current += 1
        return current

    def get_dof_index(self, name: str):
        return self.dof_indices[self.DOF_ORDER.index(name)]

    def add_connection(self, element) -> None:
        if isinstance(element, Frame):
            obj_type = E.ObjType.FRAME
        elif isinstance(element, Area):
            obj_type = E.ObjType.AREA
        elif isinstance(element, Link):
            obj_type = E.ObjType.LINK
        else:
            return

        entry = (obj_type, element.unique_id)
        if not hasattr(self, "connected") or self.connected is None:
            self.connected = []
        if entry not in self.connected:
            self.connected.append(entry)

    def remove_connection(self, element) -> None:
        if not hasattr(self, "connected") or not self.connected:
            return
        eid = getattr(element, "unique_id", element)
        self.connected = [(t, uid) for t, uid in self.connected if uid != eid]

    @property
    def total_mass(self) -> tuple[float, float, float, float, float, float]:
        m = self.mass or D.NodalMass()
        am = self.added_mass or D.NodalMass()
        return (
            m.m1 + am.m1,
            m.m2 + am.m2,
            m.m3 + am.m3,
            m.i1 + am.i1,
            m.i2 + am.i2,
            m.i3 + am.i3,
        )

    def has_mass(self) -> bool:
        return any(abs(v) > 1e-12 for v in self.total_mass)

    def to_dict(self) -> dict[str, Any]:
        d = super().to_dict()
        d.update({
            "point_id": int(self.point.unique_id) if self.point is not None else None,
            "x": float(self.x),
            "y": float(self.y),
            "z": float(self.z),
            "restraint": encode_value(self.restraint),
            "spring": encode_value(self.spring),
            "mass": encode_value(self.mass),
            "added_mass": encode_value(self.added_mass),
            "loads": encode_value(self.loads),
            "constraint_name": self.constraint_name,
            "special_jt": bool(self.special_jt),
        })
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any], points: dict[int, Point], decode_fn) -> "Node":
        pt = points.get(int(data["point_id"])) if data.get("point_id") is not None else None
        if pt is None:
            pt = Point(float(data.get("x", 0.0)), float(data.get("y", 0.0)), float(data.get("z", 0.0)))
            points[pt.unique_id] = pt
        node = cls(
            point=pt,
            restraint=decode_fn(data.get("restraint")),
            spring=decode_fn(data.get("spring")),
            mass=decode_fn(data.get("mass")),
            added_mass=decode_fn(data.get("added_mass")),
            loads=decode_fn(data.get("loads")) or [],
            constraint_name=data.get("constraint_name"),
            special_jt=bool(data.get("special_jt", False)),
        )
        cls._apply_base_dict(node, data)
        return node
    
# ============================================================================
# FRAME -> Line Sarmalayıcısı (1B Çubuk Analiz Elemanı)
# ============================================================================
@dataclass(eq=False, init=False)
class Frame(Element):
    __unit_schema__ = {
        "jt_offset_i": Dimension.LENGTH,
        "jt_offset_j": Dimension.LENGTH,
        "offset_length_i": Dimension.LENGTH,
        "offset_length_j": Dimension.LENGTH,
        "mesh_max_length": Dimension.LENGTH,
        "max_sta_spcg": Dimension.LENGTH,
    }
    line: Line | None = None
    node_i: Node | None = None
    node_j: Node | None = None
    section: Any = None
    rotation_deg: float = 0.0
    release_i: dict | None = None
    release_j: dict | None = None
    point_loads: list = field(default_factory=list)
    gravity_loads: list = field(default_factory=list)
    temp_loads: list = field(default_factory=list)
    dist_load_sets: dict[tuple[str, str, str, str], D.FrameDistributedLoad] = field(
        default_factory=dict
    )

    cardinal_pt: str = "10 (centroid)"
    mirror2: bool = False
    mirror3: bool = False
    transform: bool = True
    insertion_coord_sys: str = "Local"
    jt_offset_i: tuple[float, float, float] = (0.0, 0.0, 0.0)
    jt_offset_j: tuple[float, float, float] = (0.0, 0.0, 0.0)
    offset_type: str = "User"
    offset_length_i: float = 0.0
    offset_length_j: float = 0.0
    rigid_factor: float = 0.0
    station_type: str = "MinNumSta"
    min_num_sta: int = 3
    add_at_elm_int: bool = True
    add_at_pt_load: bool = True
    max_sta_spcg: float | None = None
    auto_mesh: bool = False
    mesh_at_joints: bool = False
    mesh_at_frames: bool = False
    mesh_num_segments: int = 0
    mesh_max_length: float = 0.0
    mesh_max_degrees: float = 0.0
    mirror_abt2: bool = False
    mirror_abt3: bool = False
    modifiers: dict[str, float] = field(default_factory=dict)
    design_proc: str = "From Material"
    load_transfer: bool = True
    section_rebar: dict = field(default_factory=dict)
    time_dependent: dict = field(default_factory=dict)

    def __init__(
        self,
        line: Line | None = None,
        node_i: Node | None = None,
        node_j: Node | None = None,
        section: Any = None,
        rotation_deg: float = 0.0,
        release_i: dict | None = None,
        release_j: dict | None = None,
        point_loads: list | None = None,
        gravity_loads: list | None = None,
        temp_loads: list | None = None,
        dist_load_sets: dict[tuple[str, str, str, str], D.FrameDistributedLoad] | None = None,
        cardinal_pt: str = "10 (centroid)",
        mirror2: bool = False,
        mirror3: bool = False,
        transform: bool = True,
        insertion_coord_sys: str = "Local",
        jt_offset_i: tuple[float, float, float] = (0.0, 0.0, 0.0),
        jt_offset_j: tuple[float, float, float] = (0.0, 0.0, 0.0),
        offset_type: str = "User",
        offset_length_i: float = 0.0,
        offset_length_j: float = 0.0,
        rigid_factor: float = 0.0,
        station_type: str = "MinNumSta",
        min_num_sta: int = 3,
        add_at_elm_int: bool = True,
        add_at_pt_load: bool = True,
        max_sta_spcg: float | None = None,
        auto_mesh: bool = False,
        mesh_at_joints: bool = False,
        mesh_at_frames: bool = False,
        mesh_num_segments: int = 0,
        mesh_max_length: float = 0.0,
        mesh_max_degrees: float = 0.0,
        mirror_abt2: bool = False,
        mirror_abt3: bool = False,
        modifiers: dict[str, float] | None = None,
        design_proc: str = "From Material",
        load_transfer: bool = True,
        section_rebar: dict | None = None,
        time_dependent: dict | None = None,
        label: str = "",
        **kwargs,
    ) -> None:
        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "Frame")
        super().__init__(label=label, **elem_kwargs)

        self.line = line
        self.node_i = node_i
        self.node_j = node_j
        self.section = section
        self.rotation_deg = float(rotation_deg)
        self.release_i = release_i
        self.release_j = release_j
        self.point_loads = list(point_loads) if point_loads is not None else []
        self.gravity_loads = list(gravity_loads) if gravity_loads is not None else []
        self.temp_loads = list(temp_loads) if temp_loads is not None else []
        self.dist_load_sets = dict(dist_load_sets) if dist_load_sets is not None else {}

        self.cardinal_pt = cardinal_pt
        self.mirror2 = bool(mirror2)
        self.mirror3 = bool(mirror3)
        self.transform = bool(transform)
        self.insertion_coord_sys = insertion_coord_sys
        self.jt_offset_i = tuple(jt_offset_i)
        self.jt_offset_j = tuple(jt_offset_j)
        self.offset_type = offset_type
        self.offset_length_i = float(offset_length_i)
        self.offset_length_j = float(offset_length_j)
        self.rigid_factor = float(rigid_factor)
        self.station_type = station_type
        self.min_num_sta = int(min_num_sta)
        self.add_at_elm_int = bool(add_at_elm_int)
        self.add_at_pt_load = bool(add_at_pt_load)
        self.max_sta_spcg = max_sta_spcg
        self.auto_mesh = bool(auto_mesh)
        self.mesh_at_joints = bool(mesh_at_joints)
        self.mesh_at_frames = bool(mesh_at_frames)
        self.mesh_num_segments = int(mesh_num_segments)
        self.mesh_max_length = float(mesh_max_length)
        self.mesh_max_degrees = float(mesh_max_degrees)
        self.mirror_abt2 = bool(mirror_abt2)
        self.mirror_abt3 = bool(mirror_abt3)
        self.modifiers = dict(modifiers) if modifiers is not None else {}
        self.design_proc = design_proc
        self.load_transfer = bool(load_transfer)
        self.section_rebar = dict(section_rebar) if section_rebar is not None else {}
        self.time_dependent = dict(time_dependent) if time_dependent is not None else {}
        self.element_type = "Frame"

        if self.line is not None:
            line_node_i = _ensure_structural_node(self.line.p1)
            line_node_j = _ensure_structural_node(self.line.p2)
            if self.node_i is None:
                self.node_i = line_node_i
            if self.node_j is None:
                self.node_j = line_node_j
        elif self.node_i is not None and self.node_j is not None:
            self.line = Line(p1=self.node_i.point, p2=self.node_j.point, label=self.label)

        if self.line is not None:
            self.line.structural_elem = self

        _apply_extra_attrs(self, extras)

    # ------------------------------------------------------------------
    # Dağıtılmış yük API'si
    # ------------------------------------------------------------------
    def add_distributed_load(self, load: D.FrameDistributedLoad) -> D.FrameDistributedLoad:
        if not isinstance(load, D.FrameDistributedLoad):
            raise TypeError("FrameDistributedLoad gerekli")
        key = load.key
        existing = self.dist_load_sets.get(key)
        if existing is None:
            self.dist_load_sets[key] = load.copy()
            return self.dist_load_sets[key]
        for seg in load.segments:
            existing.add_load_segment(
                D.LoadSegment(seg.x1, seg.x2, seg.q1, seg.q2)
            )
        return existing

    def add_distributed_segment(
        self,
        pattern_name: str,
        load_dir: str,
        x1: float,
        x2: float,
        q1: float,
        q2: float,
        *,
        coord_sys: str = "Local",
        force_or_moment: str = "Force",
        coordinate_system: str = "GLOBAL",
        direction: D.LoadDirection | None = None,
        dist_type: str = "one_way",
        mode: str = "REPLACE",
        is_relative: bool = True,
    ) -> D.FrameDistributedLoad:
        load = D.FrameDistributedLoad(
            pattern_name=pattern_name,
            coord_sys=coord_sys,
            load_dir=load_dir,
            mode=mode,
            force_or_moment=force_or_moment,
            direction=direction if direction is not None else D.LoadDirection.GLOBAL_Z,
            is_relative=is_relative,
            coordinate_system=coordinate_system,
            dist_type=dist_type,
            segments=[D.LoadSegment(x1, x2, q1, q2)],
        )
        return self.add_distributed_load(load)

    def remove_distributed_load(
        self,
        pattern_name: str,
        load_dir: str,
        coord_sys: str = "Local",
        force_or_moment: str = "Force",
    ) -> bool:
        key = (pattern_name, load_dir, coord_sys, force_or_moment)
        return self.dist_load_sets.pop(key, None) is not None

    def clear_distributed_loads(self, pattern_name: str | None = None) -> None:
        if pattern_name is None:
            self.dist_load_sets.clear()
            return
        for key in [k for k in self.dist_load_sets if k[0] == pattern_name]:
            del self.dist_load_sets[key]

    def get_distributed_load(
        self,
        pattern_name: str,
        load_dir: str,
        coord_sys: str = "Local",
        force_or_moment: str = "Force",
    ) -> D.FrameDistributedLoad | None:
        return self.dist_load_sets.get(
            (pattern_name, load_dir, coord_sys, force_or_moment)
        )

    def iter_distributed_loads(
        self,
        pattern_name: str | None = None,
        load_dir: str | None = None,
    ) -> Iterator[D.FrameDistributedLoad]:
        for key, load in self.dist_load_sets.items():
            if pattern_name is not None and key[0] != pattern_name:
                continue
            if load_dir is not None and key[1] != load_dir:
                continue
            yield load

    def distributed_loads_by_pattern(self) -> dict[str, list[D.FrameDistributedLoad]]:
        out: dict[str, list[D.FrameDistributedLoad]] = {}
        for load in self.dist_load_sets.values():
            out.setdefault(load.pattern_name, []).append(load)
        return out

    @property
    def dist_loads(self) -> list[D.FrameDistributedLoad]:
        out: list[D.FrameDistributedLoad] = []
        for load in self.dist_load_sets.values():
            out.extend(load.to_sap_loads())
        return out

    # ------------------------------------------------------------------
    # Geometri
    # ------------------------------------------------------------------
    def get_length(self) -> float:
        if self.line is not None:
            return self.line.length
        if not self.node_i or not self.node_j:
            return 0.0
        return self.node_i.distance_to(self.node_j)

    def get_midpoint(self):
        if not self.node_i or not self.node_j:
            return (0.0, 0.0, 0.0)
        return (
            (self.node_i.x + self.node_j.x) * 0.5,
            (self.node_i.y + self.node_j.y) * 0.5,
            (self.node_i.z + self.node_j.z) * 0.5,
        )

    def get_axis(self):
        if not self.node_i or not self.node_j:
            return (1.0, 0.0, 0.0)
        d = (
            self.node_j.x - self.node_i.x,
            self.node_j.y - self.node_i.y,
            self.node_j.z - self.node_i.z,
        )
        L = math.sqrt(sum(c * c for c in d))
        return (1.0, 0.0, 0.0) if L < 1e-9 else tuple(c / L for c in d)

    def get_transformation_matrix(self) -> np.ndarray:
        if not self.node_i or not self.node_j:
            return np.eye(3, dtype=float)
        from analysis.frame_resolver import compute_local_axes
        R, _ = compute_local_axes(
            (self.node_i.x, self.node_i.y, self.node_i.z),
            (self.node_j.x, self.node_j.y, self.node_j.z),
            beta_deg=self.rotation_deg,
        )
        return R.T

    def get_local_axes(self) -> glm.mat3:
        R_col = self.get_transformation_matrix()
        return glm.mat3(
            glm.vec3(float(R_col[0, 0]), float(R_col[1, 0]), float(R_col[2, 0])),
            glm.vec3(float(R_col[0, 1]), float(R_col[1, 1]), float(R_col[2, 1])),
            glm.vec3(float(R_col[0, 2]), float(R_col[1, 2]), float(R_col[2, 2])),
        )

    def to_dict(self) -> dict[str, Any]:
        self.releases = [self.release_i, self.release_j]
        d = super().to_dict()
        d.update({
            "node_i_id": int(self.node_i.unique_id) if self.node_i is not None else None,
            "node_j_id": int(self.node_j.unique_id) if self.node_j is not None else None,
            "line_id": int(self.line.unique_id) if self.line is not None else None,
            "section_name": self.section.name if self.section is not None else "",
            "rotation_deg": float(self.rotation_deg),
            "cardinal_pt": self.cardinal_pt,
            "load_transfer": bool(self.load_transfer),
            "releases": list(self.releases),
            "end_offsets": list(self.end_offsets),
            "dist_load_sets": encode_value(self.dist_load_sets),
            "gravity_loads": encode_value(self.gravity_loads),
            "temperature_loads": encode_value(self.temperature_loads),
        })
        return d

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        nodes: dict[int, Node],
        lines: dict[int, Line],
        sections: dict[str, Any],
        decode_fn,
    ) -> "Frame":
        ni = nodes.get(int(data["node_i_id"])) if data.get("node_i_id") is not None else None
        nj = nodes.get(int(data["node_j_id"])) if data.get("node_j_id") is not None else None
        ln = lines.get(int(data["line_id"])) if data.get("line_id") is not None else None
        sec = sections.get(data.get("section_name", ""))
        frame = cls(
            node_i=ni,
            node_j=nj,
            line=ln,
            section=sec,
            rotation_deg=float(data.get("rotation_deg", 0.0)),
            cardinal_pt=str(data.get("cardinal_pt", "10 (centroid)")),
            load_transfer=bool(data.get("load_transfer", True)),
            releases=tuple(bool(x) for x in data.get("releases", (False,) * 6)),
            end_offsets=tuple(float(x) for x in data.get("end_offsets", (0.0, 0.0))),
            dist_load_sets=decode_fn(data.get("dist_load_sets")) or {},
            gravity_loads=decode_fn(data.get("gravity_loads")) or [],
            temperature_loads=decode_fn(data.get("temperature_loads")) or [],
        )
        cls._apply_base_dict(frame, data)
        return frame

# ============================================================================
# LINK -> Line Sarmalayıcısı (1B Bağ Elemanı)
# ============================================================================
@dataclass(eq=False, init=False)
class Link(Element):
    def __init__(
        self,
        node_i: Node | None = None,
        node_j: Node | None = None,
        propname: str = "LINK1",
        *,
        line: Line | None = None,
        label: str = "",
        **kwargs,
    ):
        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "Link")
        super().__init__(label=label, **elem_kwargs)

        self.propname = propname
        self.element_type = "Link"

        if line is not None:
            self.line = line
            line_node_i = _ensure_structural_node(line.p1)
            line_node_j = _ensure_structural_node(line.p2)
            self.node_i = node_i or line_node_i
            self.node_j = node_j or line_node_j
        else:
            self.node_i = node_i
            self.node_j = node_j
            self.line = (
                Line(p1=node_i.point, p2=node_j.point, label=label)
                if (node_i and node_j) else None
            )
        if self.line is not None:
            self.line.structural_elem = self

        _apply_extra_attrs(self, extras)

    def to_dict(self) -> dict[str, Any]:
        d = super().to_dict()
        d.update({
            "node_i_id": int(self.node_i.unique_id) if self.node_i is not None else None,
            "node_j_id": int(self.node_j.unique_id) if self.node_j is not None else None,
            "line_id": int(self.line.unique_id) if self.line is not None else None,
            "propname": self.propname,
            "rotation_deg": float(self.rotation_deg),
        })
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any], nodes: dict[int, Node], lines: dict[int, Line]) -> "Link":
        ni = nodes.get(int(data["node_i_id"])) if data.get("node_i_id") is not None else None
        nj = nodes.get(int(data["node_j_id"])) if data.get("node_j_id") is not None else None
        ln = lines.get(int(data["line_id"])) if data.get("line_id") is not None else None
        link = cls(
            node_i=ni,
            node_j=nj,
            line=ln,
            propname=str(data.get("propname", "LINK1")),
            rotation_deg=float(data.get("rotation_deg", 0.0)),
        )
        cls._apply_base_dict(link, data)
        return link
    
# ============================================================================
# AREA -> Polygon Sarmalayıcısı (2B Kabuk/Membran Analiz Elemanı)
# ============================================================================
@dataclass(eq=False, init=False)
class Area(Element):
    __unit_schema__ = {
        "thick_over": Dimension.LENGTH,
        "offset_over": Dimension.LENGTH,
        "_thickness_val": Dimension.LENGTH,
    }
    ref_temp: float | None = None
    strain_loads: list = field(default_factory=list)
    surface_pressures: list = field(default_factory=list)
    temp_loads: list = field(default_factory=list)
    gravity_loads: list = field(default_factory=list)
    uniform_loads: list = field(default_factory=list)
    uniform_to_frame_loads: list = field(default_factory=list)
    wind_pressures: list = field(default_factory=list)

    def __init__(
        self,
        nodes: list[Node] | None = None,
        thickness: float | None = None,
        *,
        polygon: Polygon | None = None,
        label: str = "",
        area_section: D.AreaSection | None = None,
        section_name: str = "",
        material: Any = None,
        thick_over: float | None = None,
        offset_over: float | None = None,
        **kwargs,
    ):
        _t_val = kwargs.pop("_thickness_val", None)
        ref_temp = kwargs.pop("ref_temp", None)
        strain_loads = kwargs.pop("strain_loads", None)
        surface_pressures = kwargs.pop("surface_pressures", None)
        temp_loads = kwargs.pop("temp_loads", None)
        gravity_loads = kwargs.pop("gravity_loads", None)
        uniform_loads = kwargs.pop("uniform_loads", None)
        uniform_to_frame_loads = kwargs.pop("uniform_to_frame_loads", None)
        wind_pressures = kwargs.pop("wind_pressures", None)

        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "Area")
        super().__init__(label=label, **elem_kwargs)

        self.element_type = "Area"
        self.area_section = area_section
        self.section_name = section_name
        self.material = material
        self.thick_over = thick_over
        self.offset_over = offset_over

        if thickness is not None:
            self._thickness_val = float(thickness)
        elif _t_val is not None:
            self._thickness_val = float(_t_val)
        else:
            self._thickness_val = 0.0

        self.ref_temp: float | None = ref_temp
        self.strain_loads: list = list(strain_loads) if strain_loads is not None else []
        self.surface_pressures: list = list(surface_pressures) if surface_pressures is not None else []
        self.temp_loads: list = list(temp_loads) if temp_loads is not None else []
        self.gravity_loads: list = list(gravity_loads) if gravity_loads is not None else []
        self.uniform_loads: list = list(uniform_loads) if uniform_loads is not None else []
        self.uniform_to_frame_loads: list = (
            list(uniform_to_frame_loads) if uniform_to_frame_loads is not None else []
        )
        self.wind_pressures: list = list(wind_pressures) if wind_pressures is not None else []

        if polygon is not None:
            self.polygon = polygon
            if nodes is not None:
                self.nodes = list(nodes)
            else:
                self.nodes = [_ensure_structural_node(pt) for pt in polygon.points]
        else:
            self.nodes = list(nodes) if nodes is not None else []
            self.polygon = Polygon(points=[n.point for n in self.nodes], label=label)

        self.polygon.structural_elem = self
        _apply_extra_attrs(self, extras)

    @property
    def thickness(self) -> float:
        if self.thick_over is not None:
            return self.thick_over
        if self.area_section is not None and self.area_section.thickness is not None:
            return float(self.area_section.thickness)
        return self._thickness_val

    @thickness.setter
    def thickness(self, value: float) -> None:
        if self.area_section is not None:
            self.thick_over = float(value)
        else:
            self._thickness_val = float(value)

    @property
    def section(self):
        return self.area_section

    @property
    def effective_bend_thick(self) -> float:
        if self.area_section is not None:
            return float(self.area_section.effective_bend_thick)
        return self.thickness

    def centroid(self) -> tuple[float, float, float]:
        if not self.nodes:
            return (0.0, 0.0, 0.0)
        n = len(self.nodes)
        return (
            sum(node.x for node in self.nodes) / n,
            sum(node.y for node in self.nodes) / n,
            sum(node.z for node in self.nodes) / n,
        )

    def get_plane_frame(self):
        if len(self.nodes) < 3:
            return (
                glm.vec3(0.0),
                glm.vec3(1.0, 0.0, 0.0),
                glm.vec3(0.0, 1.0, 0.0),
                glm.vec3(0.0, 0.0, 1.0),
            )
        u, v, n = Polygon.calculate_plane_axes(self.nodes)
        cx, cy, cz = self.centroid()
        return glm.vec3(cx, cy, cz), u, v, n

    def to_dict(self) -> dict[str, Any]:
        d = super().to_dict()
        d.update({
            "node_ids": [int(n.unique_id) for n in self.nodes],
            "polygon_id": int(self.polygon.unique_id) if self.polygon is not None else None,
            "area_section_name": self.area_section.name if self.area_section is not None else "",
            "thickness": float(self.thickness),
            "thick_over": self.thick_over,
            "mat_angle": float(self.mat_angle),
            "uniform_loads": encode_value(self.uniform_loads),
            "uniform_to_frame_loads": encode_value(self.uniform_to_frame_loads),
            "surface_pressure_loads": encode_value(self.surface_pressure_loads),
            "wind_pressure_loads": encode_value(self.wind_pressure_loads),
            "gravity_loads": encode_value(self.gravity_loads),
            "temperature_loads": encode_value(self.temperature_loads),
            "ref_temperature_loads": encode_value(self.ref_temperature_loads),
            "strain_loads": encode_value(self.strain_loads),
        })
        return d

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        nodes: dict[int, Node],
        polygons: dict[int, Polygon],
        area_sections: dict[str, Any],
        decode_fn,
    ) -> "Area":
        nds = [nodes[int(nid)] for nid in data.get("node_ids", []) if int(nid) in nodes]
        poly = polygons.get(int(data["polygon_id"])) if data.get("polygon_id") is not None else None
        sec = area_sections.get(data.get("area_section_name", ""))
        area = cls(
            nodes=nds,
            polygon=poly,
            area_section=sec,
            thickness=float(data.get("thickness", 0.0)),
            thick_over=data.get("thick_over"),
            mat_angle=float(data.get("mat_angle", 0.0)),
            uniform_loads=decode_fn(data.get("uniform_loads")) or [],
            uniform_to_frame_loads=decode_fn(data.get("uniform_to_frame_loads")) or [],
            surface_pressure_loads=decode_fn(data.get("surface_pressure_loads")) or [],
            wind_pressure_loads=decode_fn(data.get("wind_pressure_loads")) or [],
            gravity_loads=decode_fn(data.get("gravity_loads")) or [],
            temperature_loads=decode_fn(data.get("temperature_loads")) or [],
            ref_temperature_loads=decode_fn(data.get("ref_temperature_loads")) or [],
            strain_loads=decode_fn(data.get("strain_loads")) or [],
        )
        cls._apply_base_dict(area, data)
        return area

# ============================================================================
# SOLID ELEMENT -> Solid Sarmalayıcısı (3B Stok Sonlu Eleman)
# ============================================================================
@dataclass(eq=False, init=False)
class SolidElement(Element):
    def __init__(
        self,
        solid: Solid | None = None,
        nodes: list[Node] | None = None,
        material: Any = None,
        solid_prop: str = "",
        label: str = "",
        **kwargs,
    ):
        elem_kwargs, extras = _split_element_kwargs(kwargs)
        elem_kwargs.setdefault("element_type", "SolidElement")
        super().__init__(label=label, **elem_kwargs)

        if solid is None:
            pts = [n.point for n in (nodes or []) if getattr(n, "point", None) is not None]
            solid = Solid(points=pts, label=label)

        self.solid: Solid = solid
        if nodes is not None:
            self.nodes = list(nodes)
        else:
            self.nodes = [_ensure_structural_node(pt) for pt in solid.points]
        self.material = material
        self.solid_prop = solid_prop
        self.element_type = "SolidElement"
        self.solid.structural_elem = self
        _apply_extra_attrs(self, extras)

    def to_dict(self) -> dict[str, Any]:
        d = super().to_dict()
        d.update({
            "solid_id": int(self.solid.unique_id) if self.solid is not None else None,
            "node_ids": [int(n.unique_id) for n in self.nodes],
            "solid_prop": self.solid_prop,
            "material_name": self.material.name if self.material is not None else "",
            "mat_angle_a": float(self.mat_angle_a),
            "mat_angle_b": float(self.mat_angle_b),
            "mat_angle_c": float(self.mat_angle_c),
        })
        return d

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        solids: dict[int, Solid],
        nodes: dict[int, Node],
        materials: dict[str, Any],
    ) -> "SolidElement":
        sol = solids.get(int(data["solid_id"])) if data.get("solid_id") is not None else None
        nds = [nodes[int(nid)] for nid in data.get("node_ids", []) if int(nid) in nodes]
        mat = materials.get(data.get("material_name", ""))
        se = cls(
            solid=sol,
            nodes=nds,
            solid_prop=str(data.get("solid_prop", "")),
            material=mat,
            mat_angle_a=float(data.get("mat_angle_a", 0.0)),
            mat_angle_b=float(data.get("mat_angle_b", 0.0)),
            mat_angle_c=float(data.get("mat_angle_c", 0.0)),
        )
        cls._apply_base_dict(se, data)
        return se