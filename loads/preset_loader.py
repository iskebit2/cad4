# loads/preset_loader.py
"""
Hazır Yük Kütüphanesi Yükleyici

- Düz yükler (G / Q): LoadDefinition'a çevrilir (varsayılan: kN/m²).
- Kiriş/duvar senaryoları: WallLoadEngine ile hesaplanır,
  sonuç bir LoadDefinition olarak döner (varsayılan: kN/m).
- İsteğe bağlı `target_unit` (UnitSystem) verildiğinde değer ve birim etiketi
  doğrudan `core.units` üzerinden hedef sisteme (örn. project.unit_system) çevrilir.
"""

from __future__ import annotations

import json
import os

from core.units import (
    Dimension,
    FORCE_TO_N,
    UnitSystem,
    convert_value,
    unit_label,
)
from loads.load_definition import LoadDefinition
from loads.wall_load_engine import WallLoadEngine

_KGF_TO_KN = FORCE_TO_N["kgf"] / FORCE_TO_N["kN"]


class PresetLibrary:
    def __init__(self, json_path: str | None = None):
        if json_path is None:
            json_path = os.path.join(
                os.path.dirname(__file__),
                "load_maps.json",
            )
        self.json_path = json_path
        self.categories: dict = {}
        self.meta: dict = {}
        self._yukle()

    # ------------------------------------------------------------------
    def _yukle(self) -> None:
        with open(self.json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.meta = {
            "version": data.get("version", ""),
            "source": data.get("source", ""),
            "conversion": data.get("conversion", {}),
        }
        self.categories = data.get("categories", {})

    # ------------------------------------------------------------------
    @staticmethod
    def kgf_to_kn(kgf: float, rounding: int = 2) -> float:
        return round(float(kgf) * _KGF_TO_KN, rounding)

    # ------------------------------------------------------------------
    def kategori_listesi(self) -> list[tuple[str, str, str]]:
        return [
            (kid, cat.get("label", kid), cat.get("load_type", "G"))
            for kid, cat in self.categories.items()
        ]

    # ------------------------------------------------------------------
    def kategori_yukleri(
        self,
        kategori_id: str,
        target_unit: UnitSystem | None = None,
    ) -> list[dict]:
        cat = self.categories.get(kategori_id)
        if cat is None:
            return []

        if kategori_id == "hazir_kiris_senaryolari":
            return self._kiris_senaryolari(kategori_id, target_unit=target_unit)

        rounding = self.meta.get("conversion", {}).get("rounding", 2)
        out_unit = target_unit or UnitSystem.KN_M
        u_lbl = unit_label(Dimension.AREA_LOAD, out_unit)

        sonuc = []
        for item in cat.get("items", []):
            kgf = float(item["kgf"])
            kn_val = self.kgf_to_kn(kgf, rounding)
            val = (
                convert_value(Dimension.AREA_LOAD, kn_val, UnitSystem.KN_M, out_unit)
                if out_unit != UnitSystem.KN_M
                else kn_val
            )
            sonuc.append({
                "name": item["name"],
                "kgf": kgf,
                "kn": kn_val,
                "value": val,
                "unit": u_lbl,
            })
        return sonuc

    # ------------------------------------------------------------------
    def _kiris_senaryolari(
        self,
        kategori_id: str,
        target_unit: UnitSystem | None = None,
    ) -> list[dict]:
        """
        Kiriş senaryolarını WallLoadEngine ile hesaplar ve
        her biri için name + line_load (kN/m ve opsiyonel target_unit) döner.
        """
        cat = self.categories[kategori_id]
        out_unit = target_unit or UnitSystem.KN_M
        u_lbl = unit_label(Dimension.LINE_LOAD, out_unit)

        sonuc = []
        for item in cat.get("items", []):
            engine = WallLoadEngine(
                wall_name=item["name"],
                wall_height_m=item.get("wall_height_m", 2.80),
                beam_depth_m=item.get("beam_depth_m", 0.40),
            )
            for layer in item.get("layers", []):
                engine.add_layer(
                    mat_key=layer["mat"],
                    thickness_m=layer.get("thickness_m", 0.0),
                    custom_label=layer.get("label"),
                )
            kn_m = round(engine.line_load_kn_m(), 3)
            val = (
                convert_value(Dimension.LINE_LOAD, kn_m, UnitSystem.KN_M, out_unit)
                if out_unit != UnitSystem.KN_M
                else kn_m
            )
            sonuc.append({
                "name": item["name"],
                "kgf": None,
                "kn": kn_m,
                "value": val,
                "unit": u_lbl,
                "wall_height_m": engine.wall_height,
                "beam_depth_m": engine.beam_depth,
                "net_height_m": engine.net_height,
                "area_load_kn_m2": round(engine.total_area_load(), 3),
                "layers": engine.layers,
                "_engine": engine,
            })
        return sonuc

    # ------------------------------------------------------------------
    def load_definition_olustur(
        self,
        kategori_id: str,
        item_index: int,
        load_id: str,
        load_type: str | None = None,
        source_ek: str = "Hazır Kütüphane",
        target_unit: UnitSystem | None = None,
    ) -> LoadDefinition:
        cat = self.categories.get(kategori_id)
        if cat is None:
            raise KeyError(f"Kategori bulunamadı: {kategori_id}")

        items = self.kategori_yukleri(kategori_id, target_unit=target_unit)
        if not (0 <= item_index < len(items)):
            raise IndexError(f"Item index geçersiz: {item_index}")

        item = items[item_index]
        if load_type is None:
            load_type = cat.get("load_type", "G")

        # ---- KİRİŞ SENARYOSU ----
        if kategori_id == "hazir_kiris_senaryolari":
            return LoadDefinition(
                id=load_id,
                name=item["name"],
                load_type="G",
                value=item["value"],
                unit=item["unit"],
                source=f"{source_ek} | Kiriş Senaryosu",
                description=(
                    f"Kat: {item['wall_height_m']} m, "
                    f"Kiriş: {item['beam_depth_m']} m, "
                    f"Net: {item['net_height_m']:.2f} m, "
                    f"Yüzey: {item['area_load_kn_m2']} kN/m² → "
                    f"Çizgisel: {item['kn']} kN/m"
                ),
            )

        # ---- DÜZ YÜK ----
        return LoadDefinition(
            id=load_id,
            name=item["name"],
            load_type=load_type,
            value=item["value"],
            unit=item["unit"],
            source=f"{source_ek} | TS 498 | {item['kgf']} kgf/m²",
            description=f"kgf/m²: {item['kgf']} → kN/m²: {item['kn']}",
        )