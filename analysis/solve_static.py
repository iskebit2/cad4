# analysis/solve_static.py
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from analysis.frame_resolver import (
    frame_load_direction_vector,
    resolve_frame_kinematics,
    resolve_section,
)
from analysis.mesher import build_solver_mesh
from analysis.validation import validate_model
from core.units import UnitSystem, convert_project_units
from data.enums import LoadDirection
from logging_config import CadLogger

if TYPE_CHECKING:
    from analysis.mesher import SolverMesh
    from domain.definition import FrameDistributedLoad, LoadPattern, PointLoad
    from domain.element import Area, Frame, Node
    from domain.project import Project

logger = CadLogger.get(__name__)

_GRAVITY_MM_S2 = 9806.65  # ton * mm/s² = N
_EPS = 1e-12
_TINY = 1e-15

# Frame serbest bırakma (release) anahtarları: yerel DOF sırası U1,U2,U3,R1,R2,R3.
_RELEASE_KEYS = (
    ("U1", "u1", "R1"),
    ("U2", "u2"),
    ("U3", "u3"),
    ("R4", "r1"),
    ("R2", "r2"),
    ("R3", "r3"),
)

# Gauss-Legendre 3 nokta, [0, 1] aralığı (en fazla 5. dereceden polinomu tam integre eder).
_GAUSS_XI = np.array([0.5 - math.sqrt(3.0 / 5.0) * 0.5, 0.5, 0.5 + math.sqrt(3.0 / 5.0) * 0.5])
_GAUSS_WI = np.array([5.0 / 18.0, 8.0 / 18.0, 5.0 / 18.0])

# (frame.id) -> (section_result, kinematics); bir analiz boyunca yeniden kullanılır.
KinCache = dict


@dataclass
class StaticCaseResult:
    case_name: str
    displacements: np.ndarray
    reactions: np.ndarray
    applied_forces: np.ndarray
    node_displacements: dict[str, np.ndarray] = field(default_factory=dict)
    node_reactions: dict[str, np.ndarray] = field(default_factory=dict)
    sum_F: np.ndarray = field(default_factory=lambda: np.zeros(6))
    sum_R: np.ndarray = field(default_factory=lambda: np.zeros(6))
    sum_M_about_origin: np.ndarray = field(default_factory=lambda: np.zeros(3))


# ============================================================================
# Küçük yardımcılar
# ============================================================================

def _node_dof_base(dof_map: dict[str, int], node: Node) -> int | None:
    return dof_map.get(f"N_{node.unique_id}")


def _add_point_load_to_dof(F: np.ndarray, base: int, load: PointLoad, scale: float) -> None:
    F[base:base + 6] += scale * np.array(
        [float(load.fx), float(load.fy), float(load.fz),
         float(load.mx), float(load.my), float(load.mz)],
        dtype=float,
    )


def _is_released(rel, keys: tuple[str, ...]) -> bool:
    if not rel:
        return False
    if isinstance(rel, dict):
        return any(bool(rel.get(k, False)) for k in keys)
    return any(bool(getattr(rel, k, False)) for k in keys)


def _apply_release_mask(f_loc: np.ndarray, release_i, release_j) -> None:
    """Serbest bırakılmış uç DOF'larının ankastrelik kuvvetlerini sıfırlar."""
    for idx, keys in enumerate(_RELEASE_KEYS):
        if _is_released(release_i, keys):
            f_loc[idx] = 0.0
        if _is_released(release_j, keys):
            f_loc[6 + idx] = 0.0


def _frame_kin(frame: Frame, cache: KinCache | None):
    """(section_result, kinematics). Aynı frame için tekrar hesaplanmaz."""
    key = id(frame)
    if cache is not None:
        hit = cache.get(key)
        if hit is not None:
            return hit
    sec_res = resolve_section(getattr(frame, "section", None), getattr(frame, "modifiers", None))
    kin = resolve_frame_kinematics(frame, sec_res)
    if cache is not None:
        cache[key] = (sec_res, kin)
    return sec_res, kin


