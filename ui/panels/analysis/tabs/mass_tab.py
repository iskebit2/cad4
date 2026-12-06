# ui/panels/analysis/tabs/mass_tab.py
from __future__ import annotations

from collections import defaultdict

from imgui_bundle import imgui

from analysis.state import AnalysisState


class MassTab:
    title = "Kütle"
    default_open = False

    def __init__(self, state: AnalysisState) -> None:
        self.state = state

    def is_available(self) -> bool:
        return self.state.has_results and self.state.bundle.result.mass is not None

    def draw(self) -> None:
        m = self.state.bundle.result.mass
        imgui.text_colored(imgui.ImVec4(0.9, 0.85, 0.5, 1.0), "Kütle Özeti")
        imgui.spacing()

        def _row(label, val, unit):
            imgui.text(label)
            imgui.same_line(240)
            imgui.text_colored(imgui.ImVec4(0.7, 0.9, 0.7, 1.0), f"{val:>14.3f} {unit}")

        _row("Öz kütle (self)", m.total_self_kg, "kg")
        _row("Dead (ham)", m.total_dead_kg, "kg")
        _row(f"Live (ham, ×{m.n_live:.2f} → kullanılan)", m.total_live_kg, "kg")
        _row("Toplam (n uygulanmış)", m.total_kg, "kg")
        _row("Toplam", m.total_ton, "ton")

        imgui.separator()
        imgui.text_colored(imgui.ImVec4(0.9, 0.85, 0.5, 1.0), "Kaynak Dökümü")
        agg = defaultdict(float)
        for c in m.contributions:
            agg[c.source_type] += c.mass_kg
        for st, val in sorted(agg.items()):
            imgui.text(f"  {st:20s}")
            imgui.same_line(240)
            imgui.text_colored(imgui.ImVec4(0.7, 0.9, 0.7, 1.0), f"{val:>14.3f} kg")