# retaining/retaining_wall_fe_bridge.py
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from app.analysis.mass_assembly import build_mass
from app.analysis.mesher import build_solver_mesh
from app.analysis.solve_static import solve_static_case
from app.analysis.solid_h8 import (
    _GAUSS_PTS,
    _GAUSS_WTS,
    _shape_functions,
    hexa8_gauss_stresses,
)
from app.analysis.solver import StructuralSolver
from app.analysis.stiffness_assembly import build_stiffness, ensure_dof_indices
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


@dataclass
class WallFEResult:
    z_mm: np.ndarray
    e_mm: np.ndarray
    N_kN: np.ndarray
    M_kNm: np.ndarray
    sig_front_MPa: np.ndarray
    sig_rear_MPa: np.ndarray
    max_uy_mm: float
    W_kN: float
    P_kN: float
    s1_max_MPa: float
    s3_min_MPa: float


def _thickness_at(z: float, h: float, b0: float, b1: float) -> float:
    return b0 + (b1 - b0) * (z / h)


def solve_retaining_wall_fe(
    params,
    *,
    nx: int = 4,
    ny: int = 4,
    nz: int = 12,
    E_MPa: float = 3500.0,
    nu: float = 0.20,
    case_name: str = "SERVICE",
) -> WallFEResult:
    H = float(params.height)
    b0 = float(params.b_base)
    b1 = float(params.b_top)
    L = float(params.length)
    ka = float(params.ka)
    gamma_soil_kN_m3 = float(params.gamma_soil)
    gamma_wall_kN_m3 = float(params.gamma_wall)

    # kN/m³ -> ton/mm³
    rho_wall = (gamma_wall_kN_m3 * 1000.0 / G_M_S2) / (MEGAGRAM * 1e9)

    proj = Project(unit_system=UnitSystem.N_MM)
    mm = MathModel()
    proj.math_model = mm

    mat = Material(
        name="WALL_MASONRY",
        E1=E_MPa,
        E2=E_MPa,
        E3=E_MPa,
        nu12=nu,
        nu13=nu,
        nu23=nu,
        density=rho_wall,
    )
    proj.materials[mat.name] = mat

    proj.load_patterns["DEAD"] = LoadPattern(name="DEAD", design_type="Dead", self_wt_mult=1.0)
    proj.load_patterns["SOIL"] = LoadPattern(name="SOIL", design_type="Other", self_wt_mult=0.0)

    proj.load_cases["SERVICE"] = LoadCase(
        name="SERVICE",
        case_type="LinStatic",
        design_type="Other",
        static_assignments=[
            StaticLoadAssignment("Load pattern", "DEAD", 1.0),
            StaticLoadAssignment("Load pattern", "SOIL", 1.0),
        ],
    )

    # 1) Düğüm ağı (taban iz=0 ankastre; dönme serbestlikleri solid için pasif)
    node_grid: dict[tuple[int, int, int], Node] = {}
    for iz in range(nz + 1):
        z = H * (iz / nz)
        bz = _thickness_at(z, H, b0, b1)
        restraint = (
            Restraint(ux=True, uy=True, uz=True, rx=True, ry=True, rz=True)
            if iz == 0
            else Restraint(ux=False, uy=False, uz=False, rx=True, ry=True, rz=True)
        )
        for iy in range(ny + 1):
            y = bz * (iy / ny)
            for ix in range(nx + 1):
                x = L * (ix / nx)
                lbl = f"N_{ix}_{iy}_{iz}"
                nd = Node(point=Point(x=x, y=y, z=z, label=lbl), label=lbl, restraint=restraint)
                mm.add_node(nd)
                node_grid[(ix, iy, iz)] = nd

    # 2) HEX8 elemanları
    layers: list[list[SolidElement]] = [[] for _ in range(nz)]
    elem_idx = 1
    for iz in range(nz):
        for iy in range(ny):
            for ix in range(nx):
                corners = [
                    node_grid[(ix,     iy,     iz)],
                    node_grid[(ix + 1, iy,     iz)],
                    node_grid[(ix + 1, iy + 1, iz)],
                    node_grid[(ix,     iy + 1, iz)],
                    node_grid[(ix,     iy,     iz + 1)],
                    node_grid[(ix + 1, iy,     iz + 1)],
                    node_grid[(ix + 1, iy + 1, iz + 1)],
                    node_grid[(ix,     iy + 1, iz + 1)],
                ]
                solid_geom = Solid(
                    points=[c.point for c in corners],
                    faces=[list(f) for f in _HEX8_FACES],
                    label=f"S{elem_idx}",
                )
                solid_el = SolidElement(
                    solid=solid_geom,
                    nodes=corners,
                    material=mat,
                    solid_prop="WALL_MASONRY",
                    label=f"S{elem_idx}",
                )
                mm.add_solid(solid_el)
                layers[iz].append(solid_el)
                elem_idx += 1

    # 3) Arka yüze (iy=0) üçgen aktif toprak basıncı (+Y yönünde)
    gamma_soil_N_mm3 = gamma_soil_kN_m3 * 1e-6
    dx = L / nx
    dz = H / nz
    for iz in range(nz):
        z_bot = H * (iz / nz)
        z_top = H * ((iz + 1) / nz)
        p_bot = ka * gamma_soil_N_mm3 * (H - z_bot)
        p_top = ka * gamma_soil_N_mm3 * (H - z_top)

        f_strip = 0.5 * (p_bot + p_top) * dz
        f_top = dz * (p_bot + 2.0 * p_top) / 6.0
        f_bot = f_strip - f_top

        for ix in range(nx):
            for z_off, f_z in ((0, f_bot), (1, f_top)):
                fy_corner = 0.5 * f_z * dx
                for corner_x in (ix, ix + 1):
                    node_grid[(corner_x, 0, iz + z_off)].loads.append(
                        PointLoad(pattern_name="SOIL", fy=fy_corner)
                    )

    # 4) TEK BİR SolverMesh üzerinde montaj ve statik çözüm
    mesh = build_solver_mesh(mm)
    dof_map = ensure_dof_indices(mesh)
    stiff_asm = build_stiffness(mesh, proj, dof_map=dof_map, validate=False)
    mass_asm = build_mass(mesh, proj, validate=False)

    solver = StructuralSolver(
        K_global=stiff_asm.K_global,
        M_global=mass_asm.M_global,
        num_dofs=stiff_asm.num_dofs,
        dof_map=dof_map,
        nodes=mesh.nodes,
    )
    case_res = solve_static_case(proj, solver, mesh, case_name)
    u_vec = case_res.displacements
    r_vec = case_res.reactions

    W_kN = float(np.sum(r_vec[2::6])) / 1000.0
    P_kN = float(-np.sum(r_vec[1::6])) / 1000.0
    max_uy_mm = float(np.max(u_vec[1::6]))

    # 5) Katman bazlı kesit kuvvetleri (N, M) ve basınç merkezi eksantrisitesi e(z)
    z_mid_list: list[float] = []
    e_mid_list: list[float] = []
    N_list: list[float] = []
    M_list: list[float] = []
    sig_front_list: list[float] = []
    sig_rear_list: list[float] = []

    s1_global_max = -np.inf
    s3_global_min = np.inf

    for iz in range(nz):
        z_mid = H * ((iz + 0.5) / nz)
        b_mid = _thickness_at(z_mid, H, b0, b1)
        y_center = 0.5 * b_mid

        int_N_dz = 0.0
        int_M_dz = 0.0
        rear_szz_vals: list[float] = []
        front_szz_vals: list[float] = []

        for iy in range(ny):
            for ix in range(nx):
                raw_el = layers[iz][iy * nx + ix]
                sol_el = mesh.solids[f"S_{raw_el.unique_id}"]
                coords = np.array([[nd.x, nd.y, nd.z] for nd in sol_el.nodes], dtype=float)
                u_el = np.zeros(24, dtype=float)
                for i, nd in enumerate(sol_el.nodes):
                    base = dof_map[f"N_{nd.unique_id}"]
                    u_el[3 * i + 0] = u_vec[base + 0]
                    u_el[3 * i + 1] = u_vec[base + 1]
                    u_el[3 * i + 2] = u_vec[base + 2]

                g_res = hexa8_gauss_stresses(coords, u_el, E_MPa, nu)
                stresses = g_res["stress"]
                principals = g_res["principal"]

                s1_global_max = max(s1_global_max, float(np.max(principals[:, 0])))
                s3_global_min = min(s3_global_min, float(np.min(principals[:, 2])))

                if iy == 0:
                    rear_szz_vals.append(float(np.mean(stresses[[0, 1, 4, 5], 2])))
                if iy == ny - 1:
                    front_szz_vals.append(float(np.mean(stresses[[2, 3, 6, 7], 2])))

                for gp_idx, ((xi, eta, zeta), w) in enumerate(zip(_GAUSS_PTS, _GAUSS_WTS)):
                    N_shape, dN_nat = _shape_functions(xi, eta, zeta)
                    J = dN_nat @ coords
                    detJ = float(np.linalg.det(J))
                    y_gp = float(N_shape @ coords[:, 1])
                    szz_gp = float(stresses[gp_idx, 2])
                    dV = detJ * w

                    int_N_dz += szz_gp * dV
                    int_M_dz += szz_gp * (y_gp - y_center) * dV

        N_sec = int_N_dz / dz
        M_sec = int_M_dz / dz
        e_sec = (M_sec / N_sec) if abs(N_sec) > 1e-6 else 0.0

        z_mid_list.append(z_mid)
        e_mid_list.append(e_sec)
        N_list.append(N_sec / 1000.0)
        M_list.append(M_sec / 1e6)
        sig_rear_list.append(float(np.mean(rear_szz_vals)))
        sig_front_list.append(float(np.mean(front_szz_vals)))

    z_mid_arr = np.asarray(z_mid_list, dtype=float)
    e_mid_arr = np.asarray(e_mid_list, dtype=float)

    if len(z_mid_arr) >= 2:
        e_base = float(e_mid_arr[0] - (e_mid_arr[1] - e_mid_arr[0]) * (z_mid_arr[0] / (z_mid_arr[1] - z_mid_arr[0])))
        e_top = float(e_mid_arr[-1] + (e_mid_arr[-1] - e_mid_arr[-2]) * ((H - z_mid_arr[-1]) / (z_mid_arr[-1] - z_mid_arr[-2])))
    else:
        e_base = float(e_mid_arr[0])
        e_top = 0.0

    z_full = np.concatenate([[0.0], z_mid_arr, [H]])
    e_full = np.concatenate([[e_base], e_mid_arr, [e_top]])

    return WallFEResult(
        z_mm=z_full,
        e_mm=e_full,
        N_kN=np.asarray(N_list, dtype=float),
        M_kNm=np.asarray(M_list, dtype=float),
        sig_front_MPa=np.asarray(sig_front_list, dtype=float),
        sig_rear_MPa=np.asarray(sig_rear_list, dtype=float),
        max_uy_mm=max_uy_mm,
        W_kN=W_kN,
        P_kN=P_kN,
        s1_max_MPa=float(s1_global_max),
        s3_min_MPa=float(s3_global_min),
    )


def update_panel_with_fe(
    panel,
    *,
    nx: int = 4,
    ny: int = 4,
    nz: int = 12,
    E_MPa: float = 3500.0,
    nu: float = 0.20,
) -> WallFEResult:
    fe_res = solve_retaining_wall_fe(
        panel.p, nx=nx, ny=ny, nz=nz, E_MPa=E_MPa, nu=nu
    )
    panel.set_fe_curve(fe_res.z_mm, fe_res.e_mm)
    return fe_res