def _scatter_clear_forces(
    F: np.ndarray,
    frame: Frame,
    kin,
    f_clear: np.ndarray,
    base_i: int,
    base_j: int,
) -> None:
    """Net açıklıktaki ankastrelik kuvvetlerini düğümlere (global) aktarır."""
    _apply_release_mask(f_clear, getattr(frame, "release_i", None), getattr(frame, "release_j", None))
    f_node_loc = kin.T_ecc.T @ (kin.H.T @ f_clear)
    f_glob = kin.T_axis.T @ f_node_loc
    F[base_i:base_i + 6] += f_glob[:6]
    F[base_j:base_j + 6] += f_glob[6:12]


# ============================================================================
# Frame yayılı yük ankastrelik kuvvetleri
# ============================================================================

def _trapezoidal_fef_transverse(
    a: float, b: float, q1: float, q2: float, L: float
) -> tuple[float, float, float, float]:
    seg_len = b - a
    if seg_len <= _EPS or L <= _EPS:
        return 0.0, 0.0, 0.0, 0.0

    x = a + _GAUSS_XI * seg_len
    q = q1 + _GAUSS_XI * (q2 - q1)
    u = x / L
    u2 = u * u
    u3 = u2 * u

    n1 = 1.0 - 3.0 * u2 + 2.0 * u3
    n2 = L * (u - 2.0 * u2 + u3)
    n3 = 3.0 * u2 - 2.0 * u3
    n4 = L * (-u2 + u3)

    dw = q * _GAUSS_WI * seg_len
    return (
        float(np.dot(dw, n1)),
        float(np.dot(dw, n2)),
        float(np.dot(dw, n3)),
        float(np.dot(dw, n4)),
    )


def _trapezoidal_fef_axial(
    a: float, b: float, q1: float, q2: float, L: float
) -> tuple[float, float]:
    """fi = ∫q(x)(1-x/L)dx, fj = ∫q(x)(x/L)dx.

    Önceki sürüm toplam kuvveti ağırlık merkezine koyuyordu; q1 = -q2 gibi işaret
    değiştiren yüklerde toplam sıfır çıkıp uç kuvvetleri yanlışlıkla sıfırlıyordu.
    """
    seg_len = b - a
    if seg_len <= _EPS or L <= _EPS:
        return 0.0, 0.0

    x = a + _GAUSS_XI * seg_len
    q = q1 + _GAUSS_XI * (q2 - q1)
    dw = q * _GAUSS_WI * seg_len
    s = x / L
    return float(np.dot(dw, 1.0 - s)), float(np.dot(dw, s))


def _add_uniform_local_vector_fef(f_loc: np.ndarray, q_loc: np.ndarray, L: float) -> None:
    qx, qy, qz = (float(q_loc[0]), float(q_loc[1]), float(q_loc[2]))

    if abs(qx) > _TINY:
        f_loc[0] += 0.5 * qx * L
        f_loc[6] += 0.5 * qx * L

    if abs(qy) > _TINY:
        f_loc[1] += 0.5 * qy * L
        f_loc[5] += (qy * L * L) / 12.0
        f_loc[7] += 0.5 * qy * L
        f_loc[11] -= (qy * L * L) / 12.0

    if abs(qz) > _TINY:
        f_loc[2] += 0.5 * qz * L
        f_loc[4] -= (qz * L * L) / 12.0
        f_loc[8] += 0.5 * qz * L
        f_loc[10] += (qz * L * L) / 12.0


