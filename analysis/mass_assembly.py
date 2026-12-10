# analysis/mass_assembly.py
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy import sparse

from analysis.stiffness_assembly import transformation_matrix
from core.units import G_M_S2, MEGAGRAM
from domain.definition import LoadDirection
from logging_config import CadLogger

logger = CadLogger.get(__name__)

VERTICAL_DIRECTIONS = {
    LoadDirection.GRAVITY, LoadDirection.GLOBAL_Z,
    LoadDirection.PROJECTED_Z, LoadDirection.LOCAL_3,
}

# solve_static ile aynı kodlama: 3/6/Z = Z (veya yerel 3), 9/PZ = izdüşümlü Z, 10/GRAV = yerçekimi.
# NOT: "7" izdüşümlü X'tir (yatay); eski sürümde yanlışlıkla dikey sayılıyordu.
_VERTICAL_DIR_CODES = {"3", "6", "9", "10", "Z", "PZ", "GRAV", "GRAVITY"}


@dataclass
class MassContribution:
    source_type: str
    element_id: int
    element_label: str
    pattern: str
    mass_kg: float


@dataclass
class MassAssembly:
    num_dofs: int
    M_global: sparse.csc_matrix
    node_masses: dict[str, float]
    contributions: list[MassContribution] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    total_self_kg: float = 0.0
    total_dead_kg: float = 0.0
    # total_live_kg zaten n_live ile çarpılmış (etkin) kütledir.
    total_live_kg: float = 0.0
    n_live: float = 0.3
    node_masses_by_axis: dict[str, tuple[float, float, float]] = field(default_factory=dict)

    @property
    def total_kg(self) -> float:
        # Eski sürüm n_live'ı ikinci kez uyguluyordu (0.3 yerine 0.09).
        return self.total_self_kg + self.total_dead_kg + self.total_live_kg

    @property
    def total_ton(self) -> float:
        return self.total_kg / MEGAGRAM


# ============================================================================
# Yardımcılar
# ============================================================================

def _is_vertical_load_set(load) -> bool:
    ld = str(getattr(load, "load_dir", "") or "").strip().upper()
    if ld:
        return ld in _VERTICAL_DIR_CODES
    return getattr(load, "direction", None) in VERTICAL_DIRECTIONS


def _pattern_kind(design_type: str) -> str:
    t = str(design_type or "").upper().strip()
    if "DEAD" in t:  # SUPERDEAD dahil
        return "dead"
    if "LIVE" in t:  # ROOFLIVE, PATTERNLIVE dahil
        return "live"
    return "other"


def _node_key_map(math_model) -> dict[object, str]:
    out = {}
    for key, node in math_model.nodes.items():
        out[key] = key
        uid = getattr(node, "unique_id", None)
        if uid is not None:
            out[uid] = key
    return out


def _polygon_area_3d(nodes) -> float:
    if len(nodes) < 3:
        return 0.0
    pts = np.array([[n.x, n.y, n.z] for n in nodes], dtype=float)
    nxt = np.roll(pts, -1, axis=0)
    normal = np.array([
        np.sum((pts[:, 1] - nxt[:, 1]) * (pts[:, 2] + nxt[:, 2])),
        np.sum((pts[:, 2] - nxt[:, 2]) * (pts[:, 0] + nxt[:, 0])),
        np.sum((pts[:, 0] - nxt[:, 0]) * (pts[:, 1] + nxt[:, 1])),
    ])
    return float(np.linalg.norm(normal) / 2.0)


def _load_segment_value(seg, key: str, default=0.0) -> float:
    if isinstance(seg, dict):
        return float(seg.get(key, default))
    return float(getattr(seg, key, default))


