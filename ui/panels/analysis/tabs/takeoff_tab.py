# ui/panels/analysis/tabs/takeoff_tab.py
from __future__ import annotations

from imgui_bundle import imgui

from analysis.state import AnalysisState


class TakeoffTab:
    title = "Metraj"
    default_open = False

    def __init__(self, state: AnalysisState) -> None:
        self.state = state

    def is_available(self) -> bool:
        return self.state.bundle is not None and self.state.bundle.takeoff is not None

    def draw(self) -> None:
        t = self.state.bundle.takeoff
        if t is None:
            return
        imgui.text_colored(
            imgui.ImVec4(0.85, 0.85, 0.55, 1.0),
            f"{len(t.elements)} eleman | toplam {t.total_mass_kg:.2f} kg "
            f"({t.total_mass_ton:.4f} ton), ağırlık {t.total_weight_kN:.3f} kN",
        )
        imgui.separator()

        if imgui.tree_node("Takeoff özet alanları"):
            for name in vars(t):
                val = getattr(t, name)
                if isinstance(val, (int, float, str, bool)) or val is None:
                    imgui.text(f"  {name}: {val}")
                elif isinstance(val, dict):
                    imgui.text(f"  {name}: dict({len(val)} anahtar)")
                elif isinstance(val, (list, tuple)):
                    imgui.text(f"  {name}: {type(val).__name__}({len(val)})")
                else:
                    imgui.text(f"  {name}: <{type(val).__name__}>")
            imgui.tree_pop()

        imgui.separator()
        cols = ["Malzeme", "Adet", "Kütle (kg)", "Kütle (ton)", "Ağırlık (kN)"]
        if not imgui.begin_table(
            "##takeoff_material", len(cols),
            imgui.TableFlags_.borders | imgui.TableFlags_.row_bg,
        ):
            return
        for h in cols:
            imgui.table_setup_column(h)
        imgui.table_headers_row()
        for name, s in sorted(t.by_material.items()):
            imgui.table_next_row()
            vals = [
                name, str(s.element_count),
                f"{s.total_mass_kg:.2f}",
                f"{s.total_mass_kg / 1000.0:.4f}",
                f"{s.total_weight_kN:.4f}",
            ]
            for j, v in enumerate(vals):
                imgui.table_set_column_index(j)
                imgui.text(v)
        imgui.end_table()