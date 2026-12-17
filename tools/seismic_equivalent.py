# tools/seismic_equivalent.py
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any

from core.units import Dimension, G_M_S2, MEGAGRAM, UnitSystem, convert_value


SITE_CLASS_PARAMS: dict[str, tuple[float, float, float, float]] = {
    "ZA": (0.03, 0.08, 0.8, 0.8),
    "ZB": (0.08, 0.20, 0.9, 0.9),
    "ZC": (0.15, 0.60, 1.0, 1.0),
    "ZD": (0.20, 1.20, 1.2, 1.2),
    "ZE": (0.30, 2.00, 1.4, 1.4),
}

T_L_DEFAULT = 6.0
C_T_DEFAULT = 0.085
ROOF_EXTRA_RATIO = 0.1
BASEMENT_RA = 1.5


@dataclass
class StoryForce:
    name: str
    elevation_m: float
    mass_ton: float
    force_kN: float
    cumulative_kN: float
    is_roof: bool = False


@dataclass
class SeismicOutput:
    """Tek deprem yükü için eşdeğer deprem hesabı sonucu."""

    load_pattern: str
    direction: str
    site_class: str
    ss: float
    s1: float
    r_coeff: float
    d_coeff: float
    i_coeff: float

    T_A: float
    T_B: float
    F_S: float
    F_1: float
    S_DS: float
    S_D1: float

    H_m: float
    T1: float
    S_a_T1: float

    total_mass_ton: float
    total_weight_kN: float
    n_live: float
    self_kg: float
    dead_kg: float
    live_kg: float

    V_t_kN: float
    V_t_over_W: float

    story_forces: list[StoryForce] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "load_pattern": self.load_pattern,
            "direction": self.direction,
            "site_class": self.site_class,
            "ss": self.ss,
            "s1": self.s1,
            "r_coeff": self.r_coeff,
            "d_coeff": self.d_coeff,
            "i_coeff": self.i_coeff,
            "T_A": self.T_A,
            "T_B": self.T_B,
            "F_S": self.F_S,
            "F_1": self.F_1,
            "S_DS": self.S_DS,
            "S_D1": self.S_D1,
            "H_m": self.H_m,
            "T1": self.T1,
            "S_a_T1": self.S_a_T1,
            "total_mass_ton": self.total_mass_ton,
            "total_weight_kN": self.total_weight_kN,
            "n_live": self.n_live,
            "self_kg": self.self_kg,
            "dead_kg": self.dead_kg,
            "live_kg": self.live_kg,
            "V_t_kN": self.V_t_kN,
            "V_t_over_W": self.V_t_over_W,
            "story_forces": [
                {
                    "name": sf.name,
                    "elevation_m": sf.elevation_m,
                    "mass_ton": sf.mass_ton,
                    "force_kN": sf.force_kN,
                    "cumulative_kN": sf.cumulative_kN,
                    "is_roof": sf.is_roof,
                }
                for sf in self.story_forces
            ],
            "warnings": list(self.warnings),
        }

    def summary(self) -> str:
        lines = [
            f"Eşdeğer Deprem Yükü — {self.load_pattern} ({self.direction})",
            f"  Zemin: {self.site_class} | Ss={self.ss:.3f} S1={self.s1:.3f}",
            f"  R={self.r_coeff:.2f} D={self.d_coeff:.2f} I={self.i_coeff:.2f}",
            f"  S_DS={self.S_DS:.3f}g S_D1={self.S_D1:.3f}g",
            f"  H={self.H_m:.2f}m T1={self.T1:.3f}s S_a(T1)={self.S_a_T1:.4f}g",
            f"  Kütle: {self.total_mass_ton:.2f} ton "
            f"(self={self.self_kg / MEGAGRAM:.2f} + dead={self.dead_kg / MEGAGRAM:.2f} "
            f"+ n·live={self.live_kg / MEGAGRAM:.2f}, n={self.n_live:.2f})",
            f"  V_t={self.V_t_kN:.2f} kN | V_t/W={self.V_t_over_W:.4f}",
        ]
        if self.story_forces:
            lines.append("  Kat Kuvvetleri:")
            for sf in self.story_forces:
                roof = " (çatı)" if sf.is_roof else ""
                lines.append(
                    f"    {sf.name:12s} H={sf.elevation_m:6.2f}m "
                    f"m={sf.mass_ton:8.2f}t F={sf.force_kN:8.2f}kN "
                    f"ΣV={sf.cumulative_kN:8.2f}kN{roof}"
                )
        for w in self.warnings:
            lines.append(f"  ⚠ {w}")
        return "\n".join(lines)


