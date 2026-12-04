# domain/element.py
from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Any, Iterator, TYPE_CHECKING
import numpy as np
from pyglm import glm
from core.id_manager import IDManager
from core.units import Dimension
from data import enums as E
from domain import definition as D

import weakref
from tools.polygon_frame_assoc import (
    angle_to_axis_deg,
    passes_direction_filter,
    segment_hits_band_and_box,
)


def _coords(v) -> tuple[float, float, float]:
    return (v.x, v.y, v.z)

@dataclass(eq=False)
class Element:
    label: str = ""
    __hash__ = object.__hash__
    __eq__ = object.__eq__
    is_selected: bool = False
    is_visible: bool = True
    needs_update: bool = True
    color: list | None = None
    show_axes_override: bool | None = None
    unique_id: int = field(default_factory=IDManager.generate_id)
    pick_id: int = 0
    element_type: str = "Element"

    def __post_init__(self):
        if self.pick_id == 0:
            self.pick_id = self.unique_id

    def toggle_selection(self) -> None:
        self.is_selected = not self.is_selected

    def mark_dirty(self) -> None:
        self.needs_update = True

# ============================================================================
# 0B: POINT (Tek Koordinat Kaynağı)
# ============================================================================
@dataclass(init=False)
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
        super().__init__(label=label, **kwargs)
        self._x = float(x)
        self._y = float(y)
        self._z = float(z)
        self.element_type = "Point"
        if self.color is None:
            self.color = [0.75, 0.85, 1.0]
        # Bu noktaya bağlı geometrik ve yapısal elemanlar (weakref ile bellek sızıntısı önlenir)
        self._dependents: weakref.WeakSet[Element] = weakref.WeakSet()
        self.structural_node: Node | None = None

    def register_dependent(self, elem: Element) -> None:
        if elem is not None and elem is not self:
            self._dependents.add(elem)

    def unregister_dependent(self, elem: Element) -> None:
        self._dependents.discard(elem)

    def _notify_moved(self) -> None:
        self.mark_dirty()
        if self.structural_node is not None:
            self.structural_node.mark_dirty()
        for dep in list(self._dependents):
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

    def distance_to(self, other: "Point") -> float:
        return math.dist(self.coords, other.coords)

    def copy(self) -> "Point":
        return Point(self._x, self._y, self._z, label=self.label)





# ============================================================================
# 1B: LINE (Saf 1B Geometri — Kesit/Analiz Alanı Yok)
# ============================================================================
@dataclass(eq=False)
class Line(Element):
    p1: Point = field(default_factory=Point)
    p2: Point = field(default_factory=Point)
    width: float = 1.0
    style: str = "solid"
    is_column: bool = False
    element_type: str = "Line"

    def __post_init__(self):
        super().__post_init__()
        if self.color is None:
            self.color = (1.0, 1.0, 1.0)
        elif isinstance(self.color, list):
            self.color = tuple(self.color[:3])
        self._bind_points()
        self.structural_elem: Element | None = None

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

    # Geriye dönük uyumluluk (v1 / v2)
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


# ============================================================================
# 2B: POLYGON (Saf 2B Geometri — Kalınlık/Malzeme Yok)
# ============================================================================
@dataclass(eq=False)
class Polygon(Element):
    points: list[Point] = field(default_factory=list)
    poly_type: E.PolygonType = E.PolygonType.GENERIC
    dist_type: E.DistType = E.DistType.TWO_WAY
    is_temporary: bool = False
    zone_children_by_direction: dict = field(default_factory=dict)
    show_zones_direction: str | None = None

    # Assoc
    assoc_auto: bool = True
    assoc_depth: float = 500.0
    assoc_ignore_bounds: bool = False
    assoc_direction_filter: bool = True
    assoc_angle_tol_deg: float = 10.0
    associated: set[int] = field(default_factory=set)
    excluded: set[int] = field(default_factory=set)
    association_revision: int = 0

    element_type: str = "Polygon"

    def __init__(self, points: list[Point] | None = None, nodes: list[Point] | None = None, **kwargs):
        pts = points if points is not None else (nodes if nodes is not None else [])
        elem_keys = {
            "label", "is_selected", "is_visible", "needs_update",
            "color", "show_axes_override", "unique_id", "pick_id", "element_type",
        }
        elem_kwargs = {k: kwargs.pop(k) for k in list(kwargs) if k in elem_keys}
        elem_kwargs.setdefault("element_type", "Polygon")
        super().__init__(**elem_kwargs)

        self.points = list(pts)
        self.zone_children_by_direction = {}
        self.associated = set()
        self.excluded = set()
        for k, v in kwargs.items():
            setattr(self, k, v)

        if self.color is None or len(self.color) < 4:
            self.color = [0.8, 0.3, 0.8, 0.6]
        self._bind_points()
        self.structural_elem: Element | None = None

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

    def refresh_assoc(self, math_model, *, force: bool = False, write: bool = True, excluded_override: set[int] | None = None) -> set[int]:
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


# ============================================================================
# 3B: SOLID (Stok 3B Hacim Geometrisi)
# ============================================================================
@dataclass(eq=False)
class Solid(Element):
    points: list[Point] = field(default_factory=list)
    faces: list[Polygon] = field(default_factory=list)
    element_type: str = "Solid"

    def __post_init__(self):
        super().__post_init__()
        if self.color is None:
            self.color = [0.45, 0.75, 0.85, 0.75]
        for pt in self.points:
            if isinstance(pt, Point):
                pt.register_dependent(self)
        self.structural_elem: Element | None = None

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
    


# ============================================================================
# NODE -> Point Sarmalayıcısı (0B Analiz Düğümü)
# ============================================================================
@dataclass(init=False)
class Node(Element):
    DOF_ORDER = ("ux", "uy", "uz", "rx", "ry", "rz")
    __unit_schema__ = {
        "_x": Dimension.LENGTH, "_y": Dimension.LENGTH, "_z": Dimension.LENGTH,
        "mass_1": Dimension.MASS, "mass_2": Dimension.MASS, "mass_3": Dimension.MASS,
        "mmi_1": Dimension.MASS_INERTIA, "mmi_2": Dimension.MASS_INERTIA, "mmi_3": Dimension.MASS_INERTIA,
        "added_mass_1": Dimension.MASS, "added_mass_2": Dimension.MASS, "added_mass_3": Dimension.MASS,
        "added_mmi_1": Dimension.MASS_INERTIA, "added_mmi_2": Dimension.MASS_INERTIA, "added_mmi_3": Dimension.MASS_INERTIA,
        "spring_u1": Dimension.FORCE, "spring_u2": Dimension.FORCE, "spring_u3": Dimension.FORCE,
        "spring_r1": Dimension.MOMENT, "spring_r2": Dimension.MOMENT, "spring_r3": Dimension.MOMENT,
    }
    def __init__(
        self,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        *,
        point: Point | None = None,
        label: str = "",
        restraint: D.Restraint | None = None,
        dof_indices=None,
        connected=None,
        loads=None,
        coord_sys: str = "GLOBAL",
        coord_type: str = "Cartesian",
        special_jt: bool = False,
        constraint_name: str | None = None,
        mass_coord_sys: str = "Joint Local",
        load_pattern: str = "",
        mass_1: float = 0.0, mass_2: float = 0.0, mass_3: float = 0.0,
        mmi_1: float = 0.0, mmi_2: float = 0.0, mmi_3: float = 0.0,
        added_mass_1: float = 0.0, added_mass_2: float = 0.0, added_mass_3: float = 0.0,
        added_mmi_1: float = 0.0, added_mmi_2: float = 0.0, added_mmi_3: float = 0.0,
        spring_u1: float = 0.0, spring_u2: float = 0.0, spring_u3: float = 0.0,
        spring_r1: float = 0.0, spring_r2: float = 0.0, spring_r3: float = 0.0,
        **kwargs,
    ):
        from domain.element import Point
        super().__init__(label=label, **kwargs)
        if point is not None:
            self.point: Point = point
        else:
            self.point = Point(x=x, y=y, z=z, label=label)
        self.point.structural_node = self

        self.restraint = restraint
        self.dof_indices = dof_indices if dof_indices is not None else [None] * 6
        self.connected = connected if connected is not None else []
        self.loads = loads if loads is not None else []
        self.coord_sys = coord_sys
        self.coord_type = coord_type
        self.special_jt = special_jt
        self.constraint_name = constraint_name
        self.mass_coord_sys = mass_coord_sys
        self.load_pattern = load_pattern
        self.mass_1, self.mass_2, self.mass_3 = mass_1, mass_2, mass_3
        self.mmi_1, self.mmi_2, self.mmi_3 = mmi_1, mmi_2, mmi_3
        self.added_mass_1, self.added_mass_2, self.added_mass_3 = added_mass_1, added_mass_2, added_mass_3
        self.added_mmi_1, self.added_mmi_2, self.added_mmi_3 = added_mmi_1, added_mmi_2, added_mmi_3
        self.spring_u1, self.spring_u2, self.spring_u3 = spring_u1, spring_u2, spring_u3
        self.spring_r1, self.spring_r2, self.spring_r3 = spring_r1, spring_r2, spring_r3
        self.element_type = "Node"

    # Koordinatlar doğrudan alttaki Point üzerinden okunur/yazılır -> Poligon ve Line anında güncellenir
    @property
    def x(self) -> float: return self.point.x
    @x.setter
    def x(self, v: float) -> None: self.point.x = float(v)

    @property
    def y(self) -> float: return self.point.y
    @y.setter
    def y(self, v: float) -> None: self.point.y = float(v)

    @property
    def z(self) -> float: return self.point.z
    @z.setter
    def z(self, v: float) -> None: self.point.z = float(v)

    @property
    def coords(self) -> tuple[float, float, float]:
        return self.point.coords

    def set_coords(self, x: float, y: float, z: float) -> None:
        self.point.set_coords(x, y, z)

    def distance_to(self, other: "Node | Point") -> float:
        return math.dist(self.coords, other.coords)

    def is_restrained(self) -> bool:
        return self.restraint is not None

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
        from data.enums import ObjType
        from domain.element import Area, Frame, Link

        if isinstance(element, Frame):
            obj_type = ObjType.FRAME
        elif isinstance(element, Area):
            obj_type = ObjType.AREA
        elif isinstance(element, Link):
            obj_type = ObjType.LINK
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
    def total_mass(self):
        return tuple(
            getattr(self, f"mass_{i}") + getattr(self, f"added_mass_{i}")
            for i in (1, 2, 3)
        ) + tuple(
            getattr(self, f"mmi_{i}") + getattr(self, f"added_mmi_{i}")
            for i in (1, 2, 3)
        )

    def has_mass(self) -> bool:
        return any(abs(v) > 1e-12 for v in self.total_mass)

# ============================================================================
# FRAME -> Line Sarmalayıcısı (1B Çubuk Analiz Elemanı)
# ============================================================================
@dataclass
class Frame(Element):
    __unit_schema__ = {
        "jt_offset_i": Dimension.LENGTH, "jt_offset_j": Dimension.LENGTH,
        "offset_length_i": Dimension.LENGTH, "offset_length_j": Dimension.LENGTH,
        "mesh_max_length": Dimension.LENGTH, "max_sta_spcg": Dimension.LENGTH,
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
    dist_load_sets: dict[tuple[str, str, str, str], D.FrameDistributedLoad] = field(default_factory=dict)

    # Anahtar: (pattern_name, load_dir, coord_sys, force_or_moment)
    # Değer: o gruba ait tüm segmentleri tutan tek FrameDistributedLoad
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

    def __post_init__(self):
        from domain.element import Line
        super().__post_init__()
        self.element_type = "Frame"
        self.rotation_deg = float(self.rotation_deg)
        
        # 1) Line verilmişse node_i / node_j'yi Point.structural_node üzerinden bağla
        if self.line is not None:
            if self.node_i is None and self.line.p1.structural_node is not None:
                self.node_i = self.line.p1.structural_node
            if self.node_j is None and self.line.p2.structural_node is not None:
                self.node_j = self.line.p2.structural_node
        # 2) Doğrudan node_i / node_j verilmişse (örn. S2K import), arkasındaki Line'ı otomatik oluştur
        elif self.node_i is not None and self.node_j is not None:
            self.line = Line(p1=self.node_i.point, p2=self.node_j.point, label=self.label)

        if self.line is not None:
            self.line.structural_elem = self


    # ------------------------------------------------------------------
    # Dağıtılmış yük API'si
    # ------------------------------------------------------------------
    def add_distributed_load(self, load: D.FrameDistributedLoad) -> D.FrameDistributedLoad:
        """
        Bir FrameDistributedLoad'u frame'e ekler. Aynı key'e sahip bir yük
        varsa segmentleri birleştirir; yoksa yeni grup oluşturur.
        """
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
        """Kısayol: tek bir segment ekler (yoksa grubu oluşturur)."""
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
        """Belirtilen pattern'in tüm dağıtılmış yüklerini (veya hepsini) temizler."""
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
        """Filtreli iterasyon. Renderer bunu kullanmalı."""
        for key, load in self.dist_load_sets.items():
            if pattern_name is not None and key[0] != pattern_name:
                continue
            if load_dir is not None and key[1] != load_dir:
                continue
            yield load

    def distributed_loads_by_pattern(self) -> dict[str, list[D.FrameDistributedLoad]]:
        """Pattern adına göre gruplanmış yükler."""
        out: dict[str, list[D.FrameDistributedLoad]] = {}
        for load in self.dist_load_sets.values():
            out.setdefault(load.pattern_name, []).append(load)
        return out

    @property
    def dist_loads(self) -> list[D.FrameDistributedLoad]:
        """
        Geriye dönük uyumluluk: SAP2000 satır formatında (her segment ayrı)
        tüm dağıtılmış yükleri döndürür.
        """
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
        from app.analysis.frame_resolver import compute_local_axes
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
# ============================================================================
# LINK -> Line Sarmalayıcısı (1B Bağ Elemanı)
# ============================================================================
@dataclass(init=False)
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
        from domain.element import Line
        super().__init__(label=label, **kwargs)
        self.propname = propname
        self.element_type = "Link"

        if line is not None:
            self.line = line
            self.node_i = node_i or line.p1.structural_node
            self.node_j = node_j or line.p2.structural_node
        else:
            self.node_i = node_i
            self.node_j = node_j
            self.line = (
                Line(p1=node_i.point, p2=node_j.point, label=label)
                if (node_i and node_j) else None
            )
        if self.line is not None:
            self.line.structural_elem = self


# ============================================================================
# AREA -> Polygon Sarmalayıcısı (2B Kabuk/Membran Analiz Elemanı)
# ============================================================================
@dataclass(init=False)
class Area(Element):
    __unit_schema__ = {
        "thick_over": Dimension.LENGTH,
        "offset_over": Dimension.LENGTH,
    }
    gravity_loads: list = field(default_factory=list)
    ref_temp: float | None = None
    strain_loads: list = field(default_factory=list)
    surface_pressures: list = field(default_factory=list)
    temp_loads: list = field(default_factory=list)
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
        from domain.element import Polygon
        super().__init__(label=label, **kwargs)
        self.element_type = "Area"
        self.area_section = area_section
        self.section_name = section_name
        self.material = material
        self.thick_over = thick_over
        self.offset_over = offset_over
        self._thickness_val = float(thickness) if thickness is not None else 0.0
        self.uniform_loads: list = []
        self.uniform_to_frame_loads: list = []

        if polygon is not None:
            self.polygon = polygon
            self.nodes = list(nodes) if nodes is not None else [
                pt.structural_node for pt in polygon.points if pt.structural_node is not None
            ]
        else:
            self.nodes = list(nodes) if nodes is not None else []
            self.polygon = Polygon(points=[n.point for n in self.nodes], label=label)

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

# ============================================================================
# SOLID ELEMENT -> Solid Sarmalayıcısı (3B Stok Sonlu Eleman)
# ============================================================================
@dataclass(init=False)
class SolidElement(Element):
    def __init__(
        self,
        solid: Solid,
        nodes: list[Node] | None = None,
        material: Any = None,
        solid_prop: str = "",
        label: str = "",
        **kwargs,
    ):
        super().__init__(label=label, **kwargs)
        self.solid = solid
        self.nodes = list(nodes) if nodes is not None else [
            pt.structural_node for pt in solid.points if pt.structural_node is not None
        ]
        self.material = material
        self.solid_prop = solid_prop
        self.element_type = "SolidElement"
        self.solid.structural_elem = self