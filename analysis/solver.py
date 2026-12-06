# analysis/solver.py
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import sparse
from scipy.linalg import eigh
from scipy.sparse.linalg import ArpackNoConvergence, eigsh, splu

from logging_config import CadLogger

logger = CadLogger.get(__name__)

_DOF_NAMES = ("ux", "uy", "uz", "rx", "ry", "rz")

# Bu boyutun altında yoğun (dense) yöntemler kullanılır.
_DENSE_EIG_LIMIT = 60       # modal_solve: eigh ↔ eigsh
_DENSE_DIAG_LIMIT = 2000    # mekanizma teşhisi (yalnızca hata durumunda)


@dataclass
class ModalResult:
    frequencies: np.ndarray
    periods: np.ndarray
    mode_shapes: np.ndarray
    modal_dofs: np.ndarray

    modal_mass: np.ndarray
    participation_factor_x: np.ndarray
    participation_factor_y: np.ndarray
    participation_factor_z: np.ndarray
    effective_mass_x: np.ndarray
    effective_mass_y: np.ndarray
    effective_mass_z: np.ndarray

    total_mass_x: float = 0.0
    total_mass_y: float = 0.0
    total_mass_z: float = 0.0

    def __len__(self) -> int:
        return len(self.periods)

    @property
    def n_modes(self) -> int:
        return len(self.periods)


def _as_csc(A) -> sparse.csc_matrix:
    if sparse.issparse(A):
        return A.tocsc()
    return sparse.csc_matrix(np.asarray(A, dtype=float))