class SeismicResult:
    """Jupyter / komut arayüzü — app.current_project ile çalışır."""

    def __init__(
        self,
        app: Any,
        n_live: float = 0.3,
        C_t: float = C_T_DEFAULT,
        T_L: float = T_L_DEFAULT,
    ) -> None:
        self.app = app
        self.n_live = float(n_live)
        self.C_t = float(C_t)
        self.T_L = float(T_L)
        self.results: dict[str, SeismicOutput] = {}
        self.mass: dict[str, Any] = {}

    @property
    def project(self):
        return getattr(self.app, "current_project", None)

    def compute(self) -> dict[str, SeismicOutput]:
        project = self.project
        if project is None:
            self.results = {}
            self.mass = {}
            return {}
        self.mass = compute_building_mass(project, n_live=self.n_live)
        self.results = compute_all_seismic(
            project,
            n_live=self.n_live,
            C_t=self.C_t,
            T_L=self.T_L,
            mass_cache=self.mass,
        )
        return self.results

    def summary(self) -> str:
        if not self.results:
            return "Sonuç yok — önce compute() çağırın."
        return "\n\n".join(res.summary() for res in self.results.values())

    def to_dict(self) -> dict[str, Any]:
        return {name: res.to_dict() for name, res in self.results.items()}

    def get(self, pattern_name: str) -> SeismicOutput | None:
        return self.results.get(pattern_name)

    def __repr__(self) -> str:
        return f"<SeismicResult n_live={self.n_live} results={len(self.results)}>"


def site_class_params(site_class: str) -> tuple[float, float, float, float]:
    return SITE_CLASS_PARAMS.get(site_class, SITE_CLASS_PARAMS["ZC"])


def design_spectrum(
    T: float,
    T_A: float,
    T_B: float,
    S_DS: float,
    S_D1: float,
    T_L: float = T_L_DEFAULT,
) -> float:
    if T <= 0:
        return 0.4 * S_DS
    if T_A > 0 and T <= T_A:
        return (0.4 + 0.6 * T / T_A) * S_DS
    if T <= T_B:
        return S_DS
    if T <= T_L:
        return S_D1 / T
    return S_D1 * T_L / (T ** 2)


def approximate_period(H_m: float, C_t: float = C_T_DEFAULT) -> float:
    if H_m <= 0:
        return 0.0
    return C_t * (H_m ** 0.75)


def base_shear(total_mass_ton: float, S_a_T1: float, i_coeff: float, r_coeff: float) -> float:
    if r_coeff <= 0 or total_mass_ton <= 0:
        return 0.0
    return total_mass_ton * S_a_T1 * i_coeff / r_coeff * G_M_S2


def story_forces_distribution(
    V_t_kN: float,
    story_masses_ton: list[float],
    story_heights_m: list[float],
    story_names: list[str],
    story_is_roof: list[bool],
    roof_extra_ratio: float = ROOF_EXTRA_RATIO,
) -> list[StoryForce]:
    n = len(story_masses_ton)
    if n == 0 or V_t_kN <= 0:
        return []
    sum_mH = sum(m * h for m, h in zip(story_masses_ton, story_heights_m))
    if sum_mH <= 0:
        return []

    V_base = V_t_kN * (1.0 - roof_extra_ratio)
    V_roof = V_t_kN * roof_extra_ratio

    # Yalnızca tek bir tepe noktasına (işaretli ilk çatı veya en üst kat) ΔF_N ekle
    roof_idx = next((i for i, flag in enumerate(story_is_roof) if flag), n - 1)

    forces: list[StoryForce] = []
    cumulative = 0.0
    for i in range(n):
        F_i = V_base * (story_masses_ton[i] * story_heights_m[i]) / sum_mH
        is_roof = i == roof_idx
        if is_roof:
            F_i += V_roof
        cumulative += F_i
        forces.append(
            StoryForce(
                name=story_names[i],
                elevation_m=story_heights_m[i],
                mass_ton=story_masses_ton[i],
                force_kN=F_i,
                cumulative_kN=cumulative,
                is_roof=is_roof,
            )
        )
    return forces


def _length_to_m(project: Any) -> float:
    try:
        us = project.unit_system
        if not isinstance(us, UnitSystem):
            us = UnitSystem.from_sap(us)
        return float(convert_value(Dimension.LENGTH, 1.0, us, UnitSystem.KN_M))
    except Exception:
        return 1e-3