def _assemble_frame_distributed_load(
    F: np.ndarray,
    frame: Frame,
    dload: FrameDistributedLoad,
    base_i: int,
    base_j: int,
    scale: float,
    kin=None,
) -> None:
    if not dload.segments:
        return

    if kin is None:
        _, kin = _frame_kin(frame, None)
    if kin.L_axis <= _EPS or kin.L_clear <= _EPS:
        return

    dir_vec, proj_factor = frame_load_direction_vector(
        kin.R_axis, kin.L_axis, dload.coord_sys, dload.load_dir, dload.direction
    )
    if proj_factor == 0.0:
        return

    local_dir = kin.R_axis @ (dir_vec * proj_factor)
    is_moment = str(dload.force_or_moment or "Force").strip().lower().startswith("m")

    L_axis = kin.L_axis
    L_clear = kin.L_clear
    x0_clear = kin.eff_off_i

    f_clear = np.zeros(12, dtype=float)

    for seg in dload.segments:
        x1 = float(seg.x1) * L_axis if dload.is_relative else float(seg.x1)
        x2 = float(seg.x2) * L_axis if dload.is_relative else float(seg.x2)
        a_full = max(0.0, min(L_axis, x1))
        b_full = max(0.0, min(L_axis, x2))
        if b_full <= a_full + _EPS:
            continue

        a = max(0.0, min(L_clear, a_full - x0_clear))
        b = max(0.0, min(L_clear, b_full - x0_clear))
        if b <= a + _EPS:
            continue

        span = b_full - a_full
        t_a = (a + x0_clear - a_full) / span
        t_b = (b + x0_clear - a_full) / span
        q1_raw = float(seg.q1) * scale
        q2_raw = float(seg.q2) * scale
        q1 = q1_raw + (q2_raw - q1_raw) * t_a
        q2 = q1_raw + (q2_raw - q1_raw) * t_b

        if is_moment:
            for comp in range(3):
                qc1 = q1 * float(local_dir[comp])
                qc2 = q2 * float(local_dir[comp])
                if abs(qc1) <= _TINY and abs(qc2) <= _TINY:
                    continue
                mi, mj = _trapezoidal_fef_axial(a, b, qc1, qc2, L_clear)
                f_clear[3 + comp] += mi
                f_clear[9 + comp] += mj
            continue

        qx1, qx2 = q1 * float(local_dir[0]), q2 * float(local_dir[0])
        if abs(qx1) > _TINY or abs(qx2) > _TINY:
            fi, fj = _trapezoidal_fef_axial(a, b, qx1, qx2, L_clear)
            f_clear[0] += fi
            f_clear[6] += fj

        qy1, qy2 = q1 * float(local_dir[1]), q2 * float(local_dir[1])
        if abs(qy1) > _TINY or abs(qy2) > _TINY:
            ri, mi, rj, mj = _trapezoidal_fef_transverse(a, b, qy1, qy2, L_clear)
            f_clear[1] += ri
            f_clear[5] += mi
            f_clear[7] += rj
            f_clear[11] += mj

        qz1, qz2 = q1 * float(local_dir[2]), q2 * float(local_dir[2])
        if abs(qz1) > _TINY or abs(qz2) > _TINY:
            ri, mi, rj, mj = _trapezoidal_fef_transverse(a, b, qz1, qz2, L_clear)
            f_clear[2] += ri
            f_clear[4] -= mi
            f_clear[8] += rj
            f_clear[10] -= mj

    _scatter_clear_forces(F, frame, kin, f_clear, base_i, base_j)


# ============================================================================
# Area / Solid yükleri
# ============================================================================

