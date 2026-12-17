# domain/definition.py
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Iterator

from pyglm import glm
import numpy as np

from core.units import DENSITY_STEEL, Dimension, UnitSystem
from data.enums import (
    DistType, LinkPropType, LoadDirection, MatType, PropAreaType,
    SectionCutDefinedBy, SectionCutResultType, SectionType,
    SpectrumSourceType, ConstraintType,
)
from data.seismic import get_tsc2018_site_coefficients
from domain.serializable import encode_value

@dataclass
class Material:
    name: str = "DEFAULT"
    mat_type: MatType = MatType.STEEL
    color: tuple[float, float, float] = (0.8, 0.8, 0.8)
    grade: str = ""
    sym_type: str = "Isotropic"
    temp_depend: bool = False
    design_type: str = ""
    notes: str = ""

    E1: float = 2.1e5
    E2: float = 2.1e5
    E3: float = 2.1e5
    G12: float = 8.1e4
    G13: float = 8.1e4
    G23: float = 8.1e4
    nu12: float = 0.3
    nu13: float = 0.3
    nu23: float = 0.3
    density: float = DENSITY_STEEL   # ton/mm³ (SAP2000 uyumlu)

    fy: float = 235.0
    fu: float = 360.0
    eff_fy: float = 0.0
    eff_fu: float = 0.0
    ss_curve_opt: str = "Simple"
    ss_hys_type: str = "Kinematic"
    s_hard: float = 0.0
    s_max: float = 0.0
    s_rup: float = 0.0
    final_slope: float = -0.1
    coup_mod_type: str = "Von Mises"

    fc: float = 0.0
    efc: float = 0.0
    ltwt_conc: bool = False
    sfc: float = 0.0
    s_cap: float = 0.0
    f_angle: float = 0.0
    d_angle: float = 0.0

    rebar_fy: float = 0.0
    rebar_fys: float = 0.0
    ltwt_fact: float = 1.0

    rebar_ss_curve_opt: str = "Simple"
    rebar_ss_hys_type: str = "Kinematic"
    rebar_s_hard: float = 0.0
    rebar_s_cap: float = 0.0
    rebar_use_ct_def: bool = False

    tendon_ss_curve_opt: str = ""
    tendon_ss_hys_type: str = "Kinematic"

    modal_ratio: float = 0.0
    vis_mass: float = 0.0
    vis_stiff: float = 0.0
    hys_mass: float = 0.0
    hys_stiff: float = 0.0

    io_tens: float = 0.0
    ls_tens: float = 0.0
    cp_tens: float = 0.0
    io_comp: float = 0.0
    ls_comp: float = 0.0
    cp_comp: float = 0.0
    ignore_tens: bool = False

    yield_stress: float = 0.0
    lin_iso_hard: bool = False
    lin_kin_hard: bool = False
    nl_iso_sa_hard: bool = False

    __unit_schema__ = {
        "E1": Dimension.STRESS, "E2": Dimension.STRESS, "E3": Dimension.STRESS,
        "G12": Dimension.STRESS, "G13": Dimension.STRESS, "G23": Dimension.STRESS,
        "density": Dimension.MASS_DENSITY,
        "fy": Dimension.STRESS, "fu": Dimension.STRESS,
        "eff_fy": Dimension.STRESS, "eff_fu": Dimension.STRESS,
        "s_hard": Dimension.STRESS, "s_max": Dimension.STRESS, "s_rup": Dimension.STRESS,
        "fc": Dimension.STRESS, "efc": Dimension.STRESS,
        "sfc": Dimension.STRESS, "s_cap": Dimension.STRESS,
        "rebar_fy": Dimension.STRESS, "rebar_fys": Dimension.STRESS,
        "rebar_s_hard": Dimension.STRESS, "rebar_s_cap": Dimension.STRESS,
        "yield_stress": Dimension.STRESS,
    }

    @property
    def E(self) -> float: return self.E1

    @property
    def G(self) -> float: return self.G12

    @property
    def nu(self) -> float: return self.nu12

    def is_concrete(self) -> bool: return self.mat_type == MatType.CONCRETE

    def is_steel(self) -> bool: return self.mat_type == MatType.STEEL


DEFAULT_MATERIAL = Material(
    name="DEFAULT_STEEL", mat_type=MatType.STEEL,
    E1=2.1e5, G12=8.1e4, nu12=0.3, density=DENSITY_STEEL,
)

DEFAULT_CONCRETE_MATERIAL = Material(
    name="C30/37",
    mat_type=MatType.CONCRETE,
    color=(0.65, 0.72, 0.78),
    grade="C30/37",
    E1=33000.0,
    E2=33000.0,
    E3=33000.0,
    G12=13750.0,
    G13=13750.0,
    G23=13750.0,
    nu12=0.2,
    nu13=0.2,
    nu23=0.2,
    density=2.5485e-9,
    fc=30.0,
    efc=30.0,
)


def create_default_frame_section(material: Material = DEFAULT_CONCRETE_MATERIAL) -> Section:
    b, h = 300.0, 500.0
    area = b * h
    i33 = b * (h ** 3) / 12.0
    i22 = h * (b ** 3) / 12.0
    j = 0.196 * (min(b, h) ** 3) * max(b, h)
    return Section(
        name="B300x500",
        material=material,
        profile_type=SectionType.RECT,
        profile_params={
            "h": h,
            "b": b,
            "Area": area,
            "I33": i33,
            "I22": i22,
            "J": j,
            "AS2": (5.0 / 6.0) * area,
            "AS3": (5.0 / 6.0) * area,
        },
        color=(0.35, 0.65, 0.90),
    )


def create_default_area_section(material: Material = DEFAULT_CONCRETE_MATERIAL) -> AreaSection:
    return AreaSection(
        name="SLAB150",
        prop_type=PropAreaType.Shell,
        area_type="Shell-Thin",
        material=material,
        thickness=150.0,
        bend_thick=150.0,
        color=(0.45, 0.80, 0.75),
    )


def create_default_link_prop() -> LinkPropLinear:
    return LinkPropLinear(
        name="LINK1",
        prop_type=LinkPropType.LINEAR,
    )


