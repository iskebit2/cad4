# app/analysis/solid_h8.py
from __future__ import annotations
from dataclasses import dataclass
import numpy as np

# 2x2x2 Gauss-Legendre entegrasyon noktaları ve ağırlıkları
_GP = 1.0 / np.sqrt(3.0)
_GAUSS_PTS = np.array([
    [-_GP, -_GP, -_GP],
    [+_GP, -_GP, -_GP],
    [+_GP, +_GP, -_GP],
    [-_GP, +_GP, -_GP],
    [-_GP, -_GP, +_GP],
    [+_GP, -_GP, +_GP],
    [+_GP, +_GP, +_GP],
    [-_GP, +_GP, +_GP],
], dtype=float)
_GAUSS_WTS = np.ones(8, dtype=float)

# Standart H8 doğal koordinat köşe işaretleri:
# Alt yüz (zeta=-1): 0(-,-), 1(+,-), 2(+,+), 3(-,+)
# Üst yüz (zeta=+1): 4(-,-), 5(+,-), 6(+,+), 7(-,+)
_NAT_COORDS = np.array([
    [-1.0, -1.0, -1.0],
    [+1.0, -1.0, -1.0],
    [+1.0, +1.0, -1.0],
    [-1.0, +1.0, -1.0],
    [-1.0, -1.0, +1.0],
    [+1.0, -1.0, +1.0],
    [+1.0, +1.0, +1.0],
    [-1.0, +1.0, +1.0],
], dtype=float)


def isotropic_elasticity_3d(E: float, nu: float) -> np.ndarray:
    """3B izotropik bünye (elastisite) matrisi D (6x6) [N/mm²]."""
    if E <= 0.0 or not (-1.0 < nu < 0.5):
        raise ValueError(f"Geçersiz izotropik parametreler: E={E}, nu={nu}")
    c = E / ((1.0 + nu) * (1.0 - 2.0 * nu))
    a = 1.0 - nu
    b = nu
    g = (1.0 - 2.0 * nu) / 2.0
    return c * np.array([
        [a,   b,   b,   0.0, 0.0, 0.0],
        [b,   a,   b,   0.0, 0.0, 0.0],
        [b,   b,   a,   0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, g,   0.0, 0.0],
        [0.0, 0.0, 0.0, 0.0, g,   0.0],
        [0.0, 0.0, 0.0, 0.0, 0.0, g  ],
    ], dtype=float)


def _shape_functions(xi: float, eta: float, zeta: float) -> tuple[np.ndarray, np.ndarray]:
    """N (8,) ve doğal türevler dN_dnat (3, 8) döndürür."""
    sx = _NAT_COORDS[:, 0]
    sy = _NAT_COORDS[:, 1]
    sz = _NAT_COORDS[:, 2]

    tx = 1.0 + sx * xi
    ty = 1.0 + sy * eta
    tz = 1.0 + sz * zeta

    N = 0.125 * tx * ty * tz
    dN = np.empty((3, 8), dtype=float)
    dN[0, :] = 0.125 * sx * ty * tz
    dN[1, :] = 0.125 * tx * sy * tz
    dN[2, :] = 0.125 * tx * ty * sz
    return N, dN


def hexa8_volume(coords: np.ndarray) -> float:
    """8 köşeli hekzahedronun sayısal integrasyonla hacmini [mm³] hesaplar."""
    vol = 0.0
    for (xi, eta, zeta), w in zip(_GAUSS_PTS, _GAUSS_WTS):
        _, dN = _shape_functions(xi, eta, zeta)
        J = dN @ coords
        detJ = float(np.linalg.det(J))
        if detJ <= 1e-12:
            raise ValueError(f"Dejenere veya ters sarımlı Solid elemanı (detJ={detJ:.6e})")
        vol += detJ * w
    return vol


