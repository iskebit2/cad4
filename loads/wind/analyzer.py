# loads/wind/analyzer.py
"""
Rüzgar analizi — ZoneBundle üretir, zone'ları üretir.
"""
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from data.wind_data import TOL, WindRelation, zone_label, TABLE_ANGLE
from loads.wind.engine import WindEngine
from loads.wind.geometry import (
    clip_line_to_polygon_2d,
    close_polygon,
    create_edge_perp_2d,
    split_by_line_2d,
    unproject_local_2d_to_3d,
    valid_polygon,
)
from loads.wind.surface import Surface
from loads.wind.zone import Zone
from data.wind_data import ZoneKind


# ============================================================================
# ZoneBundle / ZoneResult
# ============================================================================

@dataclass
class ZoneResult:
    w_key: str
    w_dir: tuple[float, float, float]
    engine: WindEngine
    all_surfaces: dict[str, Surface] = field(default_factory=dict)

    def iter_zones(self):
        for surf in self.all_surfaces.values():
            for zone in getattr(surf, "zones", []) or []:
                yield surf, zone


@dataclass
class ZoneBundle:
    points: dict[str, tuple[float, float, float]]
    polygons: dict[str, list[str]]
    e: float
    results: list[ZoneResult] = field(default_factory=list)

    def __iter__(self):
        return iter(self.results)

    @property
    def wind_planes(self) -> dict[str, Any]:
        if not self.results:
            return {}
        return dict(self.results[0].all_surfaces)

    def get_summary(self) -> dict[str, Any]:
        if not self.results:
            return {}
        engine = self.results[0].engine
        return {
            "Geometri": dict(engine.geometry),
            "Rüzgar": {
                "v_b0": engine.v_b0,
                "terrain": engine.terrain,
                "q_p": engine.q_p,
                "z_ref": engine.z_ref,
                "z0": engine.z0,
                "zmin": engine.zmin,
            },
            "Yönler": [r.w_key for r in self.results],
            "Yüzey Sayısı": len(self.wind_planes),
        }


# ============================================================================
# Ana analiz fonksiyonu
# ============================================================================

W_LIST = {
    "x+": np.array([1.0, 0.0, 0.0]),
    "y+": np.array([0.0, 1.0, 0.0]),
    "x-": np.array([-1.0, 0.0, 0.0]),
    "y-": np.array([0.0, -1.0, 0.0]),
}


def analyze(points, polygons, verbose: bool = False, **engine_kwargs) -> ZoneBundle:
    results: list[ZoneResult] = []
    last_e = 0.0

    for w_key, w_dir in W_LIST.items():
        w_dir = np.asarray(w_dir, dtype=float)
        if verbose:
            print(f"\n{'=' * 40}\nWIND: {w_key}\n{'=' * 40}")

        engine = WindEngine(points=points, polygons=polygons, w_dir=w_dir, **engine_kwargs)
        last_e = engine.e

        all_surfaces: dict[str, Surface] = {}
        for poly_name, pt_names in polygons.items():
            pts = np.array([points[pt] for pt in pt_names])
            surf = Surface(pts, name=poly_name)
            surf.analyze(w_dir)
            all_surfaces[poly_name] = surf

        _analyze_shared_edges(all_surfaces, w_dir, tol=1e-3)
        _analysis_global_edges(all_surfaces)
        _analysis_classify_all_surface(all_surfaces)
        _generate_zones(all_surfaces, engine.e)

        results.append(ZoneResult(
            w_key=w_key,
            w_dir=tuple(w_dir),
            engine=engine,
            all_surfaces=all_surfaces,
        ))

    return ZoneBundle(points=dict(points), polygons=dict(polygons), e=last_e, results=results)


# ============================================================================
# Shared edges / classify
# ============================================================================

def _get_neighbors(surf, all_surfaces):
    neighbors = {}
    for edge in surf.edges.values():
        for shrd in edge.shared:
            if shrd["is_coplanar_shared"]:
                continue
            name = shrd["surface"]
            neighbors[name] = all_surfaces[name]
    return list(neighbors.values())


def _has_global_leading_neighbor(surf, neighbors):
    for n in neighbors:
        if n.global_leading and n.wind_relation == surf.wind_relation:
            return True
    return False