@dataclass
class Section:
    name: str = ""
    material: Material | None = None
    profile_type: SectionType = SectionType.RECT
    profile_params: dict[str, float] = field(default_factory=dict)
    color: tuple[float, float, float] = (0.8, 0.8, 0.8)
    catalog_props: dict[str, float] = field(default_factory=dict)
    catalog_source: str = ""
    sd_section: "SDSection | None" = None
    cg_offset3: float = 0.0
    cg_offset2: float = 0.0
    ecc_v2: float = 0.0
    ecc_v3: float = 0.0
    from_file: bool = False
    notes: str = ""
    rebar_column: dict[str, Any] = field(default_factory=dict)
    rebar_beam: dict[str, Any] = field(default_factory=dict)
    time_dependent: dict[str, Any] = field(default_factory=dict)

    __unit_schema__ = {
        "profile_params.Area": Dimension.AREA,
        "profile_params.I33": Dimension.I4,
        "profile_params.I22": Dimension.I4,
        "profile_params.I23": Dimension.I4,
        "profile_params.J": Dimension.I4,
        "profile_params.AS2": Dimension.AREA,
        "profile_params.AS3": Dimension.AREA,
        "profile_params.S33Top": Dimension.I3,
        "profile_params.S33Bot": Dimension.I3,
        "profile_params.S22Left": Dimension.I3,
        "profile_params.S22Right": Dimension.I3,
        "profile_params.Z33": Dimension.I3,
        "profile_params.Z22": Dimension.I3,
        "profile_params.R33": Dimension.LENGTH,
        "profile_params.R22": Dimension.LENGTH,
        "profile_params.Cw": Dimension.I6,
        "profile_params.h": Dimension.LENGTH,
        "profile_params.b": Dimension.LENGTH,
        "profile_params.tw": Dimension.LENGTH,
        "profile_params.tf": Dimension.LENGTH,
        "profile_params.t": Dimension.LENGTH,
        "profile_params.r": Dimension.LENGTH,
        "profile_params.ro": Dimension.LENGTH,
        "profile_params.ri": Dimension.LENGTH,
        "cg_offset3": Dimension.LENGTH,
        "cg_offset2": Dimension.LENGTH,
        "ecc_v2": Dimension.LENGTH,
        "ecc_v3": Dimension.LENGTH,
    }

    def __post_init__(self):
        if self.material is None:
            self.material = DEFAULT_MATERIAL

    def is_concrete(self) -> bool:
        return bool(self.rebar_column or self.rebar_beam)

    def to_dict(self) -> dict[str, Any]:
        data = {"__type__": "Section"}
        for f in fields(self):
            if f.name == "material":
                data["material_name"] = self.material.name if self.material is not None else ""
            else:
                data[f.name] = encode_value(getattr(self, f.name))
        return data

@dataclass
class AreaSection:
    name: str = ""
    prop_type: PropAreaType = PropAreaType.Shell
    area_type: str = "Shell-Thin"
    material: Material | None = None
    mat_angle: float = 0.0
    thickness: float = 0.0
    bend_thick: float | None = None
    drill_dof: bool = False
    color: tuple[float, float, float] = (0.8, 0.8, 0.8)
    membrane_f11: float = 1.0
    membrane_f22: float = 1.0
    membrane_f12: float = 1.0
    bending_m11: float = 1.0
    bending_m22: float = 1.0
    bending_m12: float = 1.0
    shear_v13: float = 1.0
    shear_v23: float = 1.0
    mass: float = 1.0
    weight: float = 1.0
    rebar_mat: str = ""
    rebar_opt: str = "Default"
    type_size: str = "Auto"
    auto_sf_size: float = 1.0
    params: dict = field(default_factory=dict)

    __unit_schema__ = {
        "thickness": Dimension.LENGTH,
        "bend_thick": Dimension.LENGTH,
    }
    def __post_init__(self):
        if self.material is None:
            self.material = DEFAULT_CONCRETE_MATERIAL

    @property
    def effective_bend_thick(self) -> float:
        return self.bend_thick if self.bend_thick is not None else self.thickness

    def to_dict(self) -> dict[str, Any]:
        data = {"__type__": "AreaSection"}
        for f in fields(self):
            if f.name == "material":
                data["material_name"] = self.material.name if self.material is not None else ""
            else:
                data[f.name] = encode_value(getattr(self, f.name))
        return data

@dataclass
class LinkProp:
    name: str = "LINK1"
    prop_type: LinkPropType = LinkPropType.LINEAR


@dataclass
class LinkPropLinear(LinkProp):
    DOF: dict[str, bool] = field(default_factory=lambda: {
        "U1": True, "U2": True, "U3": True, "R1": True, "R2": True, "R3": True,
    })
    Fixed: dict[str, bool] = field(default_factory=dict)
    Ke: dict[str, float] = field(default_factory=lambda: {k: 0.0 for k in ("U1", "U2", "U3", "R1", "R2", "R3")})
    Ce: dict[str, float] = field(default_factory=lambda: {k: 0.0 for k in ("U1", "U2", "U3", "R1", "R2", "R3")})

    __unit_schema__ = {
        "Ke.U1": Dimension.FORCE, "Ke.U2": Dimension.FORCE, "Ke.U3": Dimension.FORCE,
        "Ke.R1": Dimension.MOMENT, "Ke.R2": Dimension.MOMENT, "Ke.R3": Dimension.MOMENT,
    }


@dataclass
class Restraint:
    ux: bool = False
    uy: bool = False
    uz: bool = False
    rx: bool = False
    ry: bool = False
    rz: bool = False

    DOF_ORDER = ("ux", "uy", "uz", "rx", "ry", "rz")

    @classmethod
    def from_list(cls, values): return cls(*values)

    def is_free(self): return not any(self.as_list())

    def is_fully_fixed(self): return all(self.as_list())

    def fixed_dofs(self): return [n for n in self.DOF_ORDER if getattr(self, n)]

    def free_dofs(self): return [n for n in self.DOF_ORDER if not getattr(self, n)]

    def as_list(self): return [getattr(self, d) for d in self.DOF_ORDER]

    def as_dict(self): return {d: getattr(self, d) for d in self.DOF_ORDER}

    def as_int_mask(self):
        return sum(1 << i for i, d in enumerate(self.DOF_ORDER) if getattr(self, d))

@dataclass
class Spring:
    u1: float = 0.0
    u2: float = 0.0
    u3: float = 0.0
    r1: float = 0.0
    r2: float = 0.0
    r3: float = 0.0

    DOF_ORDER = ("u1", "u2", "u3", "r1", "r2", "r3")
    __unit_schema__ = {
        "u1": Dimension.FORCE, "u2": Dimension.FORCE, "u3": Dimension.FORCE,
        "r1": Dimension.MOMENT, "r2": Dimension.MOMENT, "r3": Dimension.MOMENT,
    }
    def is_zero(self) -> bool:
        return all(abs(getattr(self, d)) <= 1e-12 for d in self.DOF_ORDER)

    def as_list(self) -> list[float]:
        return [getattr(self, d) for d in self.DOF_ORDER]

    def as_dict(self) -> dict[str, float]:
        return {d: getattr(self, d) for d in self.DOF_ORDER}

@dataclass
class Mass:
    m1: float = 0.0
    m2: float = 0.0
    m3: float = 0.0
    i1: float = 0.0
    i2: float = 0.0
    i3: float = 0.0

    DOF_ORDER = ("m1", "m2", "m3", "i1", "i2", "i3")
    __unit_schema__ = {
        "m1": Dimension.MASS, "m2": Dimension.MASS, "m3": Dimension.MASS,
        "i1": Dimension.MASS_INERTIA, "i2": Dimension.MASS_INERTIA, "i3": Dimension.MASS_INERTIA,
    }
    def is_zero(self) -> bool:
        return all(abs(getattr(self, d)) <= 1e-12 for d in self.DOF_ORDER)

    def as_list(self) -> list[float]:
        return [getattr(self, d) for d in self.DOF_ORDER]

    def as_dict(self) -> dict[str, float]:
        return {d: getattr(self, d) for d in self.DOF_ORDER}


@dataclass
class NodalMass:
    m1: float = 0.0
    m2: float = 0.0
    m3: float = 0.0
    i1: float = 0.0
    i2: float = 0.0
    i3: float = 0.0

    DOF_ORDER = ("m1", "m2", "m3", "i1", "i2", "i3")
    __unit_schema__ = {
        "m1": Dimension.MASS, "m2": Dimension.MASS, "m3": Dimension.MASS,
        "i1": Dimension.MASS_INERTIA, "i2": Dimension.MASS_INERTIA, "i3": Dimension.MASS_INERTIA,
    }
    def is_zero(self) -> bool:
        return all(abs(getattr(self, d)) <= 1e-12 for d in self.DOF_ORDER)

    def as_list(self) -> list[float]:
        return [getattr(self, d) for d in self.DOF_ORDER]

    def as_dict(self) -> dict[str, float]:
        return {d: getattr(self, d) for d in self.DOF_ORDER}