def _area_local_axes(nodes: list[Node]) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    default = (
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
        0.0,
    )
    pts = np.array([[nd.x, nd.y, nd.z] for nd in nodes], dtype=float)
    if len(pts) < 3:
        return default

    # Newell yöntemi
    nxt = np.roll(pts, -1, axis=0)
    normal = np.array([
        np.sum((pts[:, 1] - nxt[:, 1]) * (pts[:, 2] + nxt[:, 2])),
        np.sum((pts[:, 2] - nxt[:, 2]) * (pts[:, 0] + nxt[:, 0])),
        np.sum((pts[:, 0] - nxt[:, 0]) * (pts[:, 1] + nxt[:, 1])),
    ])

    norm_len = float(np.linalg.norm(normal))
    if norm_len <= _EPS:
        return default

    e3 = normal / norm_len
    e1 = pts[1] - pts[0]
    e1 = e1 - np.dot(e1, e3) * e3
    e1_len = float(np.linalg.norm(e1))
    if e1_len <= _EPS:
        ref = np.array([1.0, 0.0, 0.0]) if abs(e3[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        e1 = np.cross(ref, e3)
        e1 /= np.linalg.norm(e1)
    else:
        e1 /= e1_len
    e2 = np.cross(e3, e1)
    return e1, e2, e3, 0.5 * norm_len


def _projected_vec(e3: np.ndarray, axis: int, v: float) -> np.ndarray:
    """Izdüşümlü yük: yük, alanın `axis`'e dik düzlemdeki izdüşümüne uygulanır."""
    others = [i for i in range(3) if i != axis]
    out = np.zeros(3)
    out[axis] = v * math.hypot(float(e3[others[0]]), float(e3[others[1]]))
    return out


def _area_load_force_vector(
    e1: np.ndarray,
    e2: np.ndarray,
    e3: np.ndarray,
    coord_sys: str,
    load_dir: str,
    value: float,
    direction: LoadDirection | None = None,
) -> np.ndarray:
    v = float(value)

    if direction is not None:
        table = {
            LoadDirection.LOCAL_1: lambda: v * e1,
            LoadDirection.LOCAL_2: lambda: v * e2,
            LoadDirection.LOCAL_3: lambda: v * e3,
            LoadDirection.GLOBAL_X: lambda: np.array([v, 0.0, 0.0]),
            LoadDirection.GLOBAL_Y: lambda: np.array([0.0, v, 0.0]),
            LoadDirection.GLOBAL_Z: lambda: np.array([0.0, 0.0, v]),
            LoadDirection.PROJECTED_X: lambda: _projected_vec(e3, 0, v),
            LoadDirection.PROJECTED_Y: lambda: _projected_vec(e3, 1, v),
            LoadDirection.PROJECTED_Z: lambda: _projected_vec(e3, 2, v),
            LoadDirection.GRAVITY: lambda: np.array([0.0, 0.0, -v]),
        }
        fn = table.get(direction)
        if fn is not None:
            return fn()

    cs = str(coord_sys or "GLOBAL").strip().upper()
    ld = str(load_dir or "GRAVITY").strip().upper()

    if cs == "LOCAL":
        if ld in ("1", "X"):
            return v * e1
        if ld in ("2", "Y"):
            return v * e2
        return v * e3

    if ld in ("1", "4", "X"):
        return np.array([v, 0.0, 0.0])
    if ld in ("2", "5", "Y"):
        return np.array([0.0, v, 0.0])
    if ld in ("3", "6", "Z"):
        return np.array([0.0, 0.0, v])
    if ld in ("7", "PX"):
        return _projected_vec(e3, 0, v)
    if ld in ("8", "PY"):
        return _projected_vec(e3, 1, v)
    if ld in ("9", "PZ"):
        return _projected_vec(e3, 2, v)
    return np.array([0.0, 0.0, -v])  # 10 / GRAV / GRAVITY / bilinmeyen


def _assemble_solid_loads(
    F: np.ndarray,
    dof_map: dict[str, int],
    solid_elem,
    project,
    scale: float,
    self_weight_mult: float,
) -> None:
    if self_weight_mult == 0.0 or scale == 0.0:
        return

    nodes = getattr(solid_elem, "nodes", None) or []
    if len(nodes) != 8:
        return

    from analysis.solid_h8 import hexa8_volume
    from analysis.stiffness_assembly import _resolve_solid_material

    mat = _resolve_solid_material(solid_elem, project)
    if mat is None:
        return

    rho = float(getattr(mat, "density", 0.0) or 0.0)  # ton/mm³
    if rho <= 0.0:
        return

    bases = [_node_dof_base(dof_map, nd) for nd in nodes]
    if any(b is None for b in bases):
        return

    coords = np.array([[nd.x, nd.y, nd.z] for nd in nodes], dtype=float)
    try:
        vol = hexa8_volume(coords)  # mm³
    except ValueError:
        return
    if vol <= 0.0:
        return

    # rho [ton/mm³] * vol [mm³] = ton; * g [mm/s²] = N
    fz_node = -(scale * self_weight_mult * vol * rho * _GRAVITY_MM_S2) / 8.0
    for base in bases:
        F[base + 2] += fz_node


def _area_weight_force(area: Area, geom_area: float) -> float:
    """Alanın kendi ağırlığı [N]; malzeme yoksa 0."""
    area_sec = getattr(area, "area_section", None)
    mat = getattr(area, "material", None) or (
        getattr(area_sec, "material", None) if area_sec is not None else None
    )
    if mat is None:
        return 0.0

    w_sec = float(getattr(area_sec, "weight", 0.0) or 0.0) if area_sec is not None else 0.0
    if w_sec > 0.0:
        return w_sec * geom_area

    density = float(getattr(mat, "density", 0.0) or 0.0)
    # mass_assembly ile aynı kalınlık kuralı: alan kalınlığı yoksa kesitinkini kullan.
    thick = float(getattr(area, "thickness", 0.0) or 0.0)
    if thick == 0.0 and area_sec is not None:
        thick = float(getattr(area_sec, "thickness", 0.0) or 0.0)
    return density * thick * geom_area * _GRAVITY_MM_S2


def _assemble_area_loads(
    F: np.ndarray,
    dof_map: dict[str, int],
    area: Area,
    pattern_name: str,
    scale: float,
    self_weight_mult: float,
) -> None:
    nodes = getattr(area, "nodes", None) or []
    n_nodes = len(nodes)
    if n_nodes < 3:
        return

    uniform = [
        u for u in (getattr(area, "uniform_loads", None) or []) if u.pattern_name == pattern_name
    ]
    to_frame = [
        u for u in (getattr(area, "uniform_to_frame_loads", None) or []) if u.pattern_name == pattern_name
    ]
    gravity = [
        g for g in (getattr(area, "gravity_loads", None) or []) if g.pattern_name == pattern_name
    ]
    if not (uniform or to_frame or gravity) and self_weight_mult == 0.0:
        return

    e1, e2, e3, geom_area = _area_local_axes(nodes)
    if geom_area <= _EPS:
        return

    bases = [_node_dof_base(dof_map, nd) for nd in nodes]
    if any(b is None for b in bases):
        return

    total_force = np.zeros(3, dtype=float)

    for uload in (*uniform, *to_frame):
        f_vec = _area_load_force_vector(
            e1, e2, e3, uload.coordinate_system, "", uload.value, uload.direction,
        )
        total_force += scale * geom_area * f_vec

    # Yerçekimi yükleri ve kendi ağırlık çarpanı aynı ağırlık kuvvetini kullanır.
    g_total = np.zeros(3, dtype=float)
    for gload in gravity:
        g_total += (float(gload.multiplier_x), float(gload.multiplier_y), float(gload.multiplier_z))
    g_total[2] -= self_weight_mult
    if np.any(g_total != 0.0):
        total_force += scale * _area_weight_force(area, geom_area) * g_total

    if np.linalg.norm(total_force) <= _TINY:
        return

    nodal_f = total_force / float(n_nodes)
    for base in bases:
        F[base:base + 3] += nodal_f


# ============================================================================
# Yük vektörü montajı
# ============================================================================

def assemble_pattern_load_vector(
    project: Project,
    mesh: SolverMesh,
    dof_map: dict[str, int],
    num_dofs: int,
    pattern_name: str,
    pattern: LoadPattern | None = None,
    scale: float = 1.0,
    kin_cache: KinCache | None = None,
) -> np.ndarray:
    F = np.zeros(num_dofs, dtype=float)
    if scale == 0.0:
        return F

    sw_mult = float(getattr(pattern, "self_wt_mult", 0.0) or 0.0) if pattern is not None else 0.0

    # --- Düğüm yükleri
    internal = mesh.internal_node_keys
    for n_key, node in mesh.nodes.items():
        if n_key in internal:
            continue
        loads = getattr(node, "loads", None)
        if not loads:
            continue
        base = dof_map.get(n_key)
        if base is None:
            continue
        for p_load in loads:
            if p_load.pattern_name == pattern_name:
                _add_point_load_to_dof(F, base, p_load, scale)

    # --- Frame yükleri
    for frame in mesh.frames.values():
        dloads = [d for d in (getattr(frame, "dist_loads", None) or []) if d.pattern_name == pattern_name]
        gloads = [g for g in (getattr(frame, "gravity_loads", None) or []) if g.pattern_name == pattern_name]
        if not dloads and not gloads and sw_mult == 0.0:
            continue  # Bu pattern'de yükü yok: kinematik hesaplamaya gerek yok.

        ni = getattr(frame, "node_i", None)
        nj = getattr(frame, "node_j", None)
        if ni is None or nj is None:
            continue
        base_i = _node_dof_base(dof_map, ni)
        base_j = _node_dof_base(dof_map, nj)
        if base_i is None or base_j is None:
            continue

        sec_res, kin = _frame_kin(frame, kin_cache)
        if kin.L_axis <= _EPS or kin.L_clear <= _EPS:
            continue

        for dload in dloads:
            _assemble_frame_distributed_load(F, frame, dload, base_i, base_j, scale, kin=kin)

        w_line = float(sec_res.weight_per_len) if sec_res is not None else 0.0
        if w_line <= 0.0:
            continue

        # Yerçekimi yükleri + kendi ağırlık çarpanı doğrusal olduğundan tek vektörde toplanır.
        g_total = np.zeros(3, dtype=float)
        for g in gloads:
            g_total += (float(g.multiplier_x), float(g.multiplier_y), float(g.multiplier_z))
        g_total[2] -= sw_mult
        if not np.any(g_total != 0.0):
            continue

        q_loc = (scale * w_line) * (kin.R_axis @ g_total)
        f_clear = np.zeros(12, dtype=float)
        _add_uniform_local_vector_fef(f_clear, q_loc, kin.L_clear)
        if np.any(f_clear != 0.0):
            _scatter_clear_forces(F, frame, kin, f_clear, base_i, base_j)

    # --- Area ve solid yükleri
    for area in mesh.areas.values():
        _assemble_area_loads(F, dof_map, area, pattern_name, scale, sw_mult)

    for solid_elem in (getattr(mesh, "solids", None) or {}).values():
        _assemble_solid_loads(F, dof_map, solid_elem, project, scale, sw_mult)

    return F


def _assemble_accel_load_vector(
    M_global,
    num_dofs: int,
    accel_dir: str,
    scale: float,
) -> np.ndarray:
    axis_idx = {
        "UX": 0, "X": 0, "1": 0,
        "UY": 1, "Y": 1, "2": 1,
        "UZ": 2, "Z": 2, "3": 2,
        "RX": 3, "4": 3,
        "RY": 4, "5": 4,
        "RZ": 5, "6": 5,
    }.get(str(accel_dir or "").strip().upper())

    if axis_idx is None or scale == 0.0:
        return np.zeros(num_dofs, dtype=float)

    r = np.zeros(num_dofs, dtype=float)
    r[axis_idx::6] = 1.0
    return -float(scale) * (M_global @ r)


_PATTERN_LOAD_TYPES = ("load pattern", "pattern", "load")


def assemble_load_case_vector(
    project,
    mesh,
    dof_map,
    num_dofs,
    load_case,
    M_global=None,
    kin_cache: KinCache | None = None,
):
    F = np.zeros(num_dofs, dtype=float)
    patterns = getattr(project, "load_patterns", None) or {}
    case_name = getattr(load_case, "name", "?")
    assignments = getattr(load_case, "static_assignments", None) or []
    logger.debug(
        "[load_case] case=%r patterns=%d dof_map=%d frames=%d assignments=%d",
        case_name, len(patterns), len(dof_map),
        len(getattr(mesh, "frames", ()) or ()), len(assignments),
    )

    for item in assignments:
        ltype = str(item.load_type or "Load pattern").strip().lower()
        sf = float(item.load_sf)
        if sf == 0.0:
            continue

        if ltype not in _PATTERN_LOAD_TYPES:
            # Daha önce sessizce atlanıyordu; kullanıcı yükün uygulanmadığını fark etmiyordu.
            logger.warning(
                "[load_case] %r: desteklenmeyen yük tipi %r (%r) atlandı.",
                case_name, item.load_type, item.load_name,
            )
            continue

        pattern = patterns.get(item.load_name)
        if pattern is None:
            logger.warning(
                "[load_case] %r: load pattern %r bulunamadı; yalnızca elemanlara "
                "atanmış yükler uygulanır, kendi ağırlık çarpanı 0 kabul edildi.",
                case_name, item.load_name,
            )

        F_pat = assemble_pattern_load_vector(
            project=project, mesh=mesh, dof_map=dof_map, num_dofs=num_dofs,
            pattern_name=item.load_name, pattern=pattern, scale=sf,
            kin_cache=kin_cache,
        )
        F += F_pat
        logger.debug(
            "[load_case] %r pattern=%r sf=%.3f -> nonzero=%d |F_pat|=%.3e",
            case_name, item.load_name, sf,
            int(np.count_nonzero(np.abs(F_pat) > 1e-9)), float(np.linalg.norm(F_pat)),
        )
    return F


# ============================================================================
# Çözüm
# ============================================================================

def _log_solver_topology_once(solver, mesh) -> None:
    """DOF/mesnet bilgisini solver başına bir kez (DEBUG) logla."""
    if getattr(solver, "_topology_logged", False) or not logger.isEnabledFor(logging.DEBUG):
        return
    solver._topology_logged = True

    nodes = getattr(mesh, "nodes", None) or {}
    logger.debug(
        "[solve_static] mesh: %d düğüm, %d dof, %d serbest, %d sabit",
        len(nodes), solver.num_dofs, solver.free_dofs.size, len(solver.fixed_dofs),
    )
    for i, (key, node) in enumerate(nodes.items()):
        if i >= 20:
            logger.debug("[solve_static] ... (+%d düğüm)", len(nodes) - i)
            break
        r = getattr(node, "restraint", None)
        flags = " ".join(
            f"{ax}={bool(getattr(r, ax, False))}" for ax in ("ux", "uy", "uz", "rx", "ry", "rz")
        )
        logger.debug("[solve_static] %s: dof=%s restraint=[%s]",
                     key, getattr(node, "dof_indices", None), flags)

    if solver.free_dofs.size <= 50:
        logger.debug("[solve_static] free_dofs=%s", solver.free_dofs.tolist())
        logger.debug("[solve_static] fixed_dofs=%s", sorted(solver.fixed_dofs))


def _global_equilibrium(
    F: np.ndarray,
    R: np.ndarray,
    dof_map: dict[str, int],
    nodes: dict,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ΣF, ΣR ve (F+R)'nin orijine göre toplam momenti (denge artığı, ≈0 beklenir)."""
    sum_F = np.array([F[i::6].sum() for i in range(6)])
    sum_R = np.array([R[i::6].sum() for i in range(6)])

    keys = [k for k in dof_map if nodes.get(k) is not None]
    if not keys:
        return sum_F, sum_R, np.zeros(3)

    bases = np.fromiter((dof_map[k] for k in keys), dtype=np.intp, count=len(keys))
    xyz = np.array([[nodes[k].x, nodes[k].y, nodes[k].z] for k in keys], dtype=float)
    idx = bases[:, None] + np.arange(6)
    total = F[idx] + R[idx]                      # (n, 6): kuvvet + moment
    sum_M = total[:, 3:].sum(axis=0) + np.cross(xyz, total[:, :3]).sum(axis=0)
    return sum_F, sum_R, sum_M


def solve_static_case(
    project,
    solver,
    mesh: SolverMesh,
    case_name: str,
    kin_cache: KinCache | None = None,
) -> StaticCaseResult:
    load_case = (getattr(project, "load_cases", None) or {}).get(case_name)
    if load_case is None:
        raise KeyError(f"LoadCase bulunamadı: {case_name}")

    _log_solver_topology_once(solver, mesh)

    dof_map = solver.dof_map
    num_dofs = solver.num_dofs

    F = assemble_load_case_vector(
        project=project,
        mesh=mesh,
        dof_map=dof_map,
        num_dofs=num_dofs,
        load_case=load_case,
        M_global=getattr(solver, "M", None),
        kin_cache=kin_cache,
    )
    logger.debug(
        "[solve_static_case] %s: |F|=%.6e nonzero=%d free=%d dofs=%d",
        case_name, np.linalg.norm(F), np.count_nonzero(np.abs(F) > 1e-9),
        solver.free_dofs.size, num_dofs,
    )

    U, R = solver.static_solve(F)
    logger.debug("[solve_static_case] %s: |U|=%.6e |R|=%.6e",
                 case_name, np.linalg.norm(U), np.linalg.norm(R))

    node_disp = {k: U[b:b + 6].copy() for k, b in dof_map.items()}
    node_reac = {k: R[b:b + 6].copy() for k, b in dof_map.items()}

    sum_F, sum_R, sum_M = _global_equilibrium(F, R, dof_map, mesh.nodes)
    logger.debug(
        "[solve_static_case] %s: ΣF=%s ΣR=%s ΣM(F+R)=%s",
        case_name,
        np.array2string(sum_F[:3], precision=4),
        np.array2string(sum_R[:3], precision=4),
        np.array2string(sum_M, precision=4),
    )

    return StaticCaseResult(
        case_name=case_name,
        displacements=U,
        reactions=R,
        applied_forces=F,
        node_displacements=node_disp,
        node_reactions=node_reac,
        sum_F=sum_F,
        sum_R=sum_R,
        sum_M_about_origin=sum_M,
    )


def run_static_analysis(project, case_names=None, *, n_live=0.3, validate=True, use_shear_deform=True):
    from analysis.mass_assembly import build_mass
    from analysis.solver import StructuralSolver
    from analysis.stiffness_assembly import build_stiffness, ensure_dof_indices

    convert_project_units(project, UnitSystem.N_MM, reason="static_analysis")
    model = project.math_model
    if validate:
        validate_model(model, project, strict=True)

    mesh = build_solver_mesh(model)
    mass_asm = build_mass(mesh, project, n_live=n_live, validate=validate)
    stiff_asm = build_stiffness(mesh, project, validate=validate, use_shear_deform=use_shear_deform)

    # build_stiffness dof_indices'i silmiş olabilir: dof_map'i garanti et.
    dof_map = ensure_dof_indices(mesh)
    if len(dof_map) != len(mesh.nodes):
        raise RuntimeError(
            f"dof_map boş/eksik: mesh.nodes={len(mesh.nodes)}, dof_map={len(dof_map)}. "
            f"build_stiffness dof_indices'i siliyor olabilir."
        )

    solver = StructuralSolver(
        K_global=stiff_asm.K_global,
        M_global=mass_asm.M_global,
        num_dofs=mass_asm.num_dofs,
        dof_map=dof_map,
        nodes=mesh.nodes,
    )

    all_cases = getattr(project, "load_cases", None) or {}
    targets = case_names if case_names is not None else list(all_cases.keys())

    kin_cache: KinCache = {}  # frame kinematiği tüm yük durumları için bir kez hesaplanır
    return {
        cname: solve_static_case(project, solver, mesh, cname, kin_cache=kin_cache)
        for cname in targets
    }