def hexa8_stiffness_3d(coords: np.ndarray, E: float, nu: float) -> np.ndarray:
    """
    8 düğümlü izoparametrik hekzahedron rijitlik matrisi (24x24) [N/mm].
    coords: (8, 3) düğüm koordinatları.
    """
    D = isotropic_elasticity_3d(E, nu)
    Ke = np.zeros((24, 24), dtype=float)
    B = np.zeros((6, 24), dtype=float)

    for (xi, eta, zeta), w in zip(_GAUSS_PTS, _GAUSS_WTS):
        _, dN_nat = _shape_functions(xi, eta, zeta)
        J = dN_nat @ coords
        detJ = float(np.linalg.det(J))
        if detJ <= 1e-12:
            raise ValueError(f"Dejenere veya ters sarımlı Solid elemanı (detJ={detJ:.6e})")

        dN_xyz = np.linalg.solve(J, dN_nat)  # (3, 8): [dN/dx; dN/dy; dN/dz]

        B.fill(0.0)
        B[0, 0::3] = dN_xyz[0, :]
        B[1, 1::3] = dN_xyz[1, :]
        B[2, 2::3] = dN_xyz[2, :]
        B[3, 0::3] = dN_xyz[1, :]
        B[3, 1::3] = dN_xyz[0, :]
        B[4, 1::3] = dN_xyz[2, :]
        B[4, 2::3] = dN_xyz[1, :]
        B[5, 0::3] = dN_xyz[2, :]
        B[5, 2::3] = dN_xyz[0, :]

        Ke += (B.T @ D @ B) * (detJ * w)

    return 0.5 * (Ke + Ke.T)


def hexa8_mass_3d(
    coords: np.ndarray,
    rho: float,
    *,
    lumped: bool = True,
) -> np.ndarray:
    """
    8 düğümlü hekzahedron kütle matrisi (24x24) [ton].
    lumped=True ise köşegen toplu kütle, False ise tutarlı kütle üretir.
    """
    if rho <= 0.0:
        return np.zeros((24, 24), dtype=float)

    if lumped:
        vol = hexa8_volume(coords)
        m_node = (rho * vol) / 8.0
        return np.diag(np.full(24, m_node, dtype=float))

    Me = np.zeros((24, 24), dtype=float)
    N_mat = np.zeros((3, 24), dtype=float)

    for (xi, eta, zeta), w in zip(_GAUSS_PTS, _GAUSS_WTS):
        N, dN_nat = _shape_functions(xi, eta, zeta)
        J = dN_nat @ coords
        detJ = float(np.linalg.det(J))
        if detJ <= 1e-12:
            raise ValueError(f"Dejenere veya ters sarımlı Solid elemanı (detJ={detJ:.6e})")

        N_mat.fill(0.0)
        N_mat[0, 0::3] = N
        N_mat[1, 1::3] = N
        N_mat[2, 2::3] = N
        Me += (N_mat.T @ N_mat) * (rho * detJ * w)

    return 0.5 * (Me + Me.T)