@dataclass
class SnowConfig:
    slope: float = 15.0
    snow_region: int = 2
    altitude: float = 50.0
    sk: float = 0.75
    Ce: float = 1.0
    Ct: float = 1.0
    shape_coefficient: float = 0.8

    @property
    def exposure_coefficient(self) -> float:
        return self.Ce

    @exposure_coefficient.setter
    def exposure_coefficient(self, val: float):
        self.Ce = val

    @property
    def thermal_coefficient(self) -> float:
        return self.Ct

    @thermal_coefficient.setter
    def thermal_coefficient(self, val: float):
        self.Ct = val

    __unit_schema__ = {
        "altitude": Dimension.LENGTH,
        "sk": Dimension.AREA_LOAD,
    }


@dataclass
class SeismicConfig:
    R: float = 2.5
    D: float = 2.5
    I: float = 1.2
    kappa: float = 0.5
    Hn: float = 10.1
    gamma_E: float = 0.9
    n: float = 0.30
    e: str = "±0.05"
    ee: str = "Dbi= (η_bi/1.2)², Ek dış merkezlik= %5 + Dbi"
    zemin_sinifi: str = "ZC"
    limit_raw: float = 0.008
    load_cases: list[str] = field(default_factory=lambda: ["EQX", "EQY", "QUAKEX", "QUAKEY"])
    drift_combo_names: list[str] = field(default_factory=lambda: ["EXP", "EXM", "EYP", "EYM"])
    has_irregularity: bool = True
    dd2: dict[str, float] = field(default_factory=lambda: {
        "Ss": 0.329, "S1": 0.128, "PGA": 0.143, "PGV": 10.653,
        "Fs": 1.300, "F1": 1.500, "Sds": 0.428, "Sd1": 0.192,
    })
    dd3: dict[str, float] = field(default_factory=lambda: {
        "Ss": 0.130, "S1": 0.054, "PGA": 0.058, "PGV": 4.540,
        "Fs": 1.300, "F1": 1.500, "Sds": 0.169, "Sd1": 0.081,
    })
    
    # Geriye dönük uyumluluk property'leri
    @property
    def ss(self) -> float: return self.dd2.get("Ss", 0.0)
    @property
    def s1(self) -> float: return self.dd2.get("S1", 0.0)
    @property
    def soil_class(self) -> str: return self.zemin_sinifi
    @property
    def importance_factor(self) -> float: return self.I
    @property
    def behavior_factor(self) -> float: return self.R
    @property
    def overstrength_factor(self) -> float: return self.D


@dataclass
class GeneralProjectInfo:
    company_name: str = ""
    client_name: str = ""
    project_name: str = "Test Yapısı"
    project_number: str = ""
    model_name: str = ""
    model_description: str = ""
    revision_number: str = "R0"
    frame_type: str = ""
    engineer: str = "Engineer"
    checker: str = ""
    supervisor: str = ""
    issue_code: str = ""
    design_code: str = ""


@dataclass
class SiteInformation:
    live_load_factor: float = 0.3
    cadastral_info: str = "102 / 14"
    date: str = ""
    soil_class: str = "ZD"
    subgrade_modulus_kn_m3: float = 15000.0
    extra_items: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProjectInfo:
    name: str = "Untitled"
    description: str = ""
    author: str = ""

@dataclass
class WindConfig:
    v_b0: float = 28.0
    terrain: str = "Kategori III"
    rho: float = 1.25
    ct: float = 1.0
    kI: float = 1.0
    z0: float = 0.0
    z1: float = 5.27
    z2: float = 6.92
    cpi_positive: float = 0.2
    cpi_negative: float = -0.3

    @property
    def vb0(self) -> float:
        return self.v_b0

    @vb0.setter
    def vb0(self, val: float):
        self.v_b0 = val

    @property
    def terrain_category(self) -> str:
        return self.terrain

    @terrain_category.setter
    def terrain_category(self, val: str):
        self.terrain = val

    __unit_schema__ = {
        "z0": Dimension.LENGTH,
        "z1": Dimension.LENGTH,
        "z2": Dimension.LENGTH,
    }

@dataclass
class WindDirectionResult:
    w_dir: tuple[float, float, float] = (0.0, 0.0, 0.0)
    q_p: float = 0.0
    q_b: float = 0.0
    z_ref: float = 0.0
    e: float = 0.0
    geometry: dict[str, Any] = field(default_factory=dict)
    zones_data: list[dict[str, Any]] = field(default_factory=list)

@dataclass
class WindResult:
    direction: tuple[float, float, float] = (0.0, 0.0, 0.0)
    q_p: float = 0.0
    q_b: float = 0.0
    z_ref: float = 0.0
    e: float = 0.0
    zones_cpe10: list[dict] = field(default_factory=list)
    zones_cpe1: list[dict] = field(default_factory=list)
    unit_system: UnitSystem = UnitSystem.KN_M

    __unit_schema__ = {
        "q_p": Dimension.AREA_LOAD,
        "q_b": Dimension.AREA_LOAD,
        "z_ref": Dimension.LENGTH,
        "e": Dimension.LENGTH,
    }

@dataclass
class WindZone:
    label: str = ""
    surface: str = ""
    table_type: str = ""
    table_type_dir: str = ""
    pitch: float = 0.0
    coords: list[list[float]] = field(default_factory=list)
    cpe10: tuple[float, float] = (0.0, 0.0)
    cpe1: tuple[float, float] = (0.0, 0.0)

    __unit_schema__ = {"coords": Dimension.LENGTH}

@dataclass
class WindZoneSpec:
    zone_id: str                             # "F", "G", "H", "I", "J"
    polygon_points: list[tuple[float, float]] = field(default_factory=list)
    cpe_10: float = 0.0
    cpe_1: float | None = None
    area_m2: float = 0.0


@dataclass
class WindLoadSpec:
    polygon_id: int
    direction_key: str                       # "01", "02", "X+", "Y-"
    qp: float = 0.0                          # Tepe hız basıncı
    cpe_kind: str = "cpe10"                  # "cpe10" | "cpe1"
    cpi_values: tuple[float, ...] = (0.2, -0.3)
    zones: list[WindZoneSpec] = field(default_factory=list)
    unit_system: UnitSystem = UnitSystem.KN_M

    __unit_schema__ = {"qp": Dimension.AREA_LOAD}

    def net_pressure(self, zone: WindZoneSpec, cpi: float) -> float:
        cpe = (
            zone.cpe_1
            if (self.cpe_kind == "cpe1" and zone.cpe_1 is not None)
            else zone.cpe_10
        )
        return self.qp * (cpe - cpi)


@dataclass
class SnowLoadSpec:
    polygon_id: int
    pattern_name: str = "SNOW"
    s_k: float = 0.0                         # Karakteristik zemin kar yükü
    mu_1: float = 0.8                        # Çatı eğim katsayısı
    c_e: float = 1.0                         # Maruziyet katsayısı
    c_t: float = 1.0                         # Isıl katsayı
    is_projected: bool = True                # Yatay izdüşüm mü eğik yüzey mi?
    unit_system: UnitSystem = UnitSystem.KN_M

    __unit_schema__ = {"s_k": Dimension.AREA_LOAD}

    @property
    def design_load(self) -> float:
        return self.mu_1 * self.c_e * self.c_t * self.s_k


