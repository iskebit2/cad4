# tests/test_masonry_retaining_wall.py
from __future__ import annotations

import math
import numpy as np

from app.analysis.mass_assembly import build_mass
from app.analysis.mesher import build_solver_mesh
from app.analysis.solve_static import run_static_analysis
from app.analysis.solid_h8 import hexa8_gauss_stresses
from app.analysis.stiffness_assembly import build_stiffness
from core.units import G_M_S2, MEGAGRAM, UnitSystem
from domain.definition import (
    LoadCase,
    LoadPattern,
    Material,
    PointLoad,
    Restraint,
    StaticLoadAssignment,
)
from domain.element import Node, SolidElement
from domain.element import Point, Solid
from domain.project import MathModel, Project


_HEX8_FACES = [
    [0, 3, 2, 1],
    [4, 5, 6, 7],
    [0, 1, 5, 4],
    [2, 3, 7, 6],
    [1, 2, 6, 5],
    [3, 0, 4, 7],
]


def _wall_thickness_at_z(z: float, h: float, b_base: float, b_top: float) -> float:
    return b_base + (b_top - b_base) * (z / h)


def build_masonry_retaining_wall_project(
    *,
    length: float = 4000.0,   # mm (X)
    height: float = 3000.0,   # mm (Z)
    b_base: float = 1200.0,   # mm (Y taban)
    b_top: float = 600.0,     # mm (Y tepe)
    nx: int = 4,
    ny: int = 2,
    nz: int = 6,
    gamma_soil_kN_m3: float = 18.0,
    ka: float = 1.0 / 3.0,
) -> tuple[Project, dict[str, float]]:
    proj = Project(unit_system=UnitSystem.N_MM)
    mm = MathModel()
    proj.math_model = mm

    masonry = Material(
        name="MASONRY_STONE",
        E1=3500.0,
        E2=3500.0,
        E3=3500.0,
        nu12=0.20,
        nu13=0.20,
        nu23=0.20,
        density=2.20e-9,  # ton/mm³ (~21.57 kN/m³)
    )
    proj.materials[masonry.name] = masonry

    proj.load_patterns["DEAD"] = LoadPattern(
        name="DEAD", design_type="Dead", self_wt_mult=1.0
    )
    proj.load_patterns["SOIL"] = LoadPattern(
        name="SOIL", design_type="Other", self_wt_mult=0.0
    )
    proj.load_cases["DEAD"] = LoadCase(
        name="DEAD",
        case_type="LinStatic",
        design_type="Dead",
        static_assignments=[
            StaticLoadAssignment(load_type="Load pattern", load_name="DEAD", load_sf=1.0)
        ],
    )
    proj.load_cases["SOIL"] = LoadCase(
        name="SOIL",
        case_type="LinStatic",
        design_type="Other",
        static_assignments=[
            StaticLoadAssignment(load_type="Load pattern", load_name="SOIL", load_sf=1.0)
        ],
    )
    proj.load_cases["SERVICE"] = LoadCase(
        name="SERVICE",
        case_type="LinStatic",
        design_type="Other",
        static_assignments=[
            StaticLoadAssignment(load_type="Load pattern", load_name="DEAD", load_sf=1.0),
            StaticLoadAssignment(load_type="Load pattern", load_name="SOIL", load_sf=1.0),
        ],
    )

    node_grid: dict[tuple[int, int, int], Node] = {}
    for iz in range(nz + 1):
        z = height * (iz / nz)
        bz = _wall_thickness_at_z(z, height, b_base, b_top)
        restraint = (Restraint(ux=True, uy=True, uz=True) if iz == 0 else None)
        for iy in range(ny + 1):
            y = bz * (iy / ny)
            for ix in range(nx + 1):
                x = length * (ix / nx)
                lbl = f"N_{ix}_{iy}_{iz}"
                pt = Point(x=x, y=y, z=z, label=lbl)
                nd = Node(point=pt, label=lbl, restraint=restraint)
                mm.add_node(nd)
                node_grid[(ix, iy, iz)] = nd

    elem_idx = 1
    for iz in range(nz):
        for iy in range(ny):
            for ix in range(nx):
                n0 = node_grid[(ix,     iy,     iz)]
                n1 = node_grid[(ix + 1, iy,     iz)]
                n2 = node_grid[(ix + 1, iy + 1, iz)]
                n3 = node_grid[(ix,     iy + 1, iz)]
                n4 = node_grid[(ix,     iy,     iz + 1)]
                n5 = node_grid[(ix + 1, iy,     iz + 1)]
                n6 = node_grid[(ix + 1, iy + 1, iz + 1)]
                n7 = node_grid[(ix,     iy + 1, iz + 1)]

                corners = [n0, n1, n2, n3, n4, n5, n6, n7]
                solid_geom = Solid(
                    points=[c.point for c in corners],
                    faces=[list(f) for f in _HEX8_FACES],
                    label=f"S{elem_idx}",
                )
                solid_el = SolidElement(
                    solid=solid_geom,
                    nodes=corners,
                    material=masonry,
                    solid_prop="WALL_MASONRY",
                    label=f"S{elem_idx}",
                )
                mm.add_solid(solid_el)
                elem_idx += 1

    # Arka yüze (iy = 0) üçgen aktif toprak itkisi (+Y yönünde)
    gamma_soil_N_mm3 = gamma_soil_kN_m3 * 1e-6
    dx = length / nx
    dz = height / nz
    total_soil_fy = 0.0

    for iz in range(nz):
        z_bot = height * (iz / nz)
        z_top = height * ((iz + 1) / nz)
        p_bot = ka * gamma_soil_N_mm3 * (height - z_bot)
        p_top = ka * gamma_soil_N_mm3 * (height - z_top)

        f_strip_per_x = 0.5 * (p_bot + p_top) * dz
        f_top_per_x = dz * (p_bot + 2.0 * p_top) / 6.0
        f_bot_per_x = f_strip_per_x - f_top_per_x

        for ix in range(nx):
            for z_off, f_z in ((0, f_bot_per_x), (1, f_top_per_x)):
                fy_panel_half = 0.5 * f_z * dx
                for corner_x in (ix, ix + 1):
                    nd = node_grid[(corner_x, 0, iz + z_off)]
                    nd.loads.append(PointLoad(pattern_name="SOIL", fy=fy_panel_half))
                    total_soil_fy += fy_panel_half

    area_section = 0.5 * (b_base + b_top) * height
    vol_expected = area_section * length
    mass_kg_expected = vol_expected * masonry.density * MEGAGRAM
    weight_N_expected = mass_kg_expected * G_M_S2
    soil_fy_expected = 0.5 * ka * gamma_soil_N_mm3 * (height ** 2) * length

    meta = {
        "vol_expected": vol_expected,
        "mass_kg_expected": mass_kg_expected,
        "weight_N_expected": weight_N_expected,
        "soil_fy_expected": soil_fy_expected,
        "soil_fy_applied": total_soil_fy,
        "b_base": b_base,
        "b_top": b_top,
        "height": height,
        "length": length,
    }
    return proj, meta