def _distribute_node_masses(
    project: Any,
    node_masses_kg: dict[Any, float],
    stories: list[Any],
) -> dict[str, float]:
    """Düğüm kütlelerini ikili arama (O(N log S)) ile katlara dağıtır."""
    story_masses = {s.name: 0.0 for s in stories}
    if not stories or not node_masses_kg:
        return story_masses

    nodes = project.math_model.nodes
    sorted_stories = sorted(stories, key=lambda s: s.elevation)
    elevations = [float(s.elevation) for s in sorted_stories]
    n_stories = len(sorted_stories)

    for node_key, mass_kg in node_masses_kg.items():
        if mass_kg == 0.0:
            continue
        node = nodes.get(node_key)
        if node is None:
            continue
        z = float(getattr(node, "z", 0.0))

        # z değerine karşılık gelen katı ikili arama ile bul
        idx = bisect_right(elevations, z + 1e-6) - 1
        if 0 <= idx < n_stories:
            s = sorted_stories[idx]
            if s.bottom_elevation - 1e-6 <= z <= s.elevation + 1e-6:
                story_masses[s.name] += mass_kg
                continue
        if idx + 1 < n_stories:
            s_next = sorted_stories[idx + 1]
            if s_next.bottom_elevation - 1e-6 <= z <= s_next.elevation + 1e-6:
                story_masses[s_next.name] += mass_kg
                continue

        # Aralık dışındaysa en yakın kata ata
        nearest = min(sorted_stories, key=lambda s: abs(z - s.elevation))
        story_masses[nearest.name] += mass_kg

    return story_masses


def _get_story_masses(
    project: Any,
    all_stories: list[Any],
    mass_cache: dict[str, Any],
) -> dict[str, float]:
    """Önbellekte yoksa kat kütle dağılımını bir kez hesaplar."""
    cached = mass_cache.get("_story_masses_kg")
    if cached is None:
        cached = _distribute_node_masses(
            project,
            mass_cache.get("node_masses", {}),
            all_stories,
        )
        mass_cache["_story_masses_kg"] = cached
    return cached


def _story_payload_for(
    target_stories: list[Any],
    all_story_masses: dict[str, float],
    to_m: float,
    base_elevation: float = 0.0,
) -> dict[str, Any]:
    return {
        "names": [s.name for s in target_stories],
        "masses_ton": [all_story_masses.get(s.name, 0.0) / MEGAGRAM for s in target_stories],
        "heights_m": [(s.elevation - base_elevation) * to_m for s in target_stories],
        "is_roof": [bool(getattr(s, "is_roof", False)) for s in target_stories],
    }


def _split_stories(project: Any) -> tuple[list[Any], list[Any]]:
    from domain.story import SEISMIC_ROLE_BASEMENT

    ordered = project.ordered_stories()
    superstructure = [s for s in ordered if s.seismic_role != SEISMIC_ROLE_BASEMENT]
    basement = [s for s in ordered if s.seismic_role == SEISMIC_ROLE_BASEMENT]
    return superstructure, basement


def compute_building_mass(project: Any, n_live: float = 0.3) -> dict[str, Any]:
    from analysis.mass_assembly import build_mass

    asm = build_mass(project.math_model, project, n_live=n_live, validate=False)
    return {
        "total_ton": asm.total_ton,
        "total_kg": asm.total_kg,
        "self_kg": asm.total_self_kg,
        "dead_kg": asm.total_dead_kg,
        "live_kg": asm.total_live_kg,
        "n_live": asm.n_live,
        "node_masses": asm.node_masses,
        "warnings": list(asm.warnings),
    }