@dataclass
class AreaLoadTransfer:
    polygon_id: int
    load: AreaUniformLoad
    transfer_target: str = "frames"          # "frames" | "areas"
    dist_type: DistType = DistType.ONE_WAY_U1
    source_type: str = "uniform"             # "uniform" | "wind" | "snow"
    source_key: str = ""
    unit_system: UnitSystem | None = None    # Proje biriminden farklıysa (örn. UnitSystem.KN_M)

    def __post_init__(self):
        self.polygon_id = int(self.polygon_id)
        if not isinstance(self.dist_type, DistType):
            self.dist_type = DistType.from_input(self.dist_type)
        if not self.source_key:
            self.source_key = f"polygon:{self.polygon_id}"

    # Eski dict arayüzüyle (t["load"], t.get("polygon_id")) geriye dönük uyumluluk
    def get(self, key: str, default: Any = None) -> Any:
        val = getattr(self, key, default)
        return val.value if isinstance(val, DistType) else val

    def __getitem__(self, key: str) -> Any:
        if not hasattr(self, key):
            raise KeyError(key)
        val = getattr(self, key)
        return val.value if isinstance(val, DistType) else val


@dataclass
class FrameTransferRecord:
    polygon_id: int
    frame_id: int
    pattern_name: str
    distributed_load: FrameDistributedLoad
    source_type: str = "uniform"             # "uniform" | "wind" | "snow"
    source_key: str = ""
    unit_system: UnitSystem | None = None

    def __post_init__(self):
        self.polygon_id = int(self.polygon_id)
        self.frame_id = int(self.frame_id)
        if not self.source_key:
            self.source_key = f"polygon:{self.polygon_id}"


@dataclass
class FrameBaseLoadRecord:
    frame_id: int
    pattern_name: str
    distributed_load: FrameDistributedLoad
    unit_system: UnitSystem | None = None

    def __post_init__(self):
        self.frame_id = int(self.frame_id)

@dataclass
class LoadManager:
    wind_zones: dict[str, list[Any]] = field(default_factory=dict)
    wind_specs: dict[str, WindLoadSpec] = field(default_factory=dict)
    wind_results: dict[str, WindResult] = field(default_factory=dict)
    snow_loads: list[SnowLoadSpec] = field(default_factory=list)
    area_load_transfers: list[AreaLoadTransfer] = field(default_factory=list)
    area_frame_transfers: list[FrameTransferRecord] = field(default_factory=list)
    area_frame_base_loads: list[FrameBaseLoadRecord] = field(default_factory=list)
    auto_seismic: dict[str, AutoSeismicTSC2018] = field(default_factory=dict)

    def __post_init__(self):
        # Eski .cd4 kayıtlarından gelebilecek ham dict listelerini sınıf örneklerine yükselt
        upgraded_transfers: list[AreaLoadTransfer] = []
        for item in self.area_load_transfers:
            if isinstance(item, AreaLoadTransfer):
                upgraded_transfers.append(item)
            elif isinstance(item, dict) and "polygon_id" in item and "load" in item:
                upgraded_transfers.append(AreaLoadTransfer(
                    polygon_id=int(item["polygon_id"]),
                    load=item["load"],
                    transfer_target=item.get("transfer_target", "frames"),
                    dist_type=DistType.from_input(item.get("dist_type", DistType.ONE_WAY_U1)),
                    source_type=item.get("source_type", "uniform"),
                    source_key=item.get("source_key", ""),
                    unit_system=item.get("unit_system"),
                ))
        self.area_load_transfers = upgraded_transfers

        upgraded_frame_tr: list[FrameTransferRecord] = []
        for item in self.area_frame_transfers:
            if isinstance(item, FrameTransferRecord):
                upgraded_frame_tr.append(item)
            elif isinstance(item, dict) and "frame_id" in item and "distributed_load" in item:
                upgraded_frame_tr.append(FrameTransferRecord(
                    polygon_id=int(item.get("polygon_id", -1)),
                    frame_id=int(item["frame_id"]),
                    pattern_name=item.get("pattern_name", ""),
                    distributed_load=item["distributed_load"],
                    source_type=item.get("source_type", "uniform"),
                    source_key=item.get("source_key", ""),
                    unit_system=item.get("unit_system"),
                ))
        self.area_frame_transfers = upgraded_frame_tr

        upgraded_base: list[FrameBaseLoadRecord] = []
        for item in self.area_frame_base_loads:
            if isinstance(item, FrameBaseLoadRecord):
                upgraded_base.append(item)
            elif isinstance(item, dict) and "frame_id" in item and "distributed_load" in item:
                upgraded_base.append(FrameBaseLoadRecord(
                    frame_id=int(item["frame_id"]),
                    pattern_name=item.get("pattern_name", ""),
                    distributed_load=item["distributed_load"],
                    unit_system=item.get("unit_system"),
                ))
        self.area_frame_base_loads = upgraded_base

        # wind_results içindeki ham dict kayıtlarını WindResult'a yükselt
        upgraded_results: dict[str, WindResult] = {}
        for dkey, res in (self.wind_results or {}).items():
            if isinstance(res, WindResult):
                upgraded_results[dkey] = res
            elif isinstance(res, dict):
                fields = {f.name for f in fields(WindResult)}
                upgraded_results[dkey] = WindResult(**{k: v for k, v in res.items() if k in fields})
        self.wind_results = upgraded_results

        # wind_zones içindeki ham dict kayıtlarını WindZone'a yükselt
        upgraded_zones: dict[str, list[WindZone]] = {}
        for dkey, zlist in (self.wind_zones or {}).items():
            out_list: list[WindZone] = []
            for z in (zlist or []):
                if isinstance(z, WindZone):
                    out_list.append(z)
                elif isinstance(z, dict):
                    fields = {f.name for f in fields(WindZone)}
                    out_list.append(WindZone(**{k: v for k, v in z.items() if k in fields}))
                elif hasattr(z, "label") and hasattr(z, "coords"):
                    out_list.append(WindZone(
                        label=str(getattr(z, "label", "")),
                        surface=str(getattr(z, "surface", "")),
                        table_type=str(getattr(z, "table_type", "")),
                        table_type_dir=str(getattr(z, "table_type_dir", "")),
                        pitch=float(getattr(z, "pitch", 0.0)),
                        coords=np.asarray(getattr(z, "coords", []), dtype=float).tolist(),
                        cpe10=tuple(getattr(z, "cpe10", (0.0, 0.0))),
                        cpe1=tuple(getattr(z, "cpe1", (0.0, 0.0))),
                    ))
            upgraded_zones[dkey] = out_list
        self.wind_zones = upgraded_zones

    def add_area_load_transfer(
        self,
        polygon,
        load: "AreaUniformLoad",
        *,
        analysis_data: Any | None = None,
        transfer_target: str = "frames",
        dist_type: DistType = DistType.ONE_WAY_U1,
        unit_system: UnitSystem | None = None,
    ) -> AreaLoadTransfer:
        if polygon is None or not hasattr(polygon, "unique_id"):
            raise TypeError("polygon gerekli")
        if not isinstance(load, AreaUniformLoad):
            raise TypeError("AreaUniformLoad gerekli")
        if analysis_data is None:
            raise ValueError("PolygonAnalysisData gerekli")
        if transfer_target not in ("frames", "areas"):
            raise ValueError("transfer_target geçersiz")

        dist = DistType.from_input(dist_type)
        stored = AreaUniformLoad(
            pattern_name=load.pattern_name,
            direction=load.direction,
            value=float(load.value),
            coordinate_system=load.coordinate_system,
            source_name=load.source_name,
        )
        analysis_data.assigned_loads.append(stored)
        analysis_data.transfer_target = transfer_target
        if hasattr(polygon, "set_dist_type"):
            polygon.set_dist_type(dist)
        analysis_data.transfer_dist_type = dist.value
        analysis_data.is_load_area = True

        record = AreaLoadTransfer(
            polygon_id=int(polygon.unique_id),
            load=stored,
            transfer_target=transfer_target,
            dist_type=dist,
            source_type="uniform",
            source_key=f"polygon:{int(polygon.unique_id)}",
            unit_system=unit_system,
        )
        self.area_load_transfers.append(record)
        return record

    def area_load_transfers_for_polygon(self, polygon_id: int) -> list[AreaLoadTransfer]:
        pid = int(polygon_id)
        return [t for t in self.area_load_transfers if int(t.polygon_id) == pid]