def _classify_surface(surf, all_surfaces):
    neighbors = _get_neighbors(surf, all_surfaces)
    relations = {n.wind_relation for n in neighbors}

    if surf.wind_relation == WindRelation.WINDWARD:
        if WindRelation.PARALLEL in relations:
            return "HIPPED"
        if relations and relations <= {WindRelation.LEEWARD}:
            return "DUOPITCH"
        return "MONOPITCH"

    if surf.wind_relation == WindRelation.LEEWARD:
        if WindRelation.PARALLEL in relations:
            return "HIPPED"
        if relations and relations <= {WindRelation.WINDWARD}:
            return "DUOPITCH"
        return "MONOPITCH"

    if surf.wind_relation == WindRelation.PARALLEL:
        if not neighbors:
            return "MONOPITCH"
        if all(np.isclose(n.angle, surf.angle, atol=1e-6) for n in neighbors):
            return "MONOPITCH"
        if _has_global_leading_neighbor(surf, neighbors):
            return "DUOPITCH"
        return "HIPPED"

    return None


def _analysis_classify_all_surface(surfaces_items):
    for surface in surfaces_items.values():
        if surface.surface_type.value != "ROOF":
            continue
        surface.roof_type = _classify_surface(surface, surfaces_items)


def _analysis_global_edges(surfaces_items):
    global_leading = []
    for surface in surfaces_items.values():
        if surface.surface_type.value != "ROOF":
            continue
        surface.global_leading = False
        for edge in surface.edges.values():
            edge._global = False
            if not edge.leading:
                continue
            if not edge.shared:
                edge._global = True
                surface.global_leading = True
                global_leading.append(edge)
                continue
            is_global = True
            for shared in edge.shared:
                if shared.get("same_edge", False):
                    is_global = False
                    break
            if is_global:
                edge._global = True
                surface.global_leading = True
                global_leading.append(edge)
    return global_leading


def _are_edges_overlapping(e1, e2, tol: float = 1e-4) -> bool:
    p1a, p1b = np.array(e1.p1), np.array(e1.p2)
    p2a, p2b = np.array(e2.p1), np.array(e2.p2)
    same_dir = np.linalg.norm(p1a - p2a) < tol and np.linalg.norm(p1b - p2b) < tol
    opp_dir = np.linalg.norm(p1a - p2b) < tol and np.linalg.norm(p1b - p2a) < tol
    return same_dir or opp_dir


def _analyze_shared_edges(surfaces_items, w_dir, tol=1e-3) -> None:
    surfaces = list(surfaces_items.values())
    plane_data = []
    for surface in surfaces:
        if surface.surface_type.value != "ROOF":
            continue
        normal = surface.normal_unit
        if normal is None or not surface.edges:
            continue
        first_edge = next(iter(surface.edges.values()), None)
        if first_edge is None:
            continue
        d_const = -float(np.dot(normal, first_edge.p1))
        plane_data.append({"surface": surface, "normal": normal, "d": d_const})

    n = len(plane_data)
    for i in range(n):
        surf_i = plane_data[i]["surface"]
        ni = plane_data[i]["normal"]
        di = plane_data[i]["d"]
        for j in range(i + 1, n):
            surf_j = plane_data[j]["surface"]
            nj = plane_data[j]["normal"]
            dj = plane_data[j]["d"]
            normal_dot = abs(float(np.dot(ni, nj)))
            is_coplanar = (
                abs(normal_dot - 1.0) < TOL and abs(abs(di) - abs(dj)) < TOL
            )
            for ei in surf_i.edges.values():
                for ej in surf_j.edges.values():
                    if not _are_edges_overlapping(ei, ej, TOL):
                        continue
                    ei.shared.append({
                        "surface": surf_j.name, "surface_edge": ej.index,
                        "same_edge": True, "is_coplanar_shared": is_coplanar,
                    })
                    ej.shared.append({
                        "surface": surf_i.name, "surface_edge": ei.index,
                        "same_edge": True, "is_coplanar_shared": is_coplanar,
                    })
                    ei.is_coplanar_shared = is_coplanar
                    ej.is_coplanar_shared = is_coplanar

    for surface in surfaces_items.values():
        if surface.surface_type.value != "ROOF":
            continue
        surface.global_leading = any(getattr(e, "_global", False) for e in surface.edges.values())
        surface.any_shared = any(getattr(e, "is_shared", False) for e in surface.edges.values())
        surface.exposed_edge_list = [k for k, ed in surface.edges.items() if ed.exposed]
        surface.leading_edge_list = [k for k, ed in surface.edges.items() if ed.leading]


# ============================================================================
# Zone generation
# ============================================================================

def _generate_zones(all_surfaces: dict[str, Surface], e: float) -> None:
    for surf in all_surfaces.values():
        if surf.surface_type.value == "WALL":
            surf.zones = _get_wall_zones(surf, e)
        else:
            surf.zones = _get_roof_zones(surf, e)


