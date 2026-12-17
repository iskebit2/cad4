# domain/story.py
"""
Kat tanımı (StoryDefinition) — ETABS/SAP2000 & TBDY 2018 uyumlu saf domain modeli.

`elevation` = katın üst kotu, `height` = kat yüksekliği,
`bottom_elevation = elevation - height` = katın alt kotu.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.units import Dimension


SEISMIC_ROLE_SUPERSTRUCTURE = "superstructure"
SEISMIC_ROLE_BASEMENT = "basement"
SEISMIC_ROLE_ROOF = "roof"
SEISMIC_ROLE_MEZZANINE = "mezzanine"

SEISMIC_ROLES = (
    SEISMIC_ROLE_SUPERSTRUCTURE,
    SEISMIC_ROLE_BASEMENT,
    SEISMIC_ROLE_ROOF,
    SEISMIC_ROLE_MEZZANINE,
)

SEISMIC_ROLE_LABELS = {
    SEISMIC_ROLE_SUPERSTRUCTURE: "Üst Yapı",
    SEISMIC_ROLE_BASEMENT: "Bodrum",
    SEISMIC_ROLE_ROOF: "Çatı",
    SEISMIC_ROLE_MEZZANINE: "Asma",
}


@dataclass
class StoryDefinition:
    name: str = ""
    elevation: float = 0.0
    height: float = 0.0

    # --- ETABS/SAP2000 uyumlu alanlar ---
    is_master: bool = False
    similar_to: str = "None"
    splice_story: bool = False
    splice_height: float = 0.0
    is_roof: bool = False
    is_mezzanine: bool = False
    is_basement: bool = False

    # --- TBDY 2018 Deprem hesabı rolü ---
    seismic_role: str = SEISMIC_ROLE_SUPERSTRUCTURE
    is_rigid_basement: bool = False
    include_in_seismic_weight: bool = True

    # --- Referans adları ---
    section_cut_name: str = ""
    diaphragm_name: str = ""

    __unit_schema__ = {
        "elevation": Dimension.LENGTH,
        "height": Dimension.LENGTH,
        "splice_height": Dimension.LENGTH,
    }

    def __post_init__(self) -> None:
        if self.seismic_role == SEISMIC_ROLE_SUPERSTRUCTURE:
            if self.is_basement:
                self.seismic_role = SEISMIC_ROLE_BASEMENT
            elif self.is_roof:
                self.seismic_role = SEISMIC_ROLE_ROOF
            elif self.is_mezzanine:
                self.seismic_role = SEISMIC_ROLE_MEZZANINE
        else:
            self.is_basement = self.seismic_role == SEISMIC_ROLE_BASEMENT
            self.is_roof = self.seismic_role == SEISMIC_ROLE_ROOF
            self.is_mezzanine = self.seismic_role == SEISMIC_ROLE_MEZZANINE

    @property
    def bottom_elevation(self) -> float:
        return float(self.elevation) - float(self.height)

    @property
    def top_elevation(self) -> float:
        return float(self.elevation)

    @property
    def is_superstructure(self) -> bool:
        return self.seismic_role == SEISMIC_ROLE_SUPERSTRUCTURE

    @property
    def is_basement_story(self) -> bool:
        return self.seismic_role == SEISMIC_ROLE_BASEMENT

    @property
    def is_roof_story(self) -> bool:
        return self.seismic_role == SEISMIC_ROLE_ROOF

    @property
    def is_mezzanine_story(self) -> bool:
        return self.seismic_role == SEISMIC_ROLE_MEZZANINE

    def contains_z(self, z: float, tol: float = 1e-3) -> bool:
        return (self.bottom_elevation + tol) < z <= (self.elevation + tol)