def _distributed_load_mass_kg(load, frame_length: float) -> float:
    segs = getattr(load, "segments", None)
    if segs:
        is_rel = bool(getattr(load, "is_relative", True))
        total_force_N = 0.0
        for seg in segs:
            x1 = _load_segment_value(seg, "x1", 0.0)
            x2 = _load_segment_value(seg, "x2", 1.0)
            q1 = abs(_load_segment_value(seg, "q1", 0.0))
            q2 = abs(_load_segment_value(seg, "q2", 0.0))
            dx = x2 - x1
            if dx <= 0:
                continue
            seg_len_mm = dx * frame_length if is_rel else dx
            total_force_N += 0.5 * (q1 + q2) * seg_len_mm
        return total_force_N / G_M_S2

    p1 = getattr(load, "p1", None)
    p2 = getattr(load, "p2", None)
    if p1 is None or p2 is None:
        return 0.0
    p_avg = 0.5 * (abs(float(p1)) + abs(float(p2)))
    return (p_avg * frame_length) / G_M_S2


# ============================================================================
# Eleman kütle matrisleri
# ============================================================================

def local_consistent_mass(
    A: float, L: float, rho: float, J: float, I33: float, I22: float
) -> np.ndarray:
    m = rho * A * L
    m_mat = np.zeros((12, 12), dtype=float)

    if L <= 0 or m <= 0:
        return m_mat

    c_ax = m / 6.0
    m_mat[0, 0] = 2.0 * c_ax
    m_mat[0, 6] = c_ax
    m_mat[6, 0] = c_ax
    m_mat[6, 6] = 2.0 * c_ax

    m_t = m * (J / A) if A > 0 else m
    c_t = m_t / 6.0
    m_mat[3, 3] = 2.0 * c_t
    m_mat[3, 9] = c_t
    m_mat[9, 3] = c_t
    m_mat[9, 9] = 2.0 * c_t

    c_b = m / 420.0
    L2 = L * L
    beam_m1 = c_b * np.array([
        [156.0, 22.0 * L, 54.0, -13.0 * L],
        [22.0 * L, 4.0 * L2, 13.0 * L, -3.0 * L2],
        [54.0, 13.0 * L, 156.0, -22.0 * L],
        [-13.0 * L, -3.0 * L2, -22.0 * L, 4.0 * L2],
    ])
    idx1 = np.array([1, 5, 7, 11], dtype=np.intp)
    m_mat[np.ix_(idx1, idx1)] += beam_m1

    beam_m2 = c_b * np.array([
        [156.0, -22.0 * L, 54.0, 13.0 * L],
        [-22.0 * L, 4.0 * L2, -13.0 * L, -3.0 * L2],
        [54.0, -13.0 * L, 156.0, 22.0 * L],
        [13.0 * L, -3.0 * L2, 22.0 * L, 4.0 * L2],
    ])
    idx2 = np.array([2, 4, 8, 10], dtype=np.intp)
    m_mat[np.ix_(idx2, idx2)] += beam_m2

    return 0.5 * (m_mat + m_mat.T)


def _build_tri_template() -> np.ndarray:
    """Birim kütleli üçgenin 18x18 öteleme kütle matrisi (dönmeler 0)."""
    sub = (1.0 / 12.0) * np.array([
        [2.0, 1.0, 1.0],
        [1.0, 2.0, 1.0],
        [1.0, 1.0, 2.0],
    ])
    t = np.zeros((18, 18), dtype=float)
    for off in range(3):
        idx = np.array([off, 6 + off, 12 + off], dtype=np.intp)
        t[np.ix_(idx, idx)] = sub
    return t


_TRI_TEMPLATE = _build_tri_template()


def triangle_consistent_mass_3d(nodes: list, thickness: float, material) -> np.ndarray:
    """Üçgen elemanın tutarlı kütle matrisi (global eksenlerde, ton).

    Her ötelenme bileşeni için aynı skaler kütle matrisi kullanıldığından matris
    dönüşümden etkilenmez (Rᵀ·I·R = I); eski sürümdeki T dönüşümü gereksizdi.
    """
    if len(nodes) < 3:
        return np.zeros((0, 0), dtype=float)

    rho = float(getattr(material, "density", 0.0) or 0.0)
    t = float(thickness)
    if rho <= 0 or t <= 0:
        return np.zeros((18, 18), dtype=float)

    p0, p1, p2 = (np.array([n.x, n.y, n.z], dtype=float) for n in nodes[:3])
    area = 0.5 * float(np.linalg.norm(np.cross(p1 - p0, p2 - p0)))
    if area < 1e-9:
        return np.zeros((18, 18), dtype=float)

    return (rho * t * area) * _TRI_TEMPLATE


