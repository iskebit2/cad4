# domain/element.py
from __future__ import annotations

import math
import weakref
from dataclasses import dataclass, field
from typing import Any

from core.id_manager import IDManager
from core.units import Dimension
from data import enums as E
from domain import definition as D


def _ensure_structural_node(point: Point) -> Node:
    node = point.structural_node
    if node is None:
        node = Node(point=point, label=point.label)
    return node


# ============================================================================
# BASE: ELEMENT
# ============================================================================
@dataclass(eq=False)
class Element:
    label: str = ""
    story: str = ""
    is_selected: bool = False
    is_visible: bool = True
    needs_update: bool = True
    color: list[float] | tuple[float, ...] | None = None
    show_axes_override: bool | None = None
    unique_id: int = field(default_factory=IDManager.generate_id)
    pick_id: int = 0
    element_type: str = field(default="Element", init=False)

    __hash__ = object.__hash__
    __eq__ = object.__eq__

    def __post_init__(self) -> None:
        self.element_type = type(self).__name__
        if self.pick_id == 0:
            self.pick_id = self.unique_id

    def toggle_selection(self) -> None:
        self.is_selected = not self.is_selected

    def mark_dirty(self) -> None:
        self.needs_update = True


# ============================================================================
# 0B: POINT (Tek Koordinat Kaynağı)
# ============================================================================
@dataclass(eq=False)
class Point(Element):
    __unit_schema__ = {
        "_x": Dimension.LENGTH,
        "_y": Dimension.LENGTH,
        "_z": Dimension.LENGTH,
    }

    _x: float = 0.0
    _y: float = 0.0
    _z: float = 0.0
    structural_node: Node | None = field(default=None, repr=False)
    _dependents: weakref.WeakSet[Element] = field(
        default_factory=weakref.WeakSet, init=False, repr=False
    )

    def __init__(
        self,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        *,
        label: str = "",
        story: str = "",
        color: list[float] | tuple[float, ...] | None = None,
        unique_id: int | None = None,
    ) -> None:
        super().__init__(
            label=label,
            story=story,
            color=list(color) if color is not None else [0.75, 0.85, 1.0],
            unique_id=unique_id if unique_id is not None else IDManager.generate_id(),
        )
        self._x = float(x)
        self._y = float(y)
        self._z = float(z)
        self.structural_node = None
        self._dependents = weakref.WeakSet()

    def register_dependent(self, elem: Element) -> None:
        if elem is not None and elem is not self:
            self._dependents.add(elem)

    def unregister_dependent(self, elem: Element) -> None:
        self._dependents.discard(elem)

    def _notify_moved(self) -> None:
        self.mark_dirty()
        if self.structural_node is not None:
            self.structural_node.mark_dirty()
        for dep in tuple(self._dependents):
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
        return self.structural_node is not None

    def distance_to(self, other: Point) -> float:
        return math.dist(self.coords, other.coords)

    def copy(self) -> Point:
        return Point(self._x, self._y, self._z, label=self.label, story=self.story)

    def __getstate__(self) -> dict[str, Any]:
        state = self.__dict__.copy()
        state.pop("_dependents", None)
        state["is_selected"] = False
        state["needs_update"] = True
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        self._dependents = weakref.WeakSet()