def _compute_single_stage(
    eq_params: Any,
    mass_cache: dict[str, Any],
    target_stories: list[Any],
    all_story_masses: dict[str, float],
    to_m: float,
    n_live: float,
    C_t: float,
    T_L: float,
    *,
    relative_to_base: bool = False,
) -> SeismicOutput:
    warnings: list[str] = []
    total_mass_ton = float(mass_cache["total_ton"])
    total_weight_kN = total_mass_ton * G_M_S2
    if total_mass_ton <= 0:
        warnings.append("Bina kütlesi sıfır veya negatif.")

    if target_stories:
        H_top = max(s.elevation for s in target_stories)
        H_bottom = min(s.bottom_elevation for s in target_stories)
        H_m = (H_top - H_bottom) * to_m
    else:
        H_bottom = 0.0
        H_m = 0.0

    if H_m <= 0:
        warnings.append("Bina yüksekliği sıfır.")

    site_class = str(getattr(eq_params, "site_class", "ZC"))
    T_A, T_B, F_S, F_1 = site_class_params(site_class)
    S_DS = float(eq_params.ss) * F_S
    S_D1 = float(eq_params.s1) * F_1

    T1 = approximate_period(H_m, C_t=C_t)
    S_a_T1 = design_spectrum(T1, T_A, T_B, S_DS, S_D1, T_L=T_L)
    V_t = base_shear(
        total_mass_ton,
        S_a_T1,
        float(eq_params.i_coeff),
        float(eq_params.r_coeff),
    )
    V_t_over_W = V_t / total_weight_kN if total_weight_kN > 0 else 0.0

    base_elev = H_bottom if relative_to_base else 0.0
    sm = _story_payload_for(target_stories, all_story_masses, to_m, base_elevation=base_elev)
    story_forces = story_forces_distribution(
        V_t,
        sm["masses_ton"],
        sm["heights_m"],
        sm["names"],
        sm["is_roof"],
    )
    if not story_forces and V_t > 0:
        warnings.append("Kat tanımı yok — kat kuvvetleri hesaplanamadı.")

    return SeismicOutput(
        load_pattern=str(getattr(eq_params, "load_pattern", "")),
        direction=str(getattr(eq_params, "direction", "")),
        site_class=site_class,
        ss=float(eq_params.ss),
        s1=float(eq_params.s1),
        r_coeff=float(eq_params.r_coeff),
        d_coeff=float(eq_params.d_coeff),
        i_coeff=float(eq_params.i_coeff),
        T_A=T_A,
        T_B=T_B,
        F_S=F_S,
        F_1=F_1,
        S_DS=S_DS,
        S_D1=S_D1,
        H_m=H_m,
        T1=T1,
        S_a_T1=S_a_T1,
        total_mass_ton=total_mass_ton,
        total_weight_kN=total_weight_kN,
        n_live=float(n_live),
        self_kg=float(mass_cache["self_kg"]),
        dead_kg=float(mass_cache["dead_kg"]),
        live_kg=float(mass_cache["live_kg"]),
        V_t_kN=V_t,
        V_t_over_W=V_t_over_W,
        story_forces=story_forces,
        warnings=warnings,
    )


def _compute_basement_stage(
    eq_params: Any,
    basement_stories: list[Any],
    all_story_masses: dict[str, float],
    to_m: float,
    n_live: float,
) -> SeismicOutput:
    warnings = ["Bodrum kat: S(T)=1, R_a=1.5 (TBDY 2018 4.8.5 / 6.7.2.4b)"]
    i_coeff = float(eq_params.i_coeff)
    site_class = str(getattr(eq_params, "site_class", "ZC"))

    basement_mass_kg = sum(
        all_story_masses.get(s.name, 0.0) for s in basement_stories
    )
    basement_mass_ton = basement_mass_kg / MEGAGRAM
    basement_weight_kN = basement_mass_ton * G_M_S2

    S_a = 1.0
    V_bk = basement_mass_ton * S_a * i_coeff / BASEMENT_RA * G_M_S2

    forces: list[StoryForce] = []
    cumulative = 0.0
    for s in basement_stories:
        m_ton = all_story_masses.get(s.name, 0.0) / MEGAGRAM
        F_i = V_bk * (m_ton / basement_mass_ton) if basement_mass_ton > 0 else 0.0
        cumulative += F_i
        forces.append(
            StoryForce(
                name=s.name,
                elevation_m=s.elevation * to_m,
                mass_ton=m_ton,
                force_kN=F_i,
                cumulative_kN=cumulative,
                is_roof=False,
            )
        )

    return SeismicOutput(
        load_pattern=str(getattr(eq_params, "load_pattern", "")),
        direction=str(getattr(eq_params, "direction", "")),
        site_class=site_class,
        ss=float(eq_params.ss),
        s1=float(eq_params.s1),
        r_coeff=float(eq_params.r_coeff),
        d_coeff=float(eq_params.d_coeff),
        i_coeff=i_coeff,
        T_A=0.0,
        T_B=0.0,
        F_S=0.0,
        F_1=0.0,
        S_DS=0.0,
        S_D1=0.0,
        H_m=0.0,
        T1=0.0,
        S_a_T1=S_a,
        total_mass_ton=basement_mass_ton,
        total_weight_kN=basement_weight_kN,
        n_live=float(n_live),
        self_kg=0.0,
        dead_kg=0.0,
        live_kg=0.0,
        V_t_kN=V_bk,
        V_t_over_W=V_bk / basement_weight_kN if basement_weight_kN > 0 else 0.0,
        story_forces=forces,
        warnings=warnings,
    )