@dataclass
class ReportManager:
    reports: list[Any] = field(default_factory=list)

    def add_report(self, report) -> None:
        """Aynı rapor nesnesi listede yoksa güvenli bir şekilde ekler."""
        if not any(r is report for r in self.reports):
            self.reports.append(report)

    def clear(self) -> None:
        self.reports.clear()


@dataclass
class QuadDefinition:
    points: list[tuple[float, float, float]] = field(default_factory=list)

    __unit_schema__ = {"points": Dimension.LENGTH}


@dataclass
class SectionCut:
    name: str = "DEFAULT"
    defined_by: SectionCutDefinedBy = SectionCutDefinedBy.QUAD
    group: str = "All"
    result_type: SectionCutResultType = SectionCutResultType.ANALYSIS
    default_loc: bool = True
    global_x: float = 0.0
    global_y: float = 0.0
    global_z: float = 0.0
    angle_a: float = 0.0
    angle_b: float = 0.0
    angle_c: float = 0.0
    elem_side: str = "Positive"
    quad: QuadDefinition | None = None

    __unit_schema__ = {"global_x": Dimension.LENGTH, "global_y": Dimension.LENGTH, "global_z": Dimension.LENGTH}


@dataclass
class LoadPattern:
    name: str = ""
    design_type: str = "Dead"
    self_wt_mult: float = 0.0


@dataclass
class StaticLoadAssignment:
    load_type: str = "Load pattern"
    load_name: str = ""
    load_sf: float = 1.0


@dataclass
class LoadCase:
    name: str = ""
    case_type: str = "LinStatic"
    initial_cond: str = "Zero"
    design_type: str = "Dead"
    design_act: str = "Non-Composite"
    auto_type: str = "None"
    run_case: bool = True
    static_assignments: list[StaticLoadAssignment] = field(default_factory=list)


@dataclass
class ModalCase:
    name: str = ""
    mode_type: str = "Eigen"
    max_num_modes: int = 12
    min_num_modes: int = 1
    eigen_shift: float = 0.0
    eigen_cutoff: float = 0.0
    eigen_tol: float = 1e-9
    auto_shift: bool = True


@dataclass
class ComboItem:
    case_or_pattern_name: str = ""
    scale_factor: float = 1.0


@dataclass
class LoadCombination:
    name: str = ""
    combo_type: str = "Linear Add"
    auto_design: bool = False
    items: list[ComboItem] = field(default_factory=list)


@dataclass
class PointLoad:
    pattern_name: str = ""
    fx: float = 0.0
    fy: float = 0.0
    fz: float = 0.0
    mx: float = 0.0
    my: float = 0.0
    mz: float = 0.0

    __unit_schema__ = {
        "fx": Dimension.FORCE, "fy": Dimension.FORCE, "fz": Dimension.FORCE,
        "mx": Dimension.MOMENT, "my": Dimension.MOMENT, "mz": Dimension.MOMENT,
    }


@dataclass
class LoadSegment:
    x1: float = 0.0
    x2: float = 1.0
    q1: float = 0.0
    q2: float = 0.0

    __unit_schema__ = {"q1": Dimension.LINE_LOAD, "q2": Dimension.LINE_LOAD}

    def to_points(self) -> list[tuple[float, float]]:
        return [(self.x1, self.q1), (self.x2, self.q2)]

    def is_contiguous_with(self, other: "LoadSegment", tol: float = 1e-6) -> bool:
        """Bu segmentin bitişi diğerinin başlangıcına değiyor mu?"""
        return abs(self.x2 - other.x1) <= tol

    @property
    def is_zero(self) -> bool:
        return abs(self.q1) < 1e-12 and abs(self.q2) < 1e-12