def _node_translation_dofs(node, num_dofs: int) -> list[int]:
    dofs = getattr(node, "dof_indices", None)
    if not dofs or len(dofs) < 3:
        return []
    out = []
    for off in (0, 1, 2):
        d = dofs[off]
        if d is not None and 0 <= d < num_dofs:
            out.append(int(d))
    return out


def _push_block(
    rows: list[np.ndarray],
    cols: list[np.ndarray],
    vals: list[np.ndarray],
    dofs: list[int],
    mat: np.ndarray,
) -> None:
    d_arr = np.asarray(dofs, dtype=np.int64)
    n = d_arr.size
    rows.append(np.repeat(d_arr, n))
    cols.append(np.tile(d_arr, n))
    vals.append(mat.ravel())


# ============================================================================
# Montaj
# ============================================================================

class _MassBuilder:
    """build_mass'in durumunu (kütle defteri + COO listeleri) tutar."""

    def __init__(self, math_model, project, num_dofs: int, n_live: float, patterns) -> None:
        self.model = math_model
        self.project = project
        self.num_dofs = num_dofs
        self.key_of = _node_key_map(math_model)

        self.pattern_kind: dict[str, str] = {}
        self.pattern_factor: dict[str, float] = {}
        for name, lp in (patterns or {}).items():
            kind = _pattern_kind(getattr(lp, "design_type", "Dead"))
            self.pattern_kind[name] = kind
            self.pattern_factor[name] = (
                1.0 if kind == "dead" else (n_live if kind == "live" else 0.0)
            )

        self.node_masses: dict[str, float] = {k: 0.0 for k in math_model.nodes.keys()}
        self.node_masses_by_axis: dict[str, list[float]] = {
            k: [0.0, 0.0, 0.0] for k in math_model.nodes.keys()
        }
        self.contributions: list[MassContribution] = []
        self.warnings: list[str] = []

        self.rows: list[np.ndarray] = []
        self.cols: list[np.ndarray] = []
        self.vals: list[np.ndarray] = []
        self.lumped = np.zeros(num_dofs, dtype=float)

        # Alan geometrisi bir kez hesaplanır.
        self._area_geom: dict[int, float] = {}

    # --- defter -----------------------------------------------------------

    def add(self, node, mass_kg: float) -> None:
        self.add_key(self.key_of.get(getattr(node, "unique_id", None)), mass_kg)

    def add_key(self, key, mass_kg: float) -> None:
        if key is None or mass_kg <= 0 or not math.isfinite(mass_kg):
            return
        self.node_masses[key] += mass_kg
        for axis in range(3):
            self.node_masses_by_axis[key][axis] += mass_kg

    def contrib(self, source_type: str, elem_id, label: str, pattern: str, mass_kg: float) -> None:
        self.contributions.append(
            MassContribution(source_type, elem_id, label, pattern, mass_kg)
        )

    def lump(self, node, mass_kg: float) -> None:
        if mass_kg <= 0:
            return
        m_ton = mass_kg / MEGAGRAM
        for d in _node_translation_dofs(node, self.num_dofs):
            self.lumped[d] += m_ton

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)
        logger.warning("[Mass] %s", msg)

    def area_geom(self, area) -> float:
        key = id(area)
        if key not in self._area_geom:
            self._area_geom[key] = _polygon_area_3d(getattr(area, "nodes", None) or [])
        return self._area_geom[key]

    def factor(self, pattern: str) -> float:
        return self.pattern_factor.get(pattern, 0.0)

    # --- frame ------------------------------------------------------------

    def frames_self(self) -> None:
        for frame in self.model.frames.values():
            sec = getattr(frame, "section", None)
            mat = getattr(sec, "material", None) if sec else None
            if mat is None:
                continue

            params = sec.profile_params or {}
            A = float(params.get("Area", 0.0))
            J = float(params.get("J", 0.0))
            I33 = float(params.get("I33", 0.0))
            I22 = float(params.get("I22", 0.0))

            L = frame.get_length()
            rho = float(getattr(mat, "density", 0.0) or 0.0)
            if A <= 0 or L <= 0 or rho <= 0:
                continue

            m_kg = A * L * rho * MEGAGRAM  # mm² * mm * ton/mm³ = ton -> kg
            self.add(frame.node_i, m_kg / 2.0)
            self.add(frame.node_j, m_kg / 2.0)
            self.contrib("frame_self", frame.unique_id, frame.label, "", m_kg)

            dofs_i = getattr(frame.node_i, "dof_indices", None)
            dofs_j = getattr(frame.node_j, "dof_indices", None)
            if not dofs_i or not dofs_j:
                # Defterde var ama M'de yok: sessizce bırakma.
                self.warn(f"Frame {frame.label}: düğüm dof_indices yok, kütle matrise eklenmedi.")
                continue

            p1 = (frame.node_i.x, frame.node_i.y, frame.node_i.z)
            p2 = (frame.node_j.x, frame.node_j.y, frame.node_j.z)
            T, _ = transformation_matrix(p1, p2, getattr(frame, "rotation_deg", 0.0) or 0.0)
            m_loc = local_consistent_mass(A=A, L=L, rho=rho, J=J, I33=I33, I22=I22)
            _push_block(
                self.rows, self.cols, self.vals,
                list(dofs_i) + list(dofs_j), T.T @ m_loc @ T,
            )

    def frames_loads(self) -> None:
        for frame in self.model.frames.values():
            loads = getattr(frame, "dist_loads", None)
            if not loads:
                continue
            L = frame.get_length()
            if L <= 0:
                continue
            if not getattr(frame.node_i, "dof_indices", None) or not getattr(frame.node_j, "dof_indices", None):
                continue

            for load in loads:
                if not _is_vertical_load_set(load):
                    continue
                pat = getattr(load, "pattern_name", "")
                factor = self.factor(pat)
                if factor <= 0:
                    continue
                mass_kg = _distributed_load_mass_kg(load, L)
                if mass_kg <= 0:
                    continue

                half = mass_kg * factor / 2.0
                for nd in (frame.node_i, frame.node_j):
                    self.add(nd, half)
                    self.lump(nd, half)
                self.contrib("frame_load", frame.unique_id, frame.label, pat, mass_kg)

    # --- area -------------------------------------------------------------

    def areas_self(self) -> None:
        for area in self.model.areas.values():
            nodes = getattr(area, "nodes", None) or []
            n_nodes = len(nodes)
            if n_nodes < 3:
                continue
            area_sec = getattr(area, "area_section", None)
            thickness = float(getattr(area, "thickness", 0.0) or 0.0)
            if thickness == 0.0 and area_sec is not None:
                thickness = float(getattr(area_sec, "thickness", 0.0) or 0.0)
            if thickness <= 0:
                continue
            mat = getattr(area, "material", None) or (
                getattr(area_sec, "material", None) if area_sec else None
            )
            if mat is None:
                continue

            geom_A = self.area_geom(area)
            rho = float(getattr(mat, "density", 0.0) or 0.0)
            if geom_A <= 0 or rho <= 0:
                continue

            m_kg = geom_A * thickness * rho * MEGAGRAM
            per_node = m_kg / n_nodes
            for nd in nodes:
                self.add(nd, per_node)
            self.contrib("area_self", area.unique_id, area.label, "", m_kg)

            for i in range(1, n_nodes - 1):
                tri = [nodes[0], nodes[i], nodes[i + 1]]
                m_tri = triangle_consistent_mass_3d(tri, thickness, mat)
                if m_tri.size == 0:
                    continue
                tri_dofs: list[int] = []
                for nd in tri:
                    dofs = getattr(nd, "dof_indices", None)
                    if not dofs:
                        break
                    tri_dofs.extend(dofs)
                else:
                    if len(tri_dofs) == 18:
                        _push_block(self.rows, self.cols, self.vals, tri_dofs, m_tri)
                        continue
                self.warn(f"Area {area.label}: üçgen {i} için dof_indices eksik, kütle matrise eklenmedi.")

    def _area_surface_load(self, area, load, source_type: str) -> None:
        pat = getattr(load, "pattern_name", "")
        factor = self.factor(pat)
        if factor <= 0:
            return
        val = abs(float(getattr(load, "value", 0.0)))
        if val <= 0:
            return

        geom_A = self.area_geom(area)
        mass_kg = (val * geom_A) / G_M_S2
        per_node = mass_kg * factor / len(area.nodes)
        for nd in area.nodes:
            self.add(nd, per_node)
            self.lump(nd, per_node)
        self.contrib(source_type, area.unique_id, area.label, pat, mass_kg)

    def areas_loads(self) -> None:
        for area in self.model.areas.values():
            if not getattr(area, "nodes", None) or self.area_geom(area) <= 0:
                continue

            for load in getattr(area, "uniform_loads", None) or []:
                # solve_static ile tutarlı: yön verilmemişse yerçekimi kabul edilir.
                d = getattr(load, "direction", None)
                if d is not None and d not in VERTICAL_DIRECTIONS:
                    continue
                self._area_surface_load(area, load, "area_uniform")

            for load in getattr(area, "uniform_to_frame_loads", None) or []:
                ld = str(getattr(load, "load_dir", "") or "").strip().upper()
                d = getattr(load, "direction", None)
                if ld not in _VERTICAL_DIR_CODES and d not in VERTICAL_DIRECTIONS:
                    continue
                self._area_surface_load(area, load, "area_to_frame")

    # --- solid / düğüm ----------------------------------------------------

    def solids_self(self) -> None:
        solids = getattr(self.model, "solids", None) or {}
        if not solids:
            return
        from analysis.solid_h8 import hexa8_volume
        from analysis.stiffness_assembly import _resolve_solid_material

        for solid_elem in solids.values():
            nodes = getattr(solid_elem, "nodes", None) or []
            if len(nodes) != 8:
                continue
            mat = _resolve_solid_material(solid_elem, self.project)
            if mat is None:
                continue
            rho = float(getattr(mat, "density", 0.0) or 0.0)
            if rho <= 0.0:
                continue

            coords = np.array([[nd.x, nd.y, nd.z] for nd in nodes], dtype=float)
            try:
                vol = hexa8_volume(coords)
            except ValueError:
                continue
            if vol <= 0.0:
                continue

            m_kg = vol * rho * MEGAGRAM
            per_node_kg = m_kg / 8.0
            for nd in nodes:
                self.add(nd, per_node_kg)
                self.lump(nd, per_node_kg)
            self.contrib("solid_self", solid_elem.unique_id, solid_elem.label, "", m_kg)

    def node_loads(self) -> None:
        for key, node in self.model.nodes.items():
            for load in getattr(node, "loads", None) or []:
                pat = getattr(load, "pattern_name", "")
                factor = self.factor(pat)
                if factor <= 0:
                    continue
                fz = abs(float(getattr(load, "fz", 0.0) or 0.0))
                if fz <= 0:
                    continue

                mass_kg = fz / G_M_S2
                contrib_kg = mass_kg * factor
                self.add_key(key, contrib_kg)
                self.contrib("node_point", node.unique_id, node.label, pat, mass_kg)
                self.lump(node, contrib_kg)

    def nodal_masses(self) -> None:
        for key, node in self.model.nodes.items():
            values = tuple(float(value or 0.0) for value in node.total_mass)
            if not any(values):
                continue
            if not all(math.isfinite(value) for value in values):
                self.warn(f"Node {node.label}: atanmış kütle sonlu değil, matrise eklenmedi.")
                continue

            axes_kg = tuple(value * MEGAGRAM for value in values[:3])
            for axis, mass_kg in enumerate(axes_kg):
                self.node_masses_by_axis[key][axis] += mass_kg
                if mass_kg:
                    self.contrib(
                        f"node_mass_u{axis + 1}",
                        node.unique_id,
                        node.label,
                        "",
                        mass_kg,
                    )

            # Directional nodal values belong in M_global, not scalar total_kg.
            dofs = getattr(node, "dof_indices", None)
            if not dofs or len(dofs) != 6:
                self.warn(f"Node {node.label}: dof_indices yok, atanmış kütle matrise eklenmedi.")
                continue
            for dof, value in zip(dofs, values):
                if dof is None or not 0 <= dof < self.num_dofs or value == 0.0:
                    continue
                entry = np.asarray([int(dof)], dtype=np.int64)
                self.rows.append(entry)
                self.cols.append(entry)
                self.vals.append(np.asarray([value], dtype=float))

    # --- sonuç --------------------------------------------------------------

    def matrix(self) -> sparse.csc_matrix:
        nz = np.flatnonzero(self.lumped > 0.0).astype(np.int64)
        if nz.size > 0:
            self.rows.append(nz)
            self.cols.append(nz)
            self.vals.append(self.lumped[nz])

        if not self.rows:
            return sparse.csc_matrix((self.num_dofs, self.num_dofs), dtype=float)

        M = sparse.coo_matrix(
            (np.concatenate(self.vals), (np.concatenate(self.rows), np.concatenate(self.cols))),
            shape=(self.num_dofs, self.num_dofs),
        ).tocsc()
        return 0.5 * (M + M.T)

    def totals(self) -> tuple[float, float, float]:
        total_self = total_dead = total_live = 0.0
        for c in self.contributions:
            if c.source_type.endswith("_self"):
                total_self += c.mass_kg
            elif c.pattern:
                kind = self.pattern_kind.get(c.pattern)
                eff = c.mass_kg * self.pattern_factor.get(c.pattern, 0.0)
                if kind == "dead":
                    total_dead += eff
                elif kind == "live":
                    total_live += eff
        return total_self, total_dead, total_live