def _make_zone(plane, coords, kind, *, index=None, table_type=None, pitch=0.0) -> Zone:
    if table_type is None:
        table_type = plane.roof_type
    relation = plane.wind_relation.value
    label = zone_label(table_type, relation, kind)
    table_type_dir = TABLE_ANGLE[table_type][relation]
    return Zone(
        label=label,
        coords=close_polygon(coords),
        surface=plane.name,
        table_type=table_type,
        table_type_dir=table_type_dir,
        pitch=pitch,
        kind=kind,
        index=index,
    )


def _get_wall_zones(plane1: Surface, e: float) -> list[Zone]:

    if plane1.surface_type.value != "WALL":
        return []

    relation = plane1.wind_relation.value

    # --------------------------------------------------------
    # WINDWARD
    # --------------------------------------------------------

    if relation == "WINDWARD":
        plane1.zones = [
            _make_zone(
                plane1,
                plane1.pts_3d,
                ZoneKind.ORDINARY,
                table_type="WALL",
            )
        ]
        return plane1.zones

    # --------------------------------------------------------
    # LEEWARD
    # --------------------------------------------------------

    if relation == "LEEWARD":
        plane1.zones = [
            _make_zone(
                plane1,
                plane1.pts_3d,
                ZoneKind.ORDINARY,
                table_type="WALL",
            )
        ]
        return plane1.zones

    # --------------------------------------------------------
    # PARALLEL
    # --------------------------------------------------------

    pts_2d = np.asarray(plane1.pts_2d, dtype=float)

    u_dir = np.asarray(
        plane1.proj_info["u_dir"],
        dtype=float,
    )

    v_dir = np.asarray(
        plane1.proj_info["v_dir"],
        dtype=float,
    )

    pts_2d_closed = close_polygon(pts_2d)

    wind_3d = np.asarray(
        plane1.wind_vector,
        dtype=float,
    )

    w_plane = np.array([
        np.dot(wind_3d, u_dir),
        np.dot(wind_3d, v_dir),
    ])

    w_norm = np.linalg.norm(w_plane)

    # Rüzgar yüzeye paralel değilse
    # normal yönde bir izdüşüm vardır.
    if w_norm < 1e-12:
        plane1.zones = [
            _make_zone(
                plane1,
                plane1.pts_3d,
                ZoneKind.TURBULENCE,
                table_type="WALL",
            )
        ]
        return plane1.zones

    w_dir_2d = w_plane / w_norm

    perp_2d = np.array([
        -w_dir_2d[1],
        w_dir_2d[0],
    ])

    # --------------------------------------------------------
    # Duvarın rüzgar doğrultusundaki boyutu
    # --------------------------------------------------------

    proj_vals = pts_2d_closed[:-1] @ w_dir_2d

    min_p = float(proj_vals.min())
    max_p = float(proj_vals.max())

    d_len = max_p - min_p

    if d_len < 1e-6:
        plane1.zones = [
            _make_zone(
                plane1,
                plane1.pts_3d,
                ZoneKind.TURBULENCE,
                table_type="WALL",
            )
        ]
        return plane1.zones

    if e <= 0:
        e = d_len

    # --------------------------------------------------------
    # A = e/5
    # B = 4e/5
    # --------------------------------------------------------

    a_len = e / 5.0
    b_len = 4.0 * e / 5.0

    splits = [
        a_len,
        a_len + b_len,
    ]

    # --------------------------------------------------------
    # Geometriyi böl
    # --------------------------------------------------------

    zones_list = []
    current_poly_2d = pts_2d_closed

    zone_kinds = [
        ZoneKind.TURBULENCE,
        ZoneKind.ORDINARY,
        ZoneKind.WEAK,
    ]

    if a_len + b_len >= d_len - 1e-5:

        splits = (
            [a_len]
            if a_len < d_len - 1e-5
            else []
        )

        zone_kinds = [
            ZoneKind.TURBULENCE,
            ZoneKind.ORDINARY,
        ]

    for idx, offset in enumerate(splits):

        if offset >= d_len - 1e-5:
            break

        split_p = min_p + offset

        ref_pt = w_dir_2d * split_p

        p1 = ref_pt - perp_2d * 10000.0
        p2 = ref_pt + perp_2d * 10000.0

        part1_2d, part2_2d = split_by_line_2d(
            current_poly_2d,
            p1,
            p2,
        )

        if not (
            valid_polygon(part1_2d)
            and valid_polygon(part2_2d)
        ):
            break

        center1 = (
            np.mean(part1_2d[:-1], axis=0)
            @ w_dir_2d
        )

        center2 = (
            np.mean(part2_2d[:-1], axis=0)
            @ w_dir_2d
        )

        if center1 < center2:
            zone_2d = part1_2d
            current_poly_2d = close_polygon(part2_2d)
        else:
            zone_2d = part2_2d
            current_poly_2d = close_polygon(part1_2d)

        zone_3d = unproject_local_2d_to_3d(
            zone_2d,
            plane1.proj_info,
        )

        zones_list.append(
            _make_zone(
                plane1,
                zone_3d,
                zone_kinds[idx],
                table_type="WALL",
                pitch=0.0,
            )
        )

    # --------------------------------------------------------
    # Kalan bölge
    # --------------------------------------------------------

    if len(zones_list) < len(zone_kinds):
        remaining_kind = zone_kinds[len(zones_list)]
    else:
        remaining_kind = ZoneKind.WEAK

    remaining_3d = unproject_local_2d_to_3d(
        current_poly_2d,
        plane1.proj_info,
    )

    zones_list.append(
        _make_zone(
            plane1,
            remaining_3d,
            remaining_kind,
            table_type="WALL",
            pitch=0.0,
        )
    )

    plane1.zones = zones_list

    return plane1.zones

