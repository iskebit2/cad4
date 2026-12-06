# ui/panels/analysis/tabs/spectral_tab.py
from __future__ import annotations

import numpy as np
from imgui_bundle import imgui

from analysis.state import AnalysisState


class SpectralTab:
    title = "Spectral"
    default_open = False

    def __init__(self, state: AnalysisState) -> None:
        self.state = state

    def is_available(self) -> bool:
        return self.state.bundle is not None and self.state.bundle.spectral is not None

    def draw(self) -> None:
        s = self.state.bundle.spectral
        if s is None:
            return
        imgui.text_colored(imgui.ImVec4(0.85, 0.85, 0.55, 1.0), f"{len(s.modes)} mod")
        if hasattr(s, "ux_srss"):
            imgui.text(
                f"SRSS max UX={np.max(np.abs(s.ux_srss)):.4f} mm, "
                f"UY={np.max(np.abs(s.uy_srss)):.4f} mm, "
                f"UZ={np.max(np.abs(s.uz_srss)):.4f} mm"
            )
        imgui.separator()

        if imgui.tree_node("Spectral sonuç alanları (özet)"):
            for name in vars(s):
                val = getattr(s, name)
                if isinstance(val, np.ndarray):
                    imgui.text(
                        f"  {name}: shape={val.shape}, "
                        f"max|.|={float(np.max(np.abs(val))) if val.size else 0.0:.6e}"
                    )
                elif isinstance(val, (int, float, str, bool)) or val is None:
                    imgui.text(f"  {name}: {val}")
                else:
                    imgui.text(f"  {name}: <{type(val).__name__}>")
            imgui.tree_pop()

        imgui.separator()
        cols = ["#", "T (s)", "Sa (g)", "Γx", "Γy", "Γz"]
        if not imgui.begin_table(
            "##spectral_modes", len(cols),
            imgui.TableFlags_.borders | imgui.TableFlags_.row_bg,
        ):
            return
        for h in cols:
            imgui.table_setup_column(h)
        imgui.table_headers_row()
        for m in s.modes:
            imgui.table_next_row()
            vals = [
                str(m.mode), f"{m.period:.4f}", f"{m.spectral_acceleration:.4f}",
                f"{m.participation_x:+.4f}",
                f"{m.participation_y:+.4f}",
                f"{m.participation_z:+.4f}",
            ]
            for j, v in enumerate(vals):
                imgui.table_set_column_index(j)
                imgui.text(v)
        imgui.end_table()