def compute_equivalent_seismic(
    project: Any,
    eq_params: Any,
    n_live: float = 0.3,
    *,
    mass_cache: dict[str, Any] | None = None,
    C_t: float = C_T_DEFAULT,
    T_L: float = T_L_DEFAULT,
) -> SeismicOutput:
    if mass_cache is None:
        mass_cache = compute_building_mass(project, n_live=n_live)

    to_m = _length_to_m(project)
    all_stories = project.ordered_stories()
    all_story_masses = _get_story_masses(project, all_stories, mass_cache)
    superstructure, basement = _split_stories(project)

    rigid_attr = getattr(project, "has_rigid_basement", False)
    has_rigid_basement = bool(rigid_attr() if callable(rigid_attr) else rigid_attr)

    if has_rigid_basement and basement and superstructure:
        upper_mass_kg = sum(all_story_masses.get(s.name, 0.0) for s in superstructure)
        total_kg = float(mass_cache.get("total_kg", 0.0))
        ratio = (upper_mass_kg / total_kg) if total_kg > 0 else 0.0

        upper_mass_cache = {
            **mass_cache,
            "total_ton": upper_mass_kg / MEGAGRAM,
            "total_kg": upper_mass_kg,
            "self_kg": float(mass_cache["self_kg"]) * ratio,
            "dead_kg": float(mass_cache["dead_kg"]) * ratio,
            "live_kg": float(mass_cache["live_kg"]) * ratio,
        }
        upper_result = _compute_single_stage(
            eq_params,
            upper_mass_cache,
            superstructure,
            all_story_masses,
            to_m,
            n_live,
            C_t,
            T_L,
            relative_to_base=True,
        )
        basement_result = _compute_basement_stage(
            eq_params,
            basement,
            all_story_masses,
            to_m,
            n_live,
        )

        # Kümülatif kesme kuvvetlerini tek bir sıra halinde yeniden hesapla
        combined_forces: list[StoryForce] = []
        running_v = 0.0
        for sf in basement_result.story_forces + upper_result.story_forces:
            running_v += sf.force_kN
            combined_forces.append(
                StoryForce(
                    name=sf.name,
                    elevation_m=sf.elevation_m,
                    mass_ton=sf.mass_ton,
                    force_kN=sf.force_kN,
                    cumulative_kN=running_v,
                    is_roof=sf.is_roof,
                )
            )

        total_mass_ton = upper_result.total_mass_ton + basement_result.total_mass_ton
        total_weight_kN = upper_result.total_weight_kN + basement_result.total_weight_kN
        total_v_t = upper_result.V_t_kN + basement_result.V_t_kN

        combined_warnings = upper_result.warnings + basement_result.warnings
        combined_warnings.append("Rijit bodrum: iki aşamalı hesap (TBDY 2018 4.8.5)")

        return SeismicOutput(
            load_pattern=upper_result.load_pattern,
            direction=upper_result.direction,
            site_class=upper_result.site_class,
            ss=upper_result.ss,
            s1=upper_result.s1,
            r_coeff=upper_result.r_coeff,
            d_coeff=upper_result.d_coeff,
            i_coeff=upper_result.i_coeff,
            T_A=upper_result.T_A,
            T_B=upper_result.T_B,
            F_S=upper_result.F_S,
            F_1=upper_result.F_1,
            S_DS=upper_result.S_DS,
            S_D1=upper_result.S_D1,
            H_m=upper_result.H_m,
            T1=upper_result.T1,
            S_a_T1=upper_result.S_a_T1,
            total_mass_ton=total_mass_ton,
            total_weight_kN=total_weight_kN,
            n_live=float(n_live),
            self_kg=float(mass_cache["self_kg"]),
            dead_kg=float(mass_cache["dead_kg"]),
            live_kg=float(mass_cache["live_kg"]),
            V_t_kN=total_v_t,
            V_t_over_W=total_v_t / total_weight_kN if total_weight_kN > 0 else 0.0,
            story_forces=combined_forces,
            warnings=combined_warnings,
        )

    return _compute_single_stage(
        eq_params,
        mass_cache,
        all_stories,
        all_story_masses,
        to_m,
        n_live,
        C_t,
        T_L,
        relative_to_base=False,
    )


def compute_all_seismic(
    project: Any,
    n_live: float = 0.3,
    *,
    mass_cache: dict[str, Any] | None = None,
    C_t: float = C_T_DEFAULT,
    T_L: float = T_L_DEFAULT,
) -> dict[str, SeismicOutput]:
    eq_map = getattr(project.loads, "auto_seismic", {}) or {}
    if not eq_map:
        return {}
    if mass_cache is None:
        mass_cache = compute_building_mass(project, n_live=n_live)
    return {
        name: compute_equivalent_seismic(
            project,
            eq,
            n_live=n_live,
            mass_cache=mass_cache,
            C_t=C_t,
            T_L=T_L,
        )
        for name, eq in eq_map.items()
    }