def _get_roof_zones(plane1: Surface, e: float) -> list[Zone]:

    table_type = plane1.roof_type
    relation = plane1.wind_relation.value

    edges = plane1.edges
    pts_2d = np.asarray(
        plane1.pts_2d,
        dtype=float,
    )

    is_ccw = plane1.is_ccw

    target_edges = (
        plane1.leading_edge_list
        + [
            k
            for k in plane1.exposed_edge_list
            if k not in plane1.leading_edge_list
        ]
    )

    wind_3d = np.asarray(
        plane1.wind_vector,
        dtype=float,
    )

    u_dir = np.asarray(
        plane1.proj_info["u_dir"],
        dtype=float,
    )

    v_dir = np.asarray(
        plane1.proj_info["v_dir"],
        dtype=float,
    )

    w_plane = np.array([
        np.dot(wind_3d, u_dir),
        np.dot(wind_3d, v_dir),
    ])

    w_norm = np.linalg.norm(w_plane)

    if w_norm > 1e-12:
        w_plane /= w_norm
    else:
        w_plane = np.array([1.0, 0.0])

    # Artık dict değil.
    # Aynı tipten birden fazla zone kaybolmaz.
    regions_2d = []

    def add_zone(poly, kind, index=None):

        if not valid_polygon(poly):
            return

        regions_2d.append(
            (
                poly,
                kind,
                index,
            )
        )

    # --------------------------------------------------------
    # WINDWARD turbulance corner
    # --------------------------------------------------------

    def split_windward_turbulence_corners(
        turbulence,
        edge,
        twin=True,
    ):

        if edge.wind_to_2d is None:
            edge.wind_to_2d = w_plane

        res = create_edge_perp_2d(
            pts_2d,
            edge.p1_2d,
            edge.p2_2d,
            edge.wind_to_2d,
            e / 4.0,
        )

        if res is None:
            return

        result_L, result_R = res

        if result_L is None or result_R is None:
            return

        corner1, turbulence_other = split_by_line_2d(
            turbulence,
            *result_L,
        )

        if not (
            valid_polygon(corner1)
            and valid_polygon(turbulence_other)
        ):
            return

        turbulence_remain, corner2 = split_by_line_2d(
            turbulence_other,
            *result_R,
        )

        if not (
            valid_polygon(turbulence_remain)
            and valid_polygon(corner2)
        ):
            return

        f1_3d = unproject_local_2d_to_3d(
            corner1,
            plane1.proj_info,
        )

        f2_3d = unproject_local_2d_to_3d(
            corner2,
            plane1.proj_info,
        )

        z1 = (
            float(np.mean(f1_3d[:, 2]))
            if len(f1_3d)
            else 0.0
        )

        z2 = (
            float(np.mean(f2_3d[:, 2]))
            if len(f2_3d)
            else 0.0
        )

        if z1 >= z2:

            add_zone(
                corner1,
                ZoneKind.TURBULENCE_CORNER_HIGH,
            )

            if twin:
                add_zone(
                    corner2,
                    ZoneKind.TURBULENCE_CORNER_LOW,
                )

        else:

            add_zone(
                corner2,
                ZoneKind.TURBULENCE_CORNER_HIGH,
            )

            if twin:
                add_zone(
                    corner1,
                    ZoneKind.TURBULENCE_CORNER_LOW,
                )

        if twin:
            add_zone(
                turbulence_remain,
                ZoneKind.TURBULENCE_REMAIN,
            )
        else:
            add_zone(
                turbulence_other,
                ZoneKind.TURBULENCE_REMAIN,
            )

    # --------------------------------------------------------
    # PARALLEL ordinary / weak
    # --------------------------------------------------------

    def split_parallel_ordinary_weak(
        parallel_ordinary, remain_poly
    ):

        if not plane1.leading_edge_list:
            add_zone(
                parallel_ordinary,
                ZoneKind.ORDINARY,
            )
            return

        edge_idx = plane1.leading_edge_list[0]

        if edge_idx not in edges:
            add_zone(
                parallel_ordinary,
                ZoneKind.ORDINARY,
            )
            return

        edge = edges[edge_idx]

        if edge.pos_front_pt is None:
            edge.pos_front_pt = edge.p1_2d

        p0e = (
            np.asarray(
                edge.pos_front_pt,
                dtype=float,
            )
            + w_plane * (e / 2.0)
        )

        w_perp = np.array([
            -w_plane[1],
            w_plane[0],
        ])

        ptp_val = (
            max(
                np.ptp(pts_2d[:, 0]),
                np.ptp(pts_2d[:, 1]),
            )
            if len(pts_2d)
            else 100.0
        )

        L = 10.0 * ptp_val

        cut = clip_line_to_polygon_2d(
            p0e - w_perp * L,
            p0e + w_perp * L,
            remain_poly,
        )

        if cut is None:
            add_zone(
                parallel_ordinary,
                ZoneKind.ORDINARY,
            )
            return

        ordinary, weak = split_by_line_2d(
            parallel_ordinary,
            *cut,
        )

        if not (
            valid_polygon(ordinary)
            and valid_polygon(weak)
        ):
            add_zone(
                parallel_ordinary,
                ZoneKind.ORDINARY,
            )
            return

        add_zone(
            ordinary,
            ZoneKind.ORDINARY,
        )

        add_zone(
            weak,
            ZoneKind.WEAK,
        )

    # --------------------------------------------------------
    # Ana döngü
    # --------------------------------------------------------

    counter = 0
    remain_ = pts_2d.copy()

    for idx_ in target_edges:

        if idx_ not in edges:
            continue

        edge = edges[idx_]

        p1 = np.asarray(
            edge.p1_2d,
            dtype=float,
        )

        p2 = np.asarray(
            edge.p2_2d,
            dtype=float,
        )

        edge_vec = p2 - p1
        edge_len = np.linalg.norm(edge_vec)

        if edge_len < 1e-10:
            continue

        edge_dir = edge_vec / edge_len

        left_normal = np.array([
            -edge_dir[1],
            edge_dir[0],
        ])

        inward = (
            left_normal
            if is_ccw
            else -left_normal
        )

        offset = inward * (e / 10.0)

        clipped = clip_line_to_polygon_2d(
            p1 + offset,
            p2 + offset,
            remain_,
        )

        if clipped is None:
            continue

        ordinary, turbulence = split_by_line_2d(
            remain_,
            *clipped,
        )

        if not (
            valid_polygon(ordinary)
            and valid_polygon(turbulence)
        ):
            continue

        # ----------------------------------------------------
        # Global leading edge
        # ----------------------------------------------------

        if getattr(edge, "_global", False):

            split_windward_turbulence_corners(
                turbulence,
                edge,
            )

        # ----------------------------------------------------
        # Normal leading / exposed edge
        # ----------------------------------------------------

        else:

            if (
                edge.leading
                and relation == "LEEWARD"
                and len(plane1.leading_edge_list) == 1
            ):

                add_zone(
                    turbulence,
                    ZoneKind.TURBULENCE_STRA,
                )

            else:

                counter += 1

                add_zone(
                    turbulence,
                    ZoneKind.TURBULENCE_SLOP,
                    counter,
                )

        remain_ = ordinary

    # --------------------------------------------------------
    # Kalan bölge
    # --------------------------------------------------------

    if relation == "PARALLEL":

        split_parallel_ordinary_weak(remain_, remain_)

    else:

        add_zone(
            remain_,
            ZoneKind.ORDINARY,
        )

    # --------------------------------------------------------
    # 2D → 3D → Zone
    # --------------------------------------------------------

    zones = []

    for poly_2d, kind, index in regions_2d:

        if not valid_polygon(poly_2d):
            continue

        poly_3d = unproject_local_2d_to_3d(
            poly_2d,
            plane1.proj_info,
        )

        zones.append(
            _make_zone(
                plane1,
                poly_3d,
                kind,
                index=index,
                table_type=table_type,
                pitch=plane1.pitch,
            )
        )

    plane1.zones = zones

    return plane1.zones