# ============================================================================
# 1B: LINE (Saf 1B Geometri)
# ============================================================================
@dataclass(eq=False)
class Line(Element):
    p1: Point = field(default_factory=Point)
    p2: Point = field(default_factory=Point)
    width: float = 1.0
    style: str = "solid"
    is_column: bool = False
    structural_elem: Element | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.color is None:
            self.color = (1.0, 1.0, 1.0)
        elif isinstance(self.color, list):
            self.color = tuple(self.color[:3])
        self._bind_points()

    def _bind_points(self) -> None:
        self.p1.register_dependent(self)
        self.p2.register_dependent(self)

    def set_endpoints(self, p1: Point, p2: Point) -> None:
        self.p1.unregister_dependent(self)
        self.p2.unregister_dependent(self)
        self.p1 = p1
        self.p2 = p2
        self._bind_points()
        self.mark_dirty()

    def mark_dirty(self) -> None:
        super().mark_dirty()
        if self.structural_elem is not None:
            self.structural_elem.mark_dirty()

    @property
    def vertices(self) -> tuple[Point, Point]:
        return (self.p1, self.p2)

    @property
    def is_structural(self) -> bool:
        return self.structural_elem is not None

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
        length = math.hypot(dx, dy, dz)
        return (1.0, 0.0, 0.0) if length < 1e-9 else (dx / length, dy / length, dz / length)

    def endpoints(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        return (self.p1.coords, self.p2.coords)

    def copy(self) -> Line:
        return Line(
            p1=self.p1.copy(),
            p2=self.p2.copy(),
            color=self.color,
            width=self.width,
            style=self.style,
            label=self.label,
            story=self.story,
            is_column=self.is_column,
        )


# ============================================================================
# 2B: POLYGON (Saf 2B Geometri + Assoc Politikası)
# ============================================================================
@dataclass(eq=False)
class Polygon(Element):
    points: list[Point] = field(default_factory=list)
    poly_type: E.PolygonType = E.PolygonType.GENERIC
    dist_type: E.DistType = E.DistType.TWO_WAY
    is_temporary: bool = False
    zone_children_by_direction: dict[str, Any] = field(default_factory=dict)
    show_zones_direction: str | None = None

    # Assoc politikası (hesaplaması PolygonAssocService'tedir)
    assoc_auto: bool = True
    assoc_depth: float = 500.0
    assoc_ignore_bounds: bool = False
    assoc_direction_filter: bool = True
    assoc_angle_tol_deg: float = 10.0
    assoc_strict: bool = True
    associated: set[int] = field(default_factory=set)
    excluded: set[int] = field(default_factory=set)
    association_revision: int = 0

    structural_elem: Element | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        self.points = list(self.points)
        if self.color is None or len(self.color) < 4:
            self.color = [0.8, 0.3, 0.8, 0.6]
        self._bind_points()

    def _bind_points(self) -> None:
        for pt in self.points:
            pt.register_dependent(self)

    def set_points(self, points: list[Point]) -> None:
        for pt in self.points:
            pt.unregister_dependent(self)
        self.points = list(points)
        self._bind_points()
        self.mark_dirty()

    def mark_dirty(self) -> None:
        super().mark_dirty()
        if self.structural_elem is not None:
            self.structural_elem.mark_dirty()

    def is_valid(self) -> bool:
        return len(self.points) >= 3

    @property
    def is_structural(self) -> bool:
        return self.structural_elem is not None

    def is_load_transfer(self) -> bool:
        return self.poly_type in E.LOAD_TRANSFER_POLYGON_TYPES

    def set_dist_type(self, dist_type: E.DistType) -> None:
        self.dist_type = dist_type
        self.mark_dirty()

    def centroid(self) -> tuple[float, float, float]:
        if not self.points:
            return (0.0, 0.0, 0.0)
        n = len(self.points)
        return (
            sum(p.x for p in self.points) / n,
            sum(p.y for p in self.points) / n,
            sum(p.z for p in self.points) / n,
        )


# ============================================================================
# 3B: SOLID (Saf 3B Hacim Geometrisi)
# ============================================================================
@dataclass(eq=False)
class Solid(Element):
    points: list[Point] = field(default_factory=list)
    faces: list[tuple[int, ...]] = field(default_factory=list)
    structural_elem: Element | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        self.points = list(self.points)
        self.faces = [tuple(f) for f in self.faces]
        if self.color is None:
            self.color = [0.45, 0.75, 0.85, 0.75]
        self._bind_points()

    def _bind_points(self) -> None:
        for pt in self.points:
            pt.register_dependent(self)

    def set_points(self, points: list[Point]) -> None:
        for pt in self.points:
            pt.unregister_dependent(self)
        self.points = list(points)
        self._bind_points()
        self.mark_dirty()

    def mark_dirty(self) -> None:
        super().mark_dirty()
        if self.structural_elem is not None:
            self.structural_elem.mark_dirty()

    @property
    def is_structural(self) -> bool:
        return self.structural_elem is not None

    def centroid(self) -> tuple[float, float, float]:
        if not self.points:
            return (0.0, 0.0, 0.0)
        n = len(self.points)
        return (
            sum(p.x for p in self.points) / n,
            sum(p.y for p in self.points) / n,
            sum(p.z for p in self.points) / n,
        )


# ============================================================================
# NODE -> Point Sarmalayıcısı (0B Analiz Düğümü)
# ============================================================================
@dataclass(eq=False)
class Node(Element):
    point: Point = field(default_factory=Point)
    restraint: D.Restraint = field(default_factory=D.Restraint)
    spring: D.Spring = field(default_factory=D.Spring)
    mass: D.NodalMass = field(default_factory=D.NodalMass)
    added_mass: D.NodalMass = field(default_factory=D.NodalMass)
    connected: list[tuple[E.ObjType, int]] = field(default_factory=list)
    loads: list[Any] = field(default_factory=list)

    coord_sys: str = "GLOBAL"
    coord_type: str = "Cartesian"
    special_jt: bool = False
    constraint_name: str | None = None
    mass_coord_sys: str = "Joint Local"
    load_pattern: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        self.point.structural_node = self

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

    def distance_to(self, other: Node | Point) -> float:
        return math.dist(self.coords, other.coords)

    def is_free(self) -> bool:
        return self.restraint.is_free()

    def is_restrained(self) -> bool:
        return not self.restraint.is_free()

    def has_any_restraint(self) -> bool:
        return not self.restraint.is_free()

    def add_connection(self, element: Element) -> None:
        if isinstance(element, Frame):
            obj_type = E.ObjType.FRAME
        elif isinstance(element, Area):
            obj_type = E.ObjType.AREA
        elif isinstance(element, Link):
            obj_type = E.ObjType.LINK
        else:
            return

        entry = (obj_type, element.unique_id)
        if entry not in self.connected:
            self.connected.append(entry)

    def remove_connection(self, element: Element | int) -> None:
        eid = element.unique_id if isinstance(element, Element) else int(element)
        self.connected = [(t, uid) for t, uid in self.connected if uid != eid]

    @property
    def total_mass(self) -> tuple[float, float, float, float, float, float]:
        m, am = self.mass, self.added_mass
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


# ============================================================================
# FRAME -> Line Sarmalayıcısı (1B Çubuk Analiz Elemanı)
# ============================================================================
@dataclass(eq=False)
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
    release_i: dict[str, bool] | None = None
    release_j: dict[str, bool] | None = None

    point_loads: list[Any] = field(default_factory=list)
    gravity_loads: list[Any] = field(default_factory=list)
    temp_loads: list[Any] = field(default_factory=list)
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
    section_rebar: dict[str, Any] = field(default_factory=dict)
    time_dependent: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.line is not None:
            if self.node_i is None:
                self.node_i = _ensure_structural_node(self.line.p1)
            if self.node_j is None:
                self.node_j = _ensure_structural_node(self.line.p2)
        elif self.node_i is not None and self.node_j is not None:
            self.line = Line(p1=self.node_i.point, p2=self.node_j.point, label=self.label)

        if self.line is not None:
            self.line.structural_elem = self

    def add_distributed_load(self, load: D.FrameDistributedLoad) -> D.FrameDistributedLoad:
        if not isinstance(load, D.FrameDistributedLoad):
            raise TypeError("FrameDistributedLoad gerekli")
        existing = self.dist_load_sets.get(load.key)
        if existing is None:
            self.dist_load_sets[load.key] = load.copy()
            return self.dist_load_sets[load.key]
        for seg in load.segments:
            existing.add_load_segment(D.LoadSegment(seg.x1, seg.x2, seg.q1, seg.q2))
        return existing

    def remove_distributed_load(
        self,
        pattern_name: str,
        load_dir: str,
        coord_sys: str = "Local",
        force_or_moment: str = "Force",
    ) -> bool:
        return self.dist_load_sets.pop((pattern_name, load_dir, coord_sys, force_or_moment), None) is not None

    def clear_distributed_loads(self, pattern_name: str | None = None) -> None:
        if pattern_name is None:
            self.dist_load_sets.clear()
            return
        for key in [k for k in self.dist_load_sets if k[0] == pattern_name]:
            del self.dist_load_sets[key]

    def get_length(self) -> float:
        if self.line is not None:
            return self.line.length
        if self.node_i is None or self.node_j is None:
            return 0.0
        return self.node_i.distance_to(self.node_j)

    def get_midpoint(self) -> tuple[float, float, float]:
        if self.node_i is None or self.node_j is None:
            return (0.0, 0.0, 0.0)
        return (
            (self.node_i.x + self.node_j.x) * 0.5,
            (self.node_i.y + self.node_j.y) * 0.5,
            (self.node_i.z + self.node_j.z) * 0.5,
        )

    def get_axis(self) -> tuple[float, float, float]:
        if self.node_i is None or self.node_j is None:
            return (1.0, 0.0, 0.0)
        dx = self.node_j.x - self.node_i.x
        dy = self.node_j.y - self.node_i.y
        dz = self.node_j.z - self.node_i.z
        length = math.hypot(dx, dy, dz)
        return (1.0, 0.0, 0.0) if length < 1e-9 else (dx / length, dy / length, dz / length)


# ============================================================================
# LINK -> Line Sarmalayıcısı (1B Bağ Elemanı)
# ============================================================================
@dataclass(eq=False)
class Link(Element):
    node_i: Node | None = None
    node_j: Node | None = None
    propname: str = "LINK1"
    line: Line | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.line is not None:
            if self.node_i is None:
                self.node_i = _ensure_structural_node(self.line.p1)
            if self.node_j is None:
                self.node_j = _ensure_structural_node(self.line.p2)
        elif self.node_i is not None and self.node_j is not None:
            self.line = Line(p1=self.node_i.point, p2=self.node_j.point, label=self.label)

        if self.line is not None:
            self.line.structural_elem = self


# ============================================================================
# AREA -> Polygon Sarmalayıcısı (2B Kabuk/Membran Analiz Elemanı)
# ============================================================================
@dataclass(eq=False)
class Area(Element):
    __unit_schema__ = {
        "thick_over": Dimension.LENGTH,
        "offset_over": Dimension.LENGTH,
        "_thickness_val": Dimension.LENGTH,
    }

    nodes: list[Node] = field(default_factory=list)
    _thickness_val: float = 0.0
    polygon: Polygon | None = None
    area_section: D.AreaSection | None = None
    section_name: str = ""
    material: Any = None
    thick_over: float | None = None
    offset_over: float | None = None

    ref_temp: float | None = None
    strain_loads: list[Any] = field(default_factory=list)
    surface_pressures: list[Any] = field(default_factory=list)
    temp_loads: list[Any] = field(default_factory=list)
    gravity_loads: list[Any] = field(default_factory=list)
    uniform_loads: list[Any] = field(default_factory=list)
    uniform_to_frame_loads: list[Any] = field(default_factory=list)
    wind_pressures: list[Any] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__post_init__()
        self._thickness_val = float(self._thickness_val)
        if self.polygon is not None:
            if not self.nodes:
                self.nodes = [_ensure_structural_node(pt) for pt in self.polygon.points]
            else:
                self.nodes = list(self.nodes)
        else:
            self.nodes = list(self.nodes)
            self.polygon = Polygon(points=[n.point for n in self.nodes], label=self.label)

        self.polygon.structural_elem = self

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
    def section(self) -> D.AreaSection | None:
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


# ============================================================================
# SOLID ELEMENT -> Solid Sarmalayıcısı (3B Sonlu Eleman)
# ============================================================================
@dataclass(eq=False)
class SolidElement(Element):
    solid: Solid | None = None
    nodes: list[Node] = field(default_factory=list)
    material: Any = None
    solid_prop: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.solid is None:
            pts = [n.point for n in self.nodes]
            self.solid = Solid(points=pts, label=self.label)

        if not self.nodes:
            self.nodes = [_ensure_structural_node(pt) for pt in self.solid.points]
        else:
            self.nodes = list(self.nodes)

        self.solid.structural_elem = self