def build_mass(
    math_model,
    project,
    n_live: float = 0.3,
    *,
    validate: bool = True,
) -> MassAssembly:
    from analysis.stiffness_assembly import ensure_dof_indices

    num_dofs = len(math_model.nodes) * 6
    ensure_dof_indices(math_model)

    builder = _MassBuilder(
        math_model, project, num_dofs, n_live, getattr(project, "load_patterns", {}) or {}
    )

    builder.frames_self()
    builder.frames_loads()
    builder.areas_self()
    builder.areas_loads()
    builder.solids_self()
    builder.node_loads()
    builder.nodal_masses()

    total_self, total_dead, total_live = builder.totals()
    asm = MassAssembly(
        num_dofs=num_dofs,
        M_global=builder.matrix(),
        node_masses=builder.node_masses,
        node_masses_by_axis={
            key: tuple(values)
            for key, values in builder.node_masses_by_axis.items()
        },
        contributions=builder.contributions,
        warnings=builder.warnings,
        total_self_kg=total_self,
        total_dead_kg=total_dead,
        total_live_kg=total_live,
        n_live=n_live,
    )

    logger.debug(
        "[Mass] self=%.3f kg dead=%.3f kg live(etkin)=%.3f kg toplam=%.3f kg (%.4f ton) | "
        "n_live=%.2f nnz(M)=%d",
        asm.total_self_kg, asm.total_dead_kg, asm.total_live_kg,
        asm.total_kg, asm.total_ton, n_live, asm.M_global.nnz,
    )

    if validate:
        from analysis.validation import validate_mass
        for e in validate_mass(asm, is_consistent=True):
            asm.warnings.append(e)
            logger.error("[Mass] %s", e)

    return asm