class StructuralSolver:
    ROT_MASS_SCALE: float = 1e-6
    MIN_MASS: float = 1e-9
    EIGEN_TOL: float = 1e-6
    ZERO_DIAG_TOL: float = 1e-15
    RESIDUAL_WARN: float = 1e-6     # statik çözüm bağıl artık uyarı eşiği
    PIVOT_WARN: float = 1e-10       # LU pivot oranı uyarı eşiği

    def __init__(
        self,
        K_global,
        M_global,
        fixed_dofs=None,
        num_dofs: int | None = None,
        dof_map: dict[str, int] | None = None,
        nodes: dict | None = None,
        auto_stabilize_torsion: bool = True,
    ):
        self.K = _as_csc(K_global)
        self.M = _as_csc(M_global)
        n = self.K.shape[0]
        if self.K.shape != (n, n) or self.M.shape != self.K.shape:
            raise ValueError(
                f"K/M boyutları uyumsuz: K={self.K.shape}, M={self.M.shape}"
            )
        self.num_dofs = int(num_dofs) if num_dofs is not None else int(n)
        if self.num_dofs != n:
            raise ValueError(f"num_dofs={self.num_dofs} ama K boyutu={n}")

        self.dof_map = dict(dof_map) if dof_map is not None else {}
        if not self.dof_map and nodes is not None:
            self.dof_map = {
                n_key: int(node.dof_indices[0])
                for n_key, node in nodes.items()
                if getattr(node, "dof_indices", None)
            }
        if not self.dof_map and self.num_dofs > 0:
            raise RuntimeError(
                f"dof_map boş! num_dofs={self.num_dofs}. "
                f"Node'larda dof_indices atanmamış."
            )

        fixed_mask = np.zeros(self.num_dofs, dtype=bool)
        self._mark_fixed(fixed_mask, self._resolve_fixed(fixed_dofs, nodes))

        if self.num_dofs > 0:
            # Hiç rijitliği olmayan DOF'lar (örn. solid düğümlerinin dönmeleri).
            fixed_mask[np.abs(self.K.diagonal()) <= self.ZERO_DIAG_TOL] = True

        self.auto_stabilized_torsion = False
        if auto_stabilize_torsion and nodes is not None and not fixed_mask.all():
            if not any(
                getattr(getattr(nd, "restraint", None), "rx", False)
                for nd in nodes.values()
            ):
                free_now = np.flatnonzero(~fixed_mask)
                free_rx = free_now[free_now % 6 == 3]
                if free_rx.size:
                    fixed_mask[free_rx] = True
                    self.auto_stabilized_torsion = True
                    logger.warning(
                        "Otomatik burulma stabilizasyonu: %d RX DOF sabitlendi "
                        "(modelde hiç RX mesneti yok). Kalan serbest DOF=%d.",
                        free_rx.size, int(np.count_nonzero(~fixed_mask)),
                    )

        self.fixed_dofs: set[int] = {int(d) for d in np.flatnonzero(fixed_mask)}
        self.free_dofs = np.flatnonzero(~fixed_mask).astype(np.intp)

        self._lu_cache = None
        self._reduced_cache: tuple[sparse.csc_matrix, sparse.csc_matrix] | None = None

    # ------------------------------------------------------------------
    # Kurulum yardımcıları
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_fixed(fixed_dofs, nodes) -> set[int]:
        resolved: set[int] = set()
        if fixed_dofs is not None:
            resolved.update(int(d) for d in fixed_dofs if d is not None)
        elif nodes is not None:
            for node in nodes.values():
                dofs = getattr(node, "dof_indices", None)
                r = getattr(node, "restraint", None)
                if not dofs or r is None:
                    continue
                for i, name in enumerate(_DOF_NAMES):
                    if i < len(dofs) and dofs[i] is not None and getattr(r, name, False):
                        resolved.add(int(dofs[i]))
        return resolved

    def _mark_fixed(self, mask: np.ndarray, dofs: set[int]) -> None:
        if not dofs:
            return
        arr = np.fromiter(dofs, dtype=np.intp, count=len(dofs))
        valid = (arr >= 0) & (arr < mask.size)
        if not valid.all():
            logger.warning(
                "Aralık dışı %d sabit DOF yok sayıldı (num_dofs=%d).",
                int((~valid).sum()), mask.size,
            )
        mask[arr[valid]] = True

    def _reduced(self) -> tuple[sparse.csc_matrix, sparse.csc_matrix]:
        """Serbest DOF'lara indirgenmiş (K, M). Bir kez hesaplanır."""
        if self._reduced_cache is None:
            idx = self.free_dofs
            self._reduced_cache = (
                self.K.tocsr()[idx][:, idx].tocsc(),
                self.M.tocsr()[idx][:, idx].tocsc(),
            )
        return self._reduced_cache

    # ------------------------------------------------------------------
    # Statik çözüm
    # ------------------------------------------------------------------

    def _get_lu(self):
        if self._lu_cache is not None:
            return self._lu_cache
        if self.free_dofs.size == 0:
            return None

        K_red, _ = self._reduced()
        diag = np.abs(K_red.diagonal())
        max_diag = float(diag.max())
        min_diag = float(diag.min())
        n_tiny = int(np.count_nonzero(diag < max(1e-12, 1e-10 * max_diag)))

        logger.debug(
            "K_red: shape=%s nnz=%d | sıfıra yakın köşegen=%d | "
            "min|diag|=%.3e max|diag|=%.3e",
            K_red.shape, K_red.nnz, n_tiny, min_diag, max_diag,
        )

        try:
            lu = splu(
                K_red,
                permc_spec="MMD_AT_PLUS_A",
                diag_pivot_thresh=0.1,
                options={"SymmetricMode": True},
            )
        except RuntimeError as exc:
            self._diagnose_mechanisms(K_red)
            raise RuntimeError(
                f"Rijitlik matrisi tekil. Serbest DOF={self.free_dofs.size}, "
                f"sıfır köşegen={n_tiny}, max|diag|={max_diag:.3e}. "
                f"Detay log'da. Orijinal: {exc}"
            ) from exc

        # splu tam sıfır pivotta hata verir; mekanizmada pivot sadece çok küçülür.
        piv = np.abs(lu.U.diagonal())
        if piv.size and piv.max() > 0 and piv.min() <= self.PIVOT_WARN * piv.max():
            logger.warning(
                "K_red neredeyse tekil: min/max LU pivot = %.2e. "
                "Mekanizma/yetersiz mesnet olabilir.",
                piv.min() / piv.max(),
            )
            self._diagnose_mechanisms(K_red)

        self._lu_cache = lu
        return lu

    def _diagnose_mechanisms(self, K_red: sparse.csc_matrix) -> None:
        """Mekanizma yönlerini logla. Pahalıdır; yalnızca sorun varsa çağrılır."""
        n = K_red.shape[0]
        if n > _DENSE_DIAG_LIMIT:
            logger.warning(
                "Mekanizma teşhisi atlandı (serbest DOF=%d > %d).", n, _DENSE_DIAG_LIMIT
            )
            return
        try:
            w, V = eigh(K_red.toarray())  # K simetrik: SVD'den çok daha ucuz
        except Exception as exc:
            logger.warning("Mekanizma teşhisi başarısız: %s", exc)
            return

        logger.warning("K_red özdeğerleri (en küçük 6): %s",
                       np.array2string(w[:6], precision=3))
        w_max = float(np.max(np.abs(w))) if w.size else 0.0
        if w_max <= 0.0:
            return
        mech = np.flatnonzero(np.abs(w) / w_max < 1e-10)
        if mech.size == 0:
            return

        base_to_key = {b: k for k, b in self.dof_map.items()}
        logger.warning("MEKANİZMA tespit edildi: %d yön.", mech.size)
        for m in mech:
            v = V[:, m]
            comps = []
            for t in np.argsort(-np.abs(v))[:3]:
                dof = int(self.free_dofs[t])
                key = base_to_key.get(dof - dof % 6, f"#{dof // 6}")
                comps.append(f"{key}.{_DOF_NAMES[dof % 6]} = {v[t]:+.3f}")
            logger.warning("  mod %d (λ=%.2e): %s", int(m), w[m], ", ".join(comps))

    def static_solve_many(self, F: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """F: (num_dofs, n_rhs). Tüm yük durumlarını tek LU ile çözer."""
        F2 = np.asarray(F, dtype=float)
        if F2.ndim != 2 or F2.shape[0] != self.num_dofs:
            raise ValueError(
                f"F boyutu ({self.num_dofs}, n_rhs) olmalı, gelen {F2.shape}"
            )
        free = self.free_dofs
        U = np.zeros_like(F2)

        if free.size > 0:
            lu = self._get_lu()
            rhs = F2[free]
            u = lu.solve(rhs)
            if not np.all(np.isfinite(u)):
                raise RuntimeError("Statik çözüm sonlu değil (NaN/Inf): sistem tekil olabilir.")
            U[free] = u
            self._check_residual(rhs, u)

        R = self.K @ U - F2
        if free.size > 0:
            R[free] = 0.0
        return U, R

    def static_solve(self, F: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        F_vec = np.asarray(F, dtype=float)
        if F_vec.shape != (self.num_dofs,):
            raise ValueError(f"F boyutu {self.num_dofs} olmalı, gelen {F_vec.shape}")
        U, R = self.static_solve_many(F_vec[:, None])
        return U[:, 0], R[:, 0]

    def _check_residual(self, rhs: np.ndarray, u: np.ndarray) -> None:
        K_red, _ = self._reduced()
        res = np.linalg.norm(K_red @ u - rhs, axis=0)
        ref = np.linalg.norm(rhs, axis=0)
        mask = ref > 0
        if not mask.any():
            return
        rel = float(np.max(res[mask] / ref[mask]))
        if rel > self.RESIDUAL_WARN:
            logger.warning(
                "Statik çözüm bağıl artığı yüksek: %.2e (>%.0e). "
                "Rijitlik matrisi kötü koşullu veya mekanizma içeriyor olabilir.",
                rel, self.RESIDUAL_WARN,
            )

    # ------------------------------------------------------------------
    # Modal çözüm
    # ------------------------------------------------------------------

    def modal_solve(
        self,
        n_modes: int = 10,
        use_condensation: bool = True,
    ) -> ModalResult:
        K_red, M_red = self._reduced()
        n_free = K_red.shape[0]
        if n_free == 0:
            empty = np.zeros(0, dtype=float)
            return ModalResult(
                frequencies=empty,
                periods=empty,
                mode_shapes=np.zeros((0, 0), dtype=float),
                modal_dofs=self.free_dofs,
                modal_mass=empty,
                participation_factor_x=empty,
                participation_factor_y=empty,
                participation_factor_z=empty,
                effective_mass_x=empty,
                effective_mass_y=empty,
                effective_mass_z=empty,
            )

        M_eff = self._build_effective_mass(M_red)
        k_req = min(n_modes + 4, n_free - 1)

        if n_free <= _DENSE_EIG_LIMIT or k_req >= n_free - 1:
            eigenvalues, full_vectors = eigh(K_red.toarray(), M_eff.toarray())
        else:
            # Sabit tohum: aynı modelde çalıştırmalar arası aynı sonuç.
            v0 = np.random.RandomState(0).rand(n_free)
            try:
                eigenvalues, full_vectors = eigsh(
                    K_red, k=k_req, M=M_eff, sigma=0.0, which="LM",
                    tol=1e-7, v0=v0,
                )
            except ArpackNoConvergence as exc:
                if exc.eigenvalues.size == 0:
                    raise
                logger.warning(
                    "ARPACK tam yakınsamadı: %d/%d mod kullanılıyor.",
                    exc.eigenvalues.size, k_req,
                )
                eigenvalues, full_vectors = exc.eigenvalues, exc.eigenvectors

        eigenvalues = np.maximum(np.real(eigenvalues), 0.0)
        full_vectors = np.real(full_vectors)
        order = np.argsort(eigenvalues)
        eigenvalues = eigenvalues[order]
        full_vectors = full_vectors[:, order]

        frequencies = np.sqrt(eigenvalues) / (2.0 * np.pi)
        valid = frequencies > self.EIGEN_TOL

        count = min(n_modes, int(valid.sum()))
        full_vectors = full_vectors[:, valid][:, :count]
        frequencies = frequencies[valid][:count]
        periods = 1.0 / frequencies if count else frequencies.copy()

        participation, eff_mass, modal_mass = self._participation(
            full_vectors, M_red, self.free_dofs,
        )
        total_mass_x, total_mass_y, total_mass_z = self._total_masses(
            M_red, self.free_dofs,
        )

        return ModalResult(
            frequencies=frequencies,
            periods=periods,
            mode_shapes=full_vectors,
            modal_dofs=self.free_dofs,
            modal_mass=modal_mass,
            participation_factor_x=participation[:, 0],
            participation_factor_y=participation[:, 1],
            participation_factor_z=participation[:, 2],
            effective_mass_x=eff_mass[:, 0],
            effective_mass_y=eff_mass[:, 1],
            effective_mass_z=eff_mass[:, 2],
            total_mass_x=total_mass_x,
            total_mass_y=total_mass_y,
            total_mass_z=total_mass_z,
        )

    def _build_effective_mass(self, M: sparse.csc_matrix) -> sparse.csc_matrix:
        """Kütlesiz dönme DOF'larına küçük bir kütle ekleyerek M'yi pozitif tanımlı yapar."""
        m_diag = M.diagonal().astype(float)
        n = m_diag.size
        if n == 0:
            return M.copy()

        dofs = np.asarray(self.free_dofs, dtype=np.intp)
        dof_type = dofs % 6
        node_idx = dofs // 6

        mass_tol = 1e-9 * max(1.0, float(m_diag.max()))
        is_trans = (dof_type < 3) & (m_diag > mass_tol)

        # Düğüm başına en büyük ötelenme kütlesi (UX kısıtlıysa UY/UZ kullanılır).
        node_mass = np.zeros(int(node_idx.max()) + 1, dtype=float)
        np.maximum.at(node_mass, node_idx[is_trans], m_diag[is_trans])
        m_trans = np.where(node_mass[node_idx] > 0.0, node_mass[node_idx], 1000.0)

        needs = (dof_type >= 3) & (m_diag < self.MIN_MASS)
        add_diag = np.zeros(n, dtype=float)
        add_diag[needs] = (
            np.maximum(m_trans[needs] * self.ROT_MASS_SCALE, self.MIN_MASS)
            - m_diag[needs]
        )

        if np.any(add_diag > 0.0):
            return (M + sparse.diags(add_diag, format="csc")).tocsc()
        return M

    def _participation(
        self,
        mode_shapes: np.ndarray,
        M_red: sparse.csc_matrix,
        modal_dofs: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        n_modes = mode_shapes.shape[1]
        if n_modes == 0:
            z = np.zeros((0, 3))
            return z, z, np.zeros(0)

        r = self._direction_vectors(modal_dofs)
        M_phi = M_red @ mode_shapes
        modal_mass = np.einsum("ij,ij->j", mode_shapes, M_phi)
        safe_mass = np.where(modal_mass > 0, modal_mass, 1.0)

        L = mode_shapes.T @ (M_red @ r.T)
        participation = L / safe_mass[:, None]
        eff_mass = (L ** 2) / safe_mass[:, None]

        return participation, eff_mass, modal_mass

    @staticmethod
    def _total_masses(
        M_red: sparse.csc_matrix,
        modal_dofs: np.ndarray,
    ) -> tuple[float, float, float]:
        d = np.asarray(modal_dofs) % 6
        rx = (d == 0).astype(float)
        ry = (d == 1).astype(float)
        rz = (d == 2).astype(float)
        return (
            float(rx @ (M_red @ rx)),
            float(ry @ (M_red @ ry)),
            float(rz @ (M_red @ rz)),
        )

    def _direction_vectors(self, modal_dofs: np.ndarray) -> np.ndarray:
        d = np.asarray(modal_dofs) % 6
        return np.vstack([
            (d == 0).astype(float),
            (d == 1).astype(float),
            (d == 2).astype(float),
        ])