def _compute_solid_stress_summary(mesh, u_vec: np.ndarray) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for solid_elem in mesh.solids.values():
        nodes = solid_elem.nodes
        mat = solid_elem.material
        coords = np.array([[nd.x, nd.y, nd.z] for nd in nodes], dtype=float)
        u_elem = np.zeros(24, dtype=float)
        for i, nd in enumerate(nodes):
            for j in range(3):
                d = nd.dof_indices[j]
                if d is not None:
                    u_elem[3 * i + j] = u_vec[d]

        res = hexa8_gauss_stresses(coords, u_elem, float(mat.E1), float(mat.nu12))
        principals = res["principal"]
        out[solid_elem.label] = {
            "s1_max": float(np.max(principals[:, 0])),
            "s3_min": float(np.min(principals[:, 2])),
            "szz_avg": float(res["centroid_stress"][2]),
        }
    return out


def test_masonry_retaining_wall_analysis() -> None:
    proj, meta = build_masonry_retaining_wall_project()
    mm = proj.math_model

    mesh = build_solver_mesh(mm)
    assert len(mesh.solids) == 48, f"Beklenen 48 solid, gelen: {len(mesh.solids)}"
    assert len(mesh.nodes) == 5 * 3 * 7

    stiff = build_stiffness(mesh, proj)
    mass = build_mass(mesh, proj)

    assert stiff.solid_count == 48
    assert stiff.K_global.nnz > 0
    assert math.isclose(mass.total_self_kg, meta["mass_kg_expected"], rel_tol=1e-6)

    static_res = run_static_analysis(proj, validate=True)
    assert set(static_res.keys()) == {"DEAD", "SOIL", "SERVICE"}

    dead_r = static_res["DEAD"].reactions
    soil_r = static_res["SOIL"].reactions
    serv_r = static_res["SERVICE"].reactions

    sum_rz_dead = float(np.sum(dead_r[2::6]))
    sum_fy_dead = float(np.sum(dead_r[1::6]))
    sum_fy_soil = float(np.sum(soil_r[1::6]))
    sum_rz_serv = float(np.sum(serv_r[2::6]))

    assert math.isclose(sum_rz_dead, meta["weight_N_expected"], rel_tol=1e-5)
    assert abs(sum_fy_dead) < 1e-3
    assert math.isclose(sum_fy_soil, -meta["soil_fy_expected"], rel_tol=1e-5)
    assert math.isclose(sum_rz_serv, meta["weight_N_expected"], rel_tol=1e-5)

    u_serv = static_res["SERVICE"].displacements
    max_uy = float(np.max(u_serv[1::6]))
    assert max_uy > 0.0

    stress_map = _compute_solid_stress_summary(mesh, u_serv)
    assert len(stress_map) == 48

    # Alt sıra (iz = 0 -> S1..S4 arka topuk, S5..S8 ön topuk)
    rear_heel_s1 = max(stress_map[f"S{i}"]["s1_max"] for i in range(1, 5))
    front_toe_s3 = min(stress_map[f"S{i}"]["s3_min"] for i in range(5, 9))

    A_base = meta["b_base"] * meta["length"]
    W_base = meta["length"] * (meta["b_base"] ** 2) / 6.0
    N_base = meta["weight_N_expected"]

    b0, b1, H = meta["b_base"], meta["b_top"], meta["height"]
    y_cg = (b0 ** 2 + b0 * b1 + b1 ** 2) / (3.0 * (b0 + b1))
    e_weight = (b0 / 2.0) - y_cg
    M_soil = meta["soil_fy_expected"] * (H / 3.0)
    M_net = M_soil - N_base * e_weight

    sigma_z_front_analytical = -(N_base / A_base) - (M_net / W_base)
    sigma_z_rear_analytical = -(N_base / A_base) + (M_net / W_base)

    assert front_toe_s3 < 0.0
    assert rear_heel_s1 > sigma_z_rear_analytical * 0.5

    print("=== YIĞMA İSTİNAT DUVARI (48x HEX8 SOLID) ANALİZ ÖZETİ ===")
    print(f"Duvar Hacmi          : {meta['vol_expected'] / 1e9:.3f} m³")
    print(f"Duvar Öz Ağırlığı    : {sum_rz_dead / 1000.0:.2f} kN (Beklenen: {meta['weight_N_expected'] / 1000.0:.2f} kN)")
    print(f"Aktif Toprak İtkisi  : {-sum_fy_soil / 1000.0:.2f} kN (Beklenen: {meta['soil_fy_expected'] / 1000.0:.2f} kN)")
    print(f"Maks. Tepe Ötelemesi : {max_uy:.4f} mm")
    print(f"Ön Topuk Min σ3      : {front_toe_s3:.4f} MPa (Analitik σz ≈ {sigma_z_front_analytical:.4f} MPa)")
    print(f"Arka Topuk Maks σ1   : {rear_heel_s1:.4f} MPa (Analitik σz ≈ {sigma_z_rear_analytical:.4f} MPa)")


if __name__ == "__main__":
    test_masonry_retaining_wall_analysis()