def hexa8_gauss_stresses(
    coords: np.ndarray,
    u_elem: np.ndarray,
    E: float,
    nu: float,
) -> dict[str, np.ndarray]:
    """
    24 elemanlık düğüm deplasman vektöründen (u_elem) 8 Gauss noktasında
    gerilme bileşenlerini [sxx, syy, szz, txy, tyz, tzx] ve asal gerilmeleri
    [sigma_1, sigma_2, sigma_3] (MPa) döndürür.
    """
    D = isotropic_elasticity_3d(E, nu)
    B = np.zeros((6, 24), dtype=float)
    stresses = np.zeros((8, 6), dtype=float)
    principals = np.zeros((8, 3), dtype=float)

    for gp_idx, (xi, eta, zeta) in enumerate(_GAUSS_PTS):
        _, dN_nat = _shape_functions(xi, eta, zeta)
        J = dN_nat @ coords
        dN_xyz = np.linalg.solve(J, dN_nat)

        B.fill(0.0)
        B[0, 0::3] = dN_xyz[0, :]
        B[1, 1::3] = dN_xyz[1, :]
        B[2, 2::3] = dN_xyz[2, :]
        B[3, 0::3] = dN_xyz[1, :]
        B[3, 1::3] = dN_xyz[0, :]
        B[4, 1::3] = dN_xyz[2, :]
        B[4, 2::3] = dN_xyz[1, :]
        B[5, 0::3] = dN_xyz[2, :]
        B[5, 2::3] = dN_xyz[0, :]

        sig = D @ (B @ u_elem)
        stresses[gp_idx] = sig

        sxx, syy, szz, txy, tyz, tzx = sig
        tensor = np.array([
            [sxx, txy, tzx],
            [txy, syy, tyz],
            [tzx, tyz, szz],
        ], dtype=float)
        # eigvalsh artan sırada döner -> ters çevirip [sigma_1 (max çekme), sigma_2, sigma_3 (min/max basınç)] yap
        principals[gp_idx] = np.linalg.eigvalsh(tensor)[::-1]

    return {
        "gauss_points_nat": _GAUSS_PTS.copy(),
        "stress": stresses,            # (8, 6): sxx, syy, szz, txy, tyz, tzx
        "principal": principals,       # (8, 3): sigma_1 >= sigma_2 >= sigma_3
        "centroid_stress": stresses.mean(axis=0),
        "centroid_principal": principals.mean(axis=0),
    }

@dataclass
class SolidStressResult:
    unique_id: int
    label: str
    gauss_points_nat: np.ndarray     # (8, 3)
    stress: np.ndarray               # (8, 6): sxx, syy, szz, txy, tyz, tzx [MPa]
    principal: np.ndarray            # (8, 3): sigma_1 >= sigma_2 >= sigma_3 [MPa]
    centroid_stress: np.ndarray      # (6,)
    centroid_principal: np.ndarray   # (3,)
    s1_max: float                    # Maksimum asal çekme gerilmesi [MPa]
    s3_min: float                    # Minimum asal gerilme / maksimum basınç [MPa]


def recover_solid_stresses(
    mesh,
    project,
    displacements: np.ndarray,
) -> dict[int, SolidStressResult]:
    """SolverMesh içindeki tüm SolidElement'ler için 2x2x2 Gauss gerilmelerini hesaplar."""
    from app.analysis.stiffness_assembly import _resolve_solid_material

    results: dict[int, SolidStressResult] = {}
    u_vec = np.asarray(displacements, dtype=float)

    for solid_elem in getattr(mesh, "solids", {}).values():
        nodes = getattr(solid_elem, "nodes", None) or []
        if len(nodes) != 8:
            continue

        mat = _resolve_solid_material(solid_elem, project)
        if mat is None:
            continue

        E = float(getattr(mat, "E1", 0.0) or 0.0)
        nu = float(getattr(mat, "nu12", 0.0) or 0.0)
        if E <= 0.0:
            continue

        coords = np.array([[nd.x, nd.y, nd.z] for nd in nodes], dtype=float)
        u_elem = np.zeros(24, dtype=float)
        valid = True
        for i, nd in enumerate(nodes):
            dofs = getattr(nd, "dof_indices", None)
            if not dofs or len(dofs) < 3:
                valid = False
                break
            for j in range(3):
                d = dofs[j]
                if d is not None and 0 <= d < u_vec.size:
                    u_elem[3 * i + j] = u_vec[d]
        if not valid:
            continue

        raw = hexa8_gauss_stresses(coords, u_elem, E, nu)
        principals = raw["principal"]
        uid = int(getattr(solid_elem, "unique_id", 0))
        results[uid] = SolidStressResult(
            unique_id=uid,
            label=str(getattr(solid_elem, "label", f"S{uid}")),
            gauss_points_nat=raw["gauss_points_nat"],
            stress=raw["stress"],
            principal=principals,
            centroid_stress=raw["centroid_stress"],
            centroid_principal=raw["centroid_principal"],
            s1_max=float(np.max(principals[:, 0])),
            s3_min=float(np.min(principals[:, 2])),
        )

    return results