# ui/panels/analysis/tabs/modal_tab.py
from __future__ import annotations

import numpy as np
from imgui_bundle import imgui

from analysis.state import AnalysisState


class ModalTab:
    title = "Modal"
    default_open = False

    def __init__(self, state: AnalysisState) -> None:
        self.state = state

    def is_available(self) -> bool:
        return self.state.has_results and self.state.bundle.result.modal is not None

    def draw(self) -> None:
        modal = self.state.bundle.result.modal
        imgui.text_colored(
            imgui.ImVec4(0.85, 0.85, 0.55, 1.0),
            f"{modal.n_modes} mod | Serbest Toplam Kütle (ton): "
            f"Mx={modal.total_mass_x:.4f}, My={modal.total_mass_y:.4f}, "
            f"Mz={modal.total_mass_z:.4f}",
        )
        imgui.spacing()

        cols = [
            "#", "T (s)", "f (Hz)", "ω (rad/s)",
            "Γx", "Γy", "Γz",
            "UX %", "ΣUX %", "UY %", "ΣUY %", "UZ %", "ΣUZ %",
        ]
        if not imgui.begin_table(
            "##modal_table", len(cols),
            imgui.TableFlags_.borders | imgui.TableFlags_.row_bg,
        ):
            return
        for h in cols:
            imgui.table_setup_column(h)
        imgui.table_headers_row()

        cum_rx = cum_ry = cum_rz = 0.0
        for i in range(modal.n_modes):
            t = float(modal.periods[i])
            f = float(modal.frequencies[i])
            w = 2.0 * np.pi * f
            rx = (modal.effective_mass_x[i] / modal.total_mass_x * 100.0
                  if modal.total_mass_x > 0 else 0.0)
            ry = (modal.effective_mass_y[i] / modal.total_mass_y * 100.0
                  if modal.total_mass_y > 0 else 0.0)
            rz = (modal.effective_mass_z[i] / modal.total_mass_z * 100.0
                  if modal.total_mass_z > 0 else 0.0)
            cum_rx += rx; cum_ry += ry; cum_rz += rz

            imgui.table_next_row()
            vals = [
                str(i + 1), f"{t:.4f}", f"{f:.4f}", f"{w:.4f}",
                f"{modal.participation_factor_x[i]:+.3f}",
                f"{modal.participation_factor_y[i]:+.3f}",
                f"{modal.participation_factor_z[i]:+.3f}",
                f"{rx:.2f}", f"{cum_rx:.2f}",
                f"{ry:.2f}", f"{cum_ry:.2f}",
                f"{rz:.2f}", f"{cum_rz:.2f}",
            ]
            for j, v in enumerate(vals):
                imgui.table_set_column_index(j)
                imgui.text(v)
        imgui.end_table()