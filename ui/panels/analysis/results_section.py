# ui/panels/analysis/results_section.py
from __future__ import annotations

from imgui_bundle import imgui

from analysis.state import AnalysisState
from ui.panels.analysis.tabs.general_tab import GeneralTab
from ui.panels.analysis.tabs.static_tab import StaticTab
from ui.panels.analysis.tabs.forces_tab import ForcesTab
from ui.panels.analysis.tabs.modal_tab import ModalTab
from ui.panels.analysis.tabs.spectral_tab import SpectralTab
from ui.panels.analysis.tabs.takeoff_tab import TakeoffTab


class ResultsSection:
    """Sonuç sekmelerini çizen section. State'i okur, seçimleri günceller."""

    def __init__(self, state: AnalysisState) -> None:
        self.state = state
        self.tabs = [
            GeneralTab(state),
            StaticTab(state),
            ForcesTab(state),
            ModalTab(state),
            SpectralTab(state),
            TakeoffTab(state),
        ]

    def draw(self) -> None:
        if not self.state.has_results:
            imgui.text_colored(
                imgui.ImVec4(0.7, 0.8, 0.6, 1.0),
                "Henüz analiz çalıştırılmadı. 'Analizi Çalıştır'a bas.",
            )
            return
        for tab in self.tabs:
            if not tab.is_available():
                continue
            flags = imgui.TreeNodeFlags_.default_open if tab.default_open else 0
            if imgui.collapsing_header(tab.title, flags=flags):
                tab.draw()