@dataclass
class FrameDistributedLoad:
    pattern_name: str = ""
    coord_sys: str = "Local"
    load_dir: str = "2"
    mode: str = "REPLACE"
    force_or_moment: str = "Force"
    direction: LoadDirection = LoadDirection.GLOBAL_Z
    is_relative: bool = True
    coordinate_system: str = "GLOBAL"
    dist_type: str = "one_way"
    segments: list[LoadSegment] = field(default_factory=list)

    # ------------------------------------------------------------------
    # Kimlik / eşleştirme
    # ------------------------------------------------------------------
    @property
    def key(self) -> tuple[str, str, str, str]:
        """dist_load_sets sözlüğünde kullanılacak kimlik anahtarı."""
        return (self.pattern_name, self.load_dir, self.coord_sys, self.force_or_moment)

    def matches(self, other: "FrameDistributedLoad") -> bool:
        """İki yükün aynı gruba ait olup olmadığını kontrol eder."""
        return self.key == other.key

    def _same_group(self, other: "FrameDistributedLoad") -> bool:
        """Segment birleştirme için gereken tüm alanların eşitliği."""
        return (
            self.pattern_name == other.pattern_name
            and self.coord_sys == other.coord_sys
            and self.load_dir == other.load_dir
            and self.mode == other.mode
            and self.force_or_moment == other.force_or_moment
            and self.direction == other.direction
            and self.is_relative == other.is_relative
            and self.coordinate_system == other.coordinate_system
            and self.dist_type == other.dist_type
        )

    # ------------------------------------------------------------------
    # Segment yönetimi
    # ------------------------------------------------------------------
    def add_segment(self, x1: float, x2: float, q1: float, q2: float) -> None:
        """Yeni bir segment ekler ve listeyi x1'e göre sıralar."""
        self.segments.append(LoadSegment(x1, x2, q1, q2))
        self.segments.sort(key=lambda s: s.x1)

    def add_load_segment(self, seg: LoadSegment) -> None:
        self.segments.append(seg)
        self.segments.sort(key=lambda s: s.x1)

    def clear(self) -> None:
        self.segments.clear()

    def __len__(self) -> int:
        return len(self.segments)

    def __iter__(self) -> Iterator[LoadSegment]:
        return iter(self.segments)

    @property
    def is_empty(self) -> bool:
        return not self.segments

    def to_contiguous_runs(self, tol: float = 1e-6) -> list[list[LoadSegment]]:
        """
        x1-x2 aralıkları birbirine değen segmentleri gruplar.
        Süreksiz aralıklar ayrı listelerde döner. Renderer bunları
        ayrı profiller olarak çizer.
        """
        if not self.segments:
            return []
        segs = sorted(self.segments, key=lambda s: s.x1)
        runs: list[list[LoadSegment]] = [[segs[0]]]
        for s in segs[1:]:
            prev = runs[-1][-1]
            if prev.is_contiguous_with(s, tol):
                runs[-1].append(s)
            else:
                runs.append([s])
        return runs

    def sample_points(self) -> list[tuple[float, float]]:
        """
        Tüm segmentleri tek bir (x, q) polyline'a dönüştürür.
        NOT: Süreksiz aralıklar arasında q sıçraması olabilir; renderer
        bunu görselleştirirken to_contiguous_runs() kullanmalıdır.
        """
        if not self.segments:
            return []
        pts: list[tuple[float, float]] = []
        for seg in sorted(self.segments, key=lambda s: s.x1):
            if not pts:
                pts.append((seg.x1, seg.q1))
            pts.append((seg.x2, seg.q2))
        return pts

    def max_abs_q(self) -> float:
        if not self.segments:
            return 0.0
        return max(max(abs(s.q1), abs(s.q2)) for s in self.segments)

    # ------------------------------------------------------------------
    # SAP2000 uyumluluğu (her segment ayrı satır)
    # ------------------------------------------------------------------
    def to_sap_loads(self) -> list["FrameDistributedLoad"]:
        """
        Her segmenti ayrı bir FrameDistributedLoad nesnesine böler.
        SAP2000'in 'her satır bir load' mantığını yansıtır.
        Dönen nesnelerin her biri tek segment içerir ve aynı key'e sahiptir.
        """
        return [
            FrameDistributedLoad(
                pattern_name=self.pattern_name,
                coord_sys=self.coord_sys,
                load_dir=self.load_dir,
                mode=self.mode,
                force_or_moment=self.force_or_moment,
                direction=self.direction,
                is_relative=self.is_relative,
                coordinate_system=self.coordinate_system,
                dist_type=self.dist_type,
                segments=[seg],
            )
            for seg in self.segments
        ]

    @classmethod
    def from_sap_loads(
        cls,
        sap_loads: list["FrameDistributedLoad"],
    ) -> "FrameDistributedLoad":
        """
        Aynı gruba (key) ait SAP satırlarını tek bir FrameDistributedLoad
        nesnesinde birleştirir.
        """
        if not sap_loads:
            raise ValueError("from_sap_loads: boş liste.")

        first = sap_loads[0]
        merged = cls(
            pattern_name=first.pattern_name,
            coord_sys=first.coord_sys,
            load_dir=first.load_dir,
            mode=first.mode,
            force_or_moment=first.force_or_moment,
            direction=first.direction,
            is_relative=first.is_relative,
            coordinate_system=first.coordinate_system,
            dist_type=first.dist_type,
            segments=[],
        )
        for load in sap_loads:
            if not merged._same_group(load):
                raise ValueError(
                    f"from_sap_loads: uyumsuz yük özellikleri. "
                    f"Beklenen {merged.key}, gelen {load.key}"
                )
            for seg in load.segments:
                merged.add_load_segment(
                    LoadSegment(seg.x1, seg.x2, seg.q1, seg.q2)
                )
        return merged

    @classmethod
    def group_sap_loads(
        cls,
        sap_loads: list["FrameDistributedLoad"],
    ) -> dict[tuple[str, str, str, str], "FrameDistributedLoad"]:
        """
        SAP satır listesini key bazında gruplar ve her grup için
        tek bir birleşik FrameDistributedLoad döndürür.
        Import sırasında kullanılmalıdır.
        """
        groups: dict[tuple[str, str, str, str], list["FrameDistributedLoad"]] = {}
        for load in sap_loads:
            groups.setdefault(load.key, []).append(load)
        return {k: cls.from_sap_loads(v) for k, v in groups.items()}

    # ------------------------------------------------------------------
    # Kopyalama
    # ------------------------------------------------------------------
    def copy(self) -> "FrameDistributedLoad":
        return FrameDistributedLoad(
            pattern_name=self.pattern_name,
            coord_sys=self.coord_sys,
            load_dir=self.load_dir,
            mode=self.mode,
            force_or_moment=self.force_or_moment,
            direction=self.direction,
            is_relative=self.is_relative,
            coordinate_system=self.coordinate_system,
            dist_type=self.dist_type,
            segments=[LoadSegment(s.x1, s.x2, s.q1, s.q2) for s in self.segments],
        )


@dataclass
class FrameGravityLoad:
    pattern_name: str = ""
    multiplier_x: float = 0.0
    multiplier_y: float = 0.0
    multiplier_z: float = 0.0


@dataclass
class FrameTemperatureLoad:
    pattern_name: str = ""
    temp_type: str = "Temperature"
    val: float = 0.0

    __unit_schema__ = {"val": Dimension.TEMP}


@dataclass
class AreaGravityLoad:
    pattern_name: str = ""
    multiplier_x: float = 0.0
    multiplier_y: float = 0.0
    multiplier_z: float = 0.0


@dataclass
class AreaRefTemperatureLoad:
    temp: float = 0.0

    __unit_schema__ = {"temp": Dimension.TEMP}


@dataclass
class AreaStrainLoad:
    pattern_name: str = ""
    component: str = "S11"
    val: float = 0.0


@dataclass
class AreaSurfacePressureLoad:
    pattern_name: str = ""
    face: str = "BOTTOM"
    pressure: float = 0.0

    __unit_schema__ = {"pressure": Dimension.AREA_LOAD}


@dataclass
class AreaTemperatureLoad:
    pattern_name: str = ""
    temp_type: str = "Temperature"
    val: float = 0.0

    __unit_schema__ = {"val": Dimension.TEMP}


@dataclass
class AreaUniformLoad:
    pattern_name: str = ""
    direction: LoadDirection = LoadDirection.GLOBAL_Z
    value: float = 0.0
    coordinate_system: str = "GLOBAL"
    source_name: str = ""

    __unit_schema__ = {"value": Dimension.AREA_LOAD}


@dataclass
class AreaUniformToFrameLoad:
    pattern_name: str = ""
    direction: LoadDirection = LoadDirection.GLOBAL_Z
    value: float = 0.0
    dist_type: DistType = DistType.ONE_WAY
    coordinate_system: str = "GLOBAL"

    __unit_schema__ = {"value": Dimension.AREA_LOAD}


@dataclass
class AreaWindPressureLoad:
    pattern_name: str = ""
    cp: float = 0.0
    windward: bool = True
    dist_type: str = "To Joints"


@dataclass
class SpectrumFunction:
    name: str = ""
    source_type: SpectrumSourceType = SpectrumSourceType.USER
    damp: float = 0.05
    ss: float = 0.0
    s1: float = 0.0
    tl: float = 6.0
    site_class: str = "ZC"
    fs: float = 1.0
    f1: float = 1.0
    r_coeff: float = 1.0
    d_coeff: float = 1.0
    i_coeff: float = 1.0
    spec_dir: str = "Horizontal"
    file_path: str | None = None
    data_type: str = "Period vs Accel"
    points: list[tuple[float, float]] = field(default_factory=list)

    _TBDY_TRIGGER_FIELDS = frozenset({
        "source_type", "ss", "s1", "tl", "site_class",
        "r_coeff", "d_coeff", "i_coeff",
    })

    def __post_init__(self):
        if self.source_type == SpectrumSourceType.TSC_2018 and not self.points:
            self.generate_tbdy2018_points()

    def __setattr__(self, name: str, value: Any) -> None:
        super().__setattr__(name, value)
        if name not in self._TBDY_TRIGGER_FIELDS:
            return
        if getattr(self, "source_type", None) != SpectrumSourceType.TSC_2018:
            return
        if "points" not in self.__dict__:
            return
        self.generate_tbdy2018_points()

    def generate_tbdy2018_points(self, num_points: int = 200) -> None:
        self.fs, self.f1 = get_tsc2018_site_coefficients(self.ss, self.s1, self.site_class)
        sds, sd1 = self.ss * self.fs, self.s1 * self.f1
        ta = 0.2 * (sd1 / sds) if sds > 0 else 0.0
        tb = (sd1 / sds) if sds > 0 else 0.0

        t_max = max(self.tl + 2.0, 8.0)
        dt = t_max / num_points
        periods = {round(i * dt, 4) for i in range(num_points + 1)}
        for corner in (0.0, ta, tb, self.tl):
            if 0.0 <= corner <= t_max:
                periods.add(round(corner, 4))

        self.points.clear()
        for t in sorted(periods):
            if 0.0 <= t < ta:
                sae = (0.4 + 0.6 * (t / ta)) * sds if ta > 0 else sds
            elif ta <= t <= tb:
                sae = sds
            elif tb < t <= self.tl:
                sae = sd1 / t
            else:
                sae = (sd1 * self.tl) / (t ** 2)

            ra = (
                self.d_coeff + (self.r_coeff / self.i_coeff - self.d_coeff) * (t / tb)
                if (t < tb and tb > 0)
                else (self.r_coeff / self.i_coeff)
            )
            self.points.append((t, round(sae / ra if ra > 0 else sae, 6)))

    def get_sa(self, period: float) -> float:
        if not self.points:
            return 0.0
        if period <= self.points[0][0]:
            return self.points[0][1]
        if period >= self.points[-1][0]:
            return self.points[-1][1]
        for i in range(len(self.points) - 1):
            t0, sa0 = self.points[i]
            t1, sa1 = self.points[i + 1]
            if t0 <= period <= t1:
                return sa0 if t1 == t0 else sa0 + (sa1 - sa0) * (period - t0) / (t1 - t0)
        return 0.0

    @classmethod
    def from_tsc2018(
        cls,
        name: str,
        ss: float,
        s1: float,
        site_class: str = "ZC",
        *,
        r_coeff: float = 1.0,
        d_coeff: float = 1.0,
        i_coeff: float = 1.0,
        tl: float = 6.0,
    ) -> "SpectrumFunction":
        return cls(
            name=name,
            source_type=SpectrumSourceType.TSC_2018,
            ss=ss,
            s1=s1,
            tl=tl,
            site_class=site_class,
            r_coeff=r_coeff,
            d_coeff=d_coeff,
            i_coeff=i_coeff,
        )


@dataclass
class ResponseSpectrumLoadAssignment:
    load_name: str = ""
    function_name: str = ""
    angle: float = 0.0
    sf: float = 9810.0


@dataclass
class ResponseSpectrumCase:
    name: str = ""
    modal_combo: str = "CQC"
    dir_combo: str = "SRSS"
    damping: float = 0.05
    eccentricity: float = 0.0
    assignments: list[ResponseSpectrumLoadAssignment] = field(default_factory=list)


@dataclass
class AutoSeismicTSC2018:
    load_pattern: str = ""
    direction: str = "X"
    percent_ecc: float = 0.05
    period_calc: str = "Prog Calc"
    ct_and_x: str = "0.10m, 0.75"
    r_coeff: float = 2.5
    d_coeff: float = 2.5
    i_coeff: float = 1.2
    ss: float = 0.329
    s1: float = 0.128
    tl: float = 8.0
    site_class: str = "ZC"
    fs: float = 1.3
    f1: float = 1.5


@dataclass
class SDPolygonPoint:
    x: float = 0.0
    y: float = 0.0
    radius: float = 0.0

    __unit_schema__ = {"x": Dimension.LENGTH, "y": Dimension.LENGTH, "radius": Dimension.LENGTH}


@dataclass
class SDShape:
    name: str = ""
    shape_kind: str = "Polygon"
    material: str = ""
    z_order: int = 1
    fill_color: tuple[float, float, float] = (0.8, 0.8, 0.8)
    points: list[SDPolygonPoint] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)
    reinforcing: bool = False


@dataclass
class SDSection:
    name: str = ""
    design_type: str = "No Check/Design"
    base_material: str = ""
    axis_angle: float = 90.0
    mesh_sz_abs: float = 0.0
    mesh_sz_rel: float = 0.05
    dsgn_or_chck: str = "Check"
    include_v_str: bool = False
    n_polygon: int = 0
    shapes: list[SDShape] = field(default_factory=list)
    edge_rebars: list[dict] = field(default_factory=list)
    corner_rebars: list[dict] = field(default_factory=list)
    line_rebars: list[dict] = field(default_factory=list)
    rect_rebars: list[dict] = field(default_factory=list)
    fiber: dict = field(default_factory=dict)

    __unit_schema__ = {"mesh_sz_abs": Dimension.LENGTH}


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
    M_global: np.ndarray
    node_masses: dict[str, float]
    contributions: list[MassContribution]
    total_self_kg: float = 0.0
    total_dead_kg: float = 0.0
    total_live_kg: float = 0.0
    n_live: float = 0.3


@dataclass
class ConstraintDefinition:
    name: str = ""
    constraint_type: ConstraintType | None = None
    coord_sys: str = "GLOBAL"
    axis: str = "Z"
    ux: bool = False
    uy: bool = False
    uz: bool = False
    rx: bool = False
    ry: bool = False
    rz: bool = False
    u1: bool = False
    u2: bool = False
    u3: bool = False
    r1: bool = False
    r2: bool = False
    r3: bool = False
    multi_level: bool = False
    tolerance: float = 0.0

    __unit_schema__ = {"tolerance": Dimension.LENGTH}

@dataclass
class TimberConfig:
    design_case_name: str = "ULS"
    CN: float = 0.95
    CY: float = 0.75
    CB: float = 1.0
    OMEGA: float = 1.3
    c_buckling: float = 0.8
    default_grade: str = "C24"
    default_osb_grade: str = "OSB/3"


@dataclass
class TimberFloorSpec:
    name: str = "Döşeme Kirişi 1"
    wood_grade: str = "C24"
    osb_grade: str = "OSB/3"
    h_k: float = 180.0
    b_k: float = 40.0
    t_osb: float = 18.0
    b_s: float = 360.0
    span: float = 3450.0
    dead_load_knm2: float = 0.10
    live_load_knm2: float = 2.0
    ULS_g: float = 1.35
    ULS_q: float = 1.50
    SLS_g: float = 1.00
    SLS_q: float = 1.00
    CN: float = 1.0
    CY: float = 0.6
    CB: float = 1.0
    OMEGA: float = 1.3
    damping_ratio: float = 0.01
    fire_enabled: bool = True
    t_fire_min: float = 30.0
    beta_n_mm_per_min: float = 0.7
    k0: float = 1.0
    d0_mm: float = 7.0
    exposure: str = "3-sides"
    CY20: float = 1.25
    gamma_M_fi: float | None = None

    __unit_schema__ = {
        "h_k": Dimension.LENGTH,
        "b_k": Dimension.LENGTH,
        "t_osb": Dimension.LENGTH,
        "b_s": Dimension.LENGTH,
        "span": Dimension.LENGTH,
        "dead_load_knm2": Dimension.AREA_LOAD,
        "live_load_knm2": Dimension.AREA_LOAD,
    }

