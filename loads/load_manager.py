# loads/load_manager.py
from __future__ import annotations

from core.units import Dimension, UnitSystem, convert_value, unit_label
from loads.load_definition import LoadDefinition


class LoadManager:
    """Projedeki G/Q yük tanımlarını ve eleman atamalarını yönetir.

    assignments:
        {
            unique_id: {
                "G": ["G01", "G02"],
                "Q": ["Q01"],
            }
        }
    """

    def __init__(
        self,
        material_weights: dict[str, float] | None = None,
        base_unit: UnitSystem = UnitSystem.KN_M,
    ) -> None:
        self.material_weights: dict[str, float] = dict(material_weights or {})
        self.base_unit: UnitSystem = base_unit
        self.definitions: dict[str, LoadDefinition] = {}
        self.assignments: dict[int | str, dict[str, list[str]]] = {}

    # ---------------------------------------------------------
    # YÜK TANIMLARI
    # ---------------------------------------------------------
    def add_definition(self, definition: LoadDefinition, *, overwrite: bool = False) -> None:
        if definition.load_type not in ("G", "Q"):
            raise ValueError("load_type yalnızca 'G' veya 'Q' olabilir.")
        if not definition.id or not str(definition.id).strip():
            raise ValueError("Yük ID boş olamaz.")
        if definition.id in self.definitions and not overwrite:
            raise ValueError(f"Aynı ID zaten mevcut: {definition.id}")
        self.definitions[definition.id] = definition

    def remove_definition(self, load_id: str) -> None:
        if load_id not in self.definitions:
            return
        del self.definitions[load_id]
        for buckets in self.assignments.values():
            for kind in ("G", "Q"):
                if load_id in buckets[kind]:
                    buckets[kind].remove(load_id)

    def get_definition(self, load_id: str) -> LoadDefinition:
        try:
            return self.definitions[load_id]
        except KeyError as exc:
            raise KeyError(f"Tanımlı yük bulunamadı: {load_id}") from exc

    def list_definitions(self, load_type: str | None = None) -> list[LoadDefinition]:
        items = list(self.definitions.values())
        if load_type is not None:
            items = [d for d in items if d.load_type == load_type]
        return sorted(items, key=lambda d: d.id)

    def get_value(self, load_id: str, target_unit: UnitSystem | None = None) -> float:
        definition = self.get_definition(load_id)
        val = float(definition.calculate(self.material_weights))
        if target_unit is not None and target_unit != self.base_unit:
            dim = Dimension.LINE_LOAD if "/m" in definition.unit and "²" not in definition.unit else Dimension.AREA_LOAD
            return float(convert_value(dim, val, self.base_unit, target_unit))
        return val

    # ---------------------------------------------------------
    # ELEMAN ATAMALARI
    # ---------------------------------------------------------
    def assign(self, unique_id: int | str, load_id: str) -> None:
        definition = self.get_definition(load_id)
        buckets = self.assignments.setdefault(unique_id, {"G": [], "Q": []})
        target = buckets[definition.load_type]
        if load_id not in target:
            target.append(load_id)

    def remove(self, unique_id: int | str, load_id: str) -> None:
        buckets = self.assignments.get(unique_id)
        if not buckets:
            return
        definition = self.definitions.get(load_id)
        if definition is None:
            for kind in ("G", "Q"):
                if load_id in buckets[kind]:
                    buckets[kind].remove(load_id)
            return
        target = buckets[definition.load_type]
        if load_id in target:
            target.remove(load_id)

    def clear_element(self, unique_id: int | str, load_type: str | None = None) -> None:
        buckets = self.assignments.get(unique_id)
        if not buckets:
            return
        if load_type is None:
            self.assignments[unique_id] = {"G": [], "Q": []}
        else:
            if load_type not in ("G", "Q"):
                raise ValueError("load_type G veya Q olmalıdır.")
            buckets[load_type] = []

    # ---------------------------------------------------------
    # ELEMAN YÜKLERİ
    # ---------------------------------------------------------
    def get_element_loads(self, unique_id: int | str) -> dict[str, list[LoadDefinition]]:
        buckets = self.assignments.get(unique_id, {"G": [], "Q": []})
        return {
            "G": [self.definitions[lid] for lid in buckets["G"] if lid in self.definitions],
            "Q": [self.definitions[lid] for lid in buckets["Q"] if lid in self.definitions],
        }

    def get_element_total(
        self,
        unique_id: int | str,
        load_type: str,
        target_unit: UnitSystem | None = None,
    ) -> float:
        if load_type not in ("G", "Q"):
            raise ValueError("load_type G veya Q olmalıdır.")
        buckets = self.assignments.get(unique_id, {"G": [], "Q": []})
        return sum(
            self.get_value(lid, target_unit=target_unit)
            for lid in buckets[load_type]
            if lid in self.definitions
        )

    # ---------------------------------------------------------
    # PROJEDE KULLANILANLAR & RAPOR
    # ---------------------------------------------------------
    def used_definitions(self, load_type: str | None = None) -> list[LoadDefinition]:
        used_ids: set[str] = set()
        for buckets in self.assignments.values():
            for kind in ("G", "Q"):
                if load_type is not None and kind != load_type:
                    continue
                used_ids.update(buckets[kind])
        return sorted(
            (self.definitions[lid] for lid in used_ids if lid in self.definitions),
            key=lambda d: d.id,
        )

    def definition_rows(
        self,
        load_type: str | None = None,
        *,
        only_used: bool = True,
        target_unit: UnitSystem | None = None,
    ) -> list[dict]:
        u = target_unit or self.base_unit
        u_lbl = unit_label(Dimension.AREA_LOAD, u)
        items = self.used_definitions(load_type) if only_used else self.list_definitions(load_type)
        return [
            {
                "ID": d.id,
                "Yük": d.name,
                "Tip": d.load_type,
                f"Değer ({u_lbl})": round(self.get_value(d.id, target_unit=u), 3),
                "Kaynak": d.source,
            }
            for d in items
        ]

    def assignment_rows(self, target_unit: UnitSystem | None = None) -> list[dict]:
        u = target_unit or self.base_unit
        u_lbl = unit_label(Dimension.AREA_LOAD, u)
        rows = []
        for unique_id, buckets in self.assignments.items():
            g_names = [self.definitions[lid].name for lid in buckets["G"] if lid in self.definitions]
            q_names = [self.definitions[lid].name for lid in buckets["Q"] if lid in self.definitions]
            rows.append({
                "Eleman": unique_id,
                "G yükleri": ", ".join(g_names),
                f"G toplam ({u_lbl})": round(self.get_element_total(unique_id, "G", target_unit=u), 3),
                "Q yükleri": ", ".join(q_names),
                f"Q toplam ({u_lbl})": round(self.get_element_total(unique_id, "Q", target_unit=u), 3),
            })
        return rows