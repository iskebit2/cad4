# ui/panels/analysis/tabs/static_tab.py
from __future__ import annotations

import numpy as np
from imgui_bundle import imgui

from analysis.state import AnalysisState


class StaticTab:
    title = "Statik / Kombinasyon"
    default_open = True

    def __init__(self, state: AnalysisState) -> None:
        self.state = state

    def is_available(self) -> bool:
        return bool(self.state.static_cases)

    def draw(self) -> None:
        state = self.state
        cases = state.static_cases
        if state.selected_static_case not in cases:
            state.selected_static_case = cases[0]
            state.selected_frame_idx = 0

        imgui.push_item_width(260)
        cur_idx = cases.index(state.selected_static_case)
        ch, idx = imgui.combo("Yük Durumu / Kombinasyon", cur_idx, cases)
        if ch:
            state.selected_static_case = cases[idx]
            state.selected_frame_idx = 0
        imgui.pop_item_width()

        res = state.bundle.result.static_results[state.selected_static_case]
        U = np.asarray(res.displacements, dtype=float)
        F = np.asarray(res.applied_forces, dtype=float)
        R = np.asarray(res.reactions, dtype=float)

        imgui.spacing()
        imgui.text_colored(imgui.ImVec4(0.7, 0.9, 0.7, 1.0), "Global Denge Kontrolü")

        fixed = np.asarray(getattr(state.bundle.result, "fixed_dofs", []), dtype=int)
        if F.size != R.size:
            n = min(F.size, R.size)
            F = F[:n]; R = R[:n]
        ndof = F.size
        if fixed.size:
            mask = np.zeros(ndof, dtype=bool)
            valid = fixed[(fixed >= 0) & (fixed < ndof)]
            mask[valid] = True
            F_bal = np.zeros_like(F); F_bal[mask] = F[mask]
            R_bal = np.zeros_like(R); R_bal[mask] = R[mask]
        else:
            F_bal = F; R_bal = R

        if F_bal.size >= 6:
            sum_F = np.array([np.sum(F_bal[i::6]) for i in range(6)], dtype=float)
            sum_R = np.array([np.sum(R_bal[i::6]) for i in range(6)], dtype=float)
        else:
            sum_F = np.zeros(6); sum_R = np.zeros(6)

        force_unbalance = sum_F[:3] + sum_R[:3]
        max_force_err = float(np.max(np.abs(force_unbalance))) if force_unbalance.size else 0.0

        imgui.text(
            f"ΣF  [FX, FY, FZ] = "
            f"[{sum_F[0]:+.4e}, {sum_F[1]:+.4e}, {sum_F[2]:+.4e}]"
        )
        imgui.text(
            f"ΣR  [FX, FY, FZ] = "
            f"[{sum_R[0]:+.4e}, {sum_R[1]:+.4e}, {sum_R[2]:+.4e}]"
        )
        color = (
            imgui.ImVec4(0.4, 1.0, 0.4, 1.0)
            if max_force_err < 1e-3
            else imgui.ImVec4(1.0, 0.55, 0.3, 1.0)
        )
        imgui.text_colored(color, f"Kuvvet dengesi max|Δ| = {max_force_err:.3e} N")

        if U.size >= 6:
            max_ux = float(np.max(np.abs(U[0::6])))
            max_uy = float(np.max(np.abs(U[1::6])))
            max_uz = float(np.max(np.abs(U[2::6])))
            max_abs_u = float(np.max(np.abs(U)))
        else:
            max_ux = max_uy = max_uz = max_abs_u = 0.0

        imgui.spacing()
        imgui.text_colored(
            imgui.ImVec4(0.7, 0.9, 0.7, 1.0),
            f"Max |U|: UX={max_ux:.4f} mm, UY={max_uy:.4f} mm, "
            f"UZ={max_uz:.4f} mm  (max tüm DOF={max_abs_u:.4e})",
        )

        # Mesnet reaksiyonları
        reac_rows = []
        for n_key, r_vec in (getattr(res, "node_reactions", {}) or {}).items():
            rv = np.asarray(r_vec, dtype=float)
            if np.linalg.norm(rv) > 1e-6:
                reac_rows.append((n_key, rv))
        if reac_rows:
            imgui.separator()
            imgui.text_colored(
                imgui.ImVec4(0.9, 0.85, 0.5, 1.0),
                f"Mesnet Reaksiyonları ({len(reac_rows)} düğüm)",
            )
            self._draw_reactions_table(reac_rows)

        # Düğüm deplasmanları
        disp_rows = []
        for n_key, u_vec in (getattr(res, "node_displacements", {}) or {}).items():
            uv = np.asarray(u_vec, dtype=float)
            if np.linalg.norm(uv) > 1e-12:
                disp_rows.append((n_key, uv))
        if disp_rows:
            imgui.separator()
            imgui.text_colored(
                imgui.ImVec4(0.9, 0.85, 0.5, 1.0),
                f"Düğüm Deplasmanları ({len(disp_rows)} düğüm)",
            )
            self._draw_displacements_table(disp_rows)

    @staticmethod
    def _draw_reactions_table(rows):
        cols = ["Düğüm", "RX (N)", "RY (N)", "RZ (N)", "MX (N·mm)", "MY (N·mm)", "MZ (N·mm)"]
        if not imgui.begin_table(
            "##static_reactions", len(cols),
            imgui.TableFlags_.borders | imgui.TableFlags_.row_bg,
        ):
            return
        for h in cols:
            imgui.table_setup_column(h)
        imgui.table_headers_row()
        for n_key, rv in rows[:200]:
            imgui.table_next_row()
            vals = [
                str(n_key),
                f"{rv[0]:+.2f}", f"{rv[1]:+.2f}", f"{rv[2]:+.2f}",
                f"{rv[3]:+.1f}", f"{rv[4]:+.1f}", f"{rv[5]:+.1f}",
            ]
            for j, v in enumerate(vals):
                imgui.table_set_column_index(j)
                imgui.text(v)
        imgui.end_table()

    @staticmethod
    def _draw_displacements_table(rows):
        cols = ["Düğüm", "UX (mm)", "UY (mm)", "UZ (mm)", "RX (rad)", "RY (rad)", "RZ (rad)"]
        if not imgui.begin_table(
            "##static_node_disp", len(cols),
            imgui.TableFlags_.borders | imgui.TableFlags_.row_bg,
        ):
            return
        for h in cols:
            imgui.table_setup_column(h)
        imgui.table_headers_row()
        for n_key, uv in rows[:200]:
            imgui.table_next_row()
            vals = [
                str(n_key),
                f"{uv[0]:+.4e}", f"{uv[1]:+.4e}", f"{uv[2]:+.4e}",
                f"{uv[3]:+.4e}", f"{uv[4]:+.4e}", f"{uv[5]:+.4e}",
            ]
            for j, v in enumerate(vals):
                imgui.table_set_column_index(j)
                imgui.text(v)
        imgui.end_table()