@dataclass
class SteelConfig:
    design_method: str = "LRFD"
    default_grade: str = "S235"
    deflection_limit_ratio: float = 300.0
    include_non_auto_combos: bool = False


@dataclass
class SteelMemberSpec:
    frame_id: int
    member_type: str = "Beam"
    kx: float = 1.0
    ky: float = 1.0
    kz: float = 1.0
    lbx: float = 0.0
    lby: float = 0.0
    cb: float = 1.0
    cm_x: float = 0.85
    cm_y: float = 0.85
    deflection_limit_ratio: float = 300.0
    net_area_ratio: float = 1.0
    shear_lag_u: float = 1.0
    unbraced_top: bool = True

    __unit_schema__ = {
        "lbx": Dimension.LENGTH,
        "lby": Dimension.LENGTH,
    }
    
@dataclass
class ProjectConfig:
    wind: WindConfig = field(default_factory=WindConfig)
    snow: SnowConfig = field(default_factory=SnowConfig)
    seismic: SeismicConfig = field(default_factory=SeismicConfig)
    timber: TimberConfig = field(default_factory=TimberConfig)
    steel: SteelConfig = field(default_factory=SteelConfig)

# ============================================================================
# ANALİZ SONUÇ & YÖNETİM MODELLERİ (domain/definition.py)
# ============================================================================

@dataclass
class AnalysisSettings:
    """Çözücü (Solver) çalışma ayarları."""
    run_static: bool = True
    run_modal: bool = True
    run_spectral: bool = False
    run_p_delta: bool = False
    use_shear_deform: bool = True
    recover_frame_forces: bool = True
    recover_area_forces: bool = True
    n_modes: int = 12
    live_load_mass_factor: float = 0.3
    include_design_combos: bool = True
    solver_tol: float = 1e-9
    max_iter: int = 50


@dataclass
class StaticCaseResult:
    """Tek bir statik yük durumu veya kombinasyonu için çözüm çıktısı."""
    case_name: str
    displacements: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    reactions: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    applied_forces: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    node_displacements: dict[str, np.ndarray] = field(default_factory=dict)
    node_reactions: dict[str, np.ndarray] = field(default_factory=dict)
    sum_F: np.ndarray = field(default_factory=lambda: np.zeros(6, dtype=float))
    sum_R: np.ndarray = field(default_factory=lambda: np.zeros(6, dtype=float))
    sum_M_about_origin: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=float))

    @property
    def max_displacement(self) -> float:
        return float(np.max(np.abs(self.displacements))) if self.displacements.size else 0.0

    @property
    def equilibrium_error(self) -> float:
        return float(np.linalg.norm(self.sum_F + self.sum_R))


@dataclass
class ModalResult:
    """Özdeğer (Eigen / Ritz) modal analiz sonuçları."""
    frequencies: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    periods: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    mode_shapes: np.ndarray = field(default_factory=lambda: np.zeros((0, 0), dtype=float))
    modal_dofs: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=int))

    modal_mass: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    participation_factor_x: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    participation_factor_y: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    participation_factor_z: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    effective_mass_x: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    effective_mass_y: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    effective_mass_z: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))

    total_mass_x: float = 0.0
    total_mass_y: float = 0.0
    total_mass_z: float = 0.0

    def __len__(self) -> int:
        return len(self.periods)

    @property
    def n_modes(self) -> int:
        return len(self.periods)

    @property
    def cumulative_mass_ratios(self) -> dict[str, np.ndarray]:
        return {
            "UX": np.cumsum(self.effective_mass_x) / self.total_mass_x if self.total_mass_x > 0 else np.zeros_like(self.periods),
            "UY": np.cumsum(self.effective_mass_y) / self.total_mass_y if self.total_mass_y > 0 else np.zeros_like(self.periods),
            "UZ": np.cumsum(self.effective_mass_z) / self.total_mass_z if self.total_mass_z > 0 else np.zeros_like(self.periods),
        }

    def dominant_period(self, axis: str = "X") -> float:
        ax = axis.upper()
        eff = {"X": self.effective_mass_x, "Y": self.effective_mass_y, "Z": self.effective_mass_z}.get(ax)
        if eff is None or eff.size == 0 or self.periods.size == 0:
            return 0.0
        return float(self.periods[int(np.argmax(eff))])


@dataclass
class SpectralCaseResult:
    """Tepki spektrumu (Response Spectrum - CQC / SRSS) analiz sonuçları."""
    case_name: str
    combination_rule: str = "CQC"  # "CQC" | "SRSS"
    spectral_accelerations: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    modal_displacements: np.ndarray = field(default_factory=lambda: np.zeros((0, 0), dtype=float))
    displacements: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    reactions: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=float))
    node_displacements: dict[str, np.ndarray] = field(default_factory=dict)
    node_reactions: dict[str, np.ndarray] = field(default_factory=dict)
    base_shear: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=float))


@dataclass
class FrameStationForce:
    """Çubuk üzerindeki tek bir istasyondaki iç kuvvetler (N, V2, V3, T, M2, M3)."""
    station: float
    rel_station: float
    P: float = 0.0
    V2: float = 0.0
    V3: float = 0.0
    T: float = 0.0
    M2: float = 0.0
    M3: float = 0.0


@dataclass
class FrameForceResult:
    """Bir çubuk eleman için yük durumu bazlı iç kuvvet zarfı ve istasyon dökümü."""
    frame_id: int
    frame_label: str
    case_name: str
    stations: list[FrameStationForce] = field(default_factory=list)


@dataclass
class AnalysisManager:
    """
    Projenin yapısal analiz tanımları, çözücü ayarları ve aktif çözüm sonuçları.
    Çevresel yükler (wind, snow, auto_seismic) burada değil, LoadManager altındadır.
    """
    settings: AnalysisSettings = field(default_factory=AnalysisSettings)

    # Analiz Tanımları (LoadCase / ModalCase / ResponseSpectrumCase)
    static_cases: dict[str, LoadCase] = field(default_factory=dict)
    modal_cases: dict[str, ModalCase] = field(default_factory=dict)
    spectral_cases: dict[str, ResponseSpectrumCase] = field(default_factory=dict)

    # Çözüm Durumu & Meta Veri
    is_solved: bool = False
    active_case: str = ""
    ndof: int = 0
    free_dofs: int = 0
    fixed_dofs: int = 0
    warnings: list[str] = field(default_factory=list)

    # Analiz Sonuçları
    static_results: dict[str, StaticCaseResult] = field(default_factory=dict)
    modal_results: dict[str, ModalResult] = field(default_factory=dict)
    spectral_results: dict[str, SpectralCaseResult] = field(default_factory=dict)
    frame_forces: dict[str, dict[int, FrameForceResult]] = field(default_factory=dict)

    # Eski çağrılarla (project.analysis.wind / snow / seismic) geriye dönük uyumluluk
    wind: Any = None
    snow: Any = None
    seismic: Any = None

    @property
    def modal(self) -> ModalResult | None:
        """Aktif veya varsayılan MODAL sonucunu döner."""
        if not self.modal_results:
            return None
        return self.modal_results.get("MODAL") or next(iter(self.modal_results.values()))

    def clear_results(self) -> None:
        self.static_results.clear()
        self.modal_results.clear()
        self.spectral_results.clear()
        self.frame_forces.clear()
        self.warnings.clear()
        self.is_solved = False

    def get_static(self, case_name: str) -> StaticCaseResult | None:
        return self.static_results.get(case_name)