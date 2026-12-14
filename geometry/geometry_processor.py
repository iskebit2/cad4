# geometry/geometry_processor.py
from __future__ import annotations
from copy import copy
from dataclasses import dataclass
import numpy as np
from data.enums import SectionFilterMode
from logging_config import CadLogger

logger = CadLogger.get(__name__)


@dataclass(slots=True)
class ProcessedGeometry:
    grid_axes: list
    points: list
    lines: list
    polygons: list
    solids: list
    frames: list
    nodes: list
    areas: list
    links: list


class GeometryProcessor:
    @staticmethod
    def _merge_unique(*buckets) -> list:
        result = []
        seen_ids = set()
        seen_objects = set()
        for bucket in buckets:
            if bucket is None:
                continue
            elements = bucket.values() if hasattr(bucket, "values") else bucket
            for element in elements:
                uid = getattr(element, "unique_id", None)
                identity = id(element)
                if uid is not None and uid in seen_ids:
                    continue
                if identity in seen_objects:
                    continue
                if uid is not None:
                    seen_ids.add(uid)
                seen_objects.add(identity)
                result.append(element)
        return result

    @classmethod
    def process(cls, scene, plane=None, math_model=None) -> ProcessedGeometry:
        grid_axes = cls.process_grid_axes(scene.grid, plane)

        # 1) Saf Geometri (Scene)
        raw_points = cls._merge_unique(
            getattr(scene, "points", {}),
            getattr(math_model, "points", {}) if math_model is not None else {},
        )
        raw_lines = cls._merge_unique(
            getattr(scene, "lines", {}),
            getattr(math_model, "lines", {}) if math_model is not None else {},
        )
        raw_polygons = cls._merge_unique(
            getattr(scene, "polygons", {}),
            getattr(math_model, "polygons", {}) if math_model is not None else {},
        )
        raw_solids = cls._merge_unique(
            getattr(scene, "solids", {}),
            getattr(math_model, "solids", {}) if math_model is not None else {},
        )

        points = cls.process_nodes(raw_points, plane)
        lines = cls.process_lines(raw_lines, plane)
        polygons = cls.process_polygons(raw_polygons, plane)
        solids = cls.process_solids(raw_solids, plane)

        # 2) Yapısal Analiz Elemanları (MathModel)
        frames, nodes, areas, links = [], [], [], []
        if math_model is not None:
            frames = cls.process_lines(list(math_model.frames.values()), plane)
            nodes = cls.process_nodes(list(math_model.nodes.values()), plane)
            areas = cls.process_polygons(list(math_model.areas.values()), plane)
            links = cls.process_lines(list(math_model.links.values()), plane)

        return ProcessedGeometry(
            grid_axes=grid_axes,
            points=points,
            lines=lines,
            polygons=polygons,
            solids=solids,
            frames=frames,
            nodes=nodes,
            areas=areas,
            links=links,
        )

    @classmethod
    def process_nodes(cls, nodes: list, plane) -> list:
        if plane is None or not nodes:
            return list(nodes)
        return [
            node for node in nodes
            if plane.element_passes_filter([cls._coordinates(node)])
        ]

    @classmethod
    def process_solids(cls, solids: list, plane) -> list:
        if plane is None or not solids:
            return list(solids)
        filtered = []
        for solid in solids:
            pts = list(getattr(solid, "points", None) or getattr(solid, "nodes", ()))
            if not pts:
                continue
            world_pts = [cls._coordinates(p) for p in pts]
            if plane.element_passes_filter(world_pts):
                filtered.append(solid)
        return filtered

    @staticmethod
    def _mode(plane):
        return getattr(plane, "filter_mode", SectionFilterMode.INTERSECT)

    @staticmethod
    def _coordinates(point) -> np.ndarray:
        coords = getattr(point, "coords", None)
        if coords is None:
            coords = (point.x, point.y, point.z)
        result = np.asarray(coords, dtype=float)
        if result.shape != (3,):
            raise ValueError("Geometri noktası üç koordinat içermeli")
        return result

    @staticmethod
    def _copy_point(point, coordinates):
        if not all(hasattr(point, name) for name in ("x", "y", "z")):
            return _CoordinatePoint(*map(float, coordinates))
        result = copy(point)
        # Node ise alttaki Point referansını ayır ki canlı düğüm bozulmasın
        sub_pt = getattr(result, "point", None)
        if sub_pt is not None:
            result.point = copy(sub_pt)
        if hasattr(result, "set_coords"):
            result.set_coords(*coordinates)
        else:
            result.x, result.y, result.z = map(float, coordinates)
        return result

    @classmethod
    def _copy_segment(cls, element, endpoint_names, start, end):
        result = copy(element)
        for name, coordinates in zip(endpoint_names, (start, end)):
            setattr(result, name, cls._copy_point(getattr(element, name), coordinates))
        result._geometry_source = getattr(element, "_geometry_source", element)
        return result

    @classmethod
    def process_grid_axes(cls, project_or_grid, plane=None) -> list:
        if hasattr(project_or_grid, "grid"):
            project = project_or_grid
            grid = project.grid
            if plane is None:
                plane = getattr(project, "active_plane", None)
        else:
            grid = project_or_grid

        axes = list(grid.axes)
        if plane is None:
            return axes

        processed = []
        is_clip = cls._mode(plane) == SectionFilterMode.CLIP
        for axis in axes:
            start, end = axis.start_point(), axis.end_point()
            if is_clip:
                clipped = plane.clip_line_segment(start, end)
                if clipped is None:
                    continue
                p0, p1 = clipped
                direction = p1 - p0
                length = float(np.linalg.norm(direction))
                if length <= 1e-12:
                    continue
                result = copy(axis)
                result.origin = tuple(float(v) for v in (p0 + p1) * 0.5)
                result.direction = tuple(float(v) for v in direction / length)
                result.length = length * 0.5
                processed.append(result)
            elif plane.element_passes_filter([start, end]):
                processed.append(axis)
        return processed

    @classmethod
    def process_lines(cls, lines: list, plane) -> list:
        if plane is None or not lines:
            return list(lines)

        processed = []
        is_clip = cls._mode(plane) == SectionFilterMode.CLIP

        for line in lines:
            if hasattr(line, "p1") and hasattr(line, "p2"):
                ep_names = ("p1", "p2")
            elif hasattr(line, "node_i") and hasattr(line, "node_j"):
                ep_names = ("node_i", "node_j")
            elif hasattr(line, "v1") and hasattr(line, "v2"):
                ep_names = ("v1", "v2")
            else:
                raise TypeError(f"Desteklenmeyen çizgi türü: {type(line).__name__}")

            start = cls._coordinates(getattr(line, ep_names[0]))
            end = cls._coordinates(getattr(line, ep_names[1]))
            if is_clip:
                clipped = plane.clip_line_segment(start, end)
                if clipped is not None:
                    processed.append(cls._copy_segment(line, ep_names, *clipped))
            elif plane.element_passes_filter([start, end]):
                processed.append(line)
        return processed

    @classmethod
    def process_polygons(cls, polygons: list, plane) -> list:
        if plane is None or not polygons:
            return list(polygons)

        processed = []
        is_clip = cls._mode(plane) == SectionFilterMode.CLIP

        for polygon in polygons:
            pts_attr = "points" if getattr(polygon, "points", None) is not None else "nodes"
            nodes = list(getattr(polygon, pts_attr, ()) or ())
            if len(nodes) < 3:
                continue

            world_points = np.asarray([cls._coordinates(node) for node in nodes], dtype=float)
            if not is_clip:
                if plane.element_passes_filter(world_points.tolist()):
                    processed.append(polygon)
                continue

            local_points = np.asarray(
                [plane.world_to_local(point) for point in world_points], dtype=float,
            )
            clipped = cls._clip_polygon_to_bounds(plane, world_points, local_points)
            if len(clipped) < 3 or cls._polygon_area(clipped) <= 1e-18:
                continue

            if len(clipped) == len(world_points) and np.allclose(
                clipped, world_points, rtol=0.0, atol=1e-12,
            ):
                processed.append(polygon)
            else:
                result = copy(polygon)
                setattr(
                    result,
                    pts_attr,
                    [cls._copy_polygon_point(nodes, world_points, point) for point in clipped],
                )
                result._geometry_source = getattr(polygon, "_geometry_source", polygon)
                processed.append(result)
        return processed

    @staticmethod
    def _clip_polygon_to_bounds(plane, world_points, local_points) -> np.ndarray:
        lower, upper = plane._association_bounds()
        tolerance = plane._association_tolerance(world_points, local_points)
        points = [point.copy() for point in local_points]

        for axis in range(3):
            if np.isfinite(lower[axis]):
                points = GeometryProcessor._clip_polygon_halfspace(
                    points, axis, lower[axis], keep_above=True, tolerance=tolerance,
                )
            if not points:
                return np.empty((0, 3), dtype=float)
            if np.isfinite(upper[axis]):
                points = GeometryProcessor._clip_polygon_halfspace(
                    points, axis, upper[axis], keep_above=False, tolerance=tolerance,
                )
            if not points:
                return np.empty((0, 3), dtype=float)

        cleaned = []
        for point in points:
            if not cleaned or np.linalg.norm(point - cleaned[-1]) > tolerance:
                cleaned.append(point)
        if len(cleaned) > 1 and np.linalg.norm(cleaned[0] - cleaned[-1]) <= tolerance:
            cleaned.pop()

        return np.asarray([plane.local_to_world(point) for point in cleaned], dtype=float)

    @classmethod
    def _copy_polygon_point(cls, nodes, world_points, point):
        distances = np.linalg.norm(world_points - point, axis=1)
        nearest = int(np.argmin(distances))
        if distances[nearest] <= 1e-10:
            return cls._copy_point(nodes[nearest], point)
        return _CoordinatePoint(*map(float, point))

    @staticmethod
    def _clip_polygon_halfspace(points, axis, bound, *, keep_above, tolerance):
        def inside(point):
            return point[axis] >= bound - tolerance if keep_above else point[axis] <= bound + tolerance

        result = []
        previous = points[-1]
        previous_inside = inside(previous)
        for current in points:
            current_inside = inside(current)
            if current_inside != previous_inside:
                denominator = current[axis] - previous[axis]
                if abs(denominator) > 1e-15:
                    ratio = (bound - previous[axis]) / denominator
                    result.append(previous + ratio * (current - previous))
            if current_inside:
                result.append(current)
            previous, previous_inside = current, current_inside
        return result

    @staticmethod
    def _polygon_area(points) -> float:
        area_vector = np.zeros(3, dtype=float)
        origin = points[0]
        for index, point in enumerate(points):
            area_vector += np.cross(
                point - origin, points[(index + 1) % len(points)] - origin,
            )
        return float(np.linalg.norm(area_vector) * 0.5)


@dataclass(slots=True)
class _CoordinatePoint:
    x: float
    y: float
    z: float

    @property
    def coords(self):
        return self.x, self.y, self.z