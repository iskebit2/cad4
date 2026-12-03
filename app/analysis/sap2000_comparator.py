# app/analysis/sap2000_comparator.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from tools.s2k.s2resultparser import S2ResultParser


@dataclass
class ComparisonRow:
    category: str
    item: str
    ours: float
    sap2000: float
    abs_diff: float
    rel_diff_pct: float | None
    unit: str = ""


@dataclass
class ComparisonReport:
    rows: list[ComparisonRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dataframe(self) -> pd.DataFrame:
        if not self.rows:
            return pd.DataFrame(
                columns=["category", "item", "ours", "sap2000", "abs_diff", "rel_diff_pct", "unit"]
            )
        return pd.DataFrame([r.__dict__ for r in self.rows])


def _add_metric(
    rows: list[ComparisonRow],
    category: str,
    item: str,
    ours: float,
    sap_val: float,
    unit: str = "",
) -> None:
    if not (np.isfinite(ours) and np.isfinite(sap_val)):
        return
    diff = float(ours - sap_val)
    rel = (abs(diff) / abs(sap_val) * 100.0) if abs(sap_val) > 1e-12 else None
    rows.append(
        ComparisonRow(
            category=category,
            item=item,
            ours=float(ours),
            sap2000=float(sap_val),
            abs_diff=diff,
            rel_diff_pct=float(rel) if rel is not None else None,
            unit=unit,
        )
    )


def compare_sap2000_results(
    parser: S2ResultParser,
    bundle: Any,
    frame_forces: dict[str, dict[int, Any]] | None = None,
    output_case: str | None = None,
) -> ComparisonReport:
    report = ComparisonReport()
    if bundle is None or getattr(bundle, "result", None) is None:
        report.notes.append("Aktif analiz sonucu bulunamadı.")
        return report

    res = bundle.result
    uf = parser.unit_factors()

    # 1. Modal Periyotlar ve Kütle Katılım Oranları
    modal = getattr(res, "modal", None)
    modal_df = parser.get_table("Modal Periods And Frequencies")
    if modal is not None and not modal_df.empty:
        t_sap = parser.to_float_series(modal_df, "Period").dropna().to_numpy()
        n_cmp = min(int(getattr(modal, "n_modes", 0)), len(t_sap))
        for i in range(n_cmp):
            _add_metric(
                report.rows,
                "Modal",
                f"Mode {i + 1} Period",
                float(modal.periods[i]),
                float(t_sap[i]),
                "s",
            )

    ratio_df = parser.get_table("Modal Participating Mass Ratios")
    if modal is not None and not ratio_df.empty and getattr(modal, "total_mass_x", 0.0) > 0:
        ux_sap = parser.to_float_series(ratio_df, "UX").dropna().to_numpy()
        uy_sap = parser.to_float_series(ratio_df, "UY").dropna().to_numpy()
        n_m = int(getattr(modal, "n_modes", 0))
        if n_m > 0 and len(ux_sap) >= n_m:
            ours_sum_ux = float(np.sum(modal.effective_mass_x[:n_m]) / modal.total_mass_x * 100.0)
            sap_sum_ux = float(np.sum(ux_sap[:n_m]))
            _add_metric(report.rows, "Modal", "ΣUX Participation", ours_sum_ux, sap_sum_ux, "%")
        if n_m > 0 and len(uy_sap) >= n_m and getattr(modal, "total_mass_y", 0.0) > 0:
            ours_sum_uy = float(np.sum(modal.effective_mass_y[:n_m]) / modal.total_mass_y * 100.0)
            sap_sum_uy = float(np.sum(uy_sap[:n_m]))
            _add_metric(report.rows, "Modal", "ΣUY Participation", ours_sum_uy, sap_sum_uy, "%")

    # 2. Statik Taban Reaksiyonları ve Max Deplasmanlar
    static_map = getattr(res, "static_results", {}) or {}
    if static_map:
        case_name = output_case if output_case in static_map else next(iter(static_map))
        s_res = static_map[case_name]
        R = np.asarray(getattr(s_res, "reactions", []), dtype=float)
        U = np.asarray(getattr(s_res, "displacements", []), dtype=float)

        base_df = parser.get_table("Base Reactions")
        if not base_df.empty and R.size >= 6:
            sub_base = base_df
            if "OutputCase" in base_df.columns:
                m = base_df["OutputCase"].astype(str) == str(case_name)
                if m.any():
                    sub_base = base_df[m]
            for idx, col in enumerate(("GlobalFX", "GlobalFY", "GlobalFZ")):
                vals = parser.to_float_series(sub_base, col).dropna()
                if not vals.empty:
                    _add_metric(
                        report.rows,
                        f"BaseReaction ({case_name})",
                        col,
                        float(np.sum(R[idx::6])),
                        float(vals.iloc[0]) * uf["force"],
                        "N",
                    )

        disp_df = parser.get_table("Joint Displacements")
        if not disp_df.empty and U.size >= 6:
            sub_disp = disp_df
            if "OutputCase" in disp_df.columns:
                m = disp_df["OutputCase"].astype(str) == str(case_name)
                if m.any():
                    sub_disp = disp_df[m]
            for idx, col, label in (
                (0, "U1", "Max |UX|"),
                (1, "U2", "Max |UY|"),
                (2, "U3", "Max |UZ|"),
            ):
                vals = parser.to_float_series(sub_disp, col).abs().dropna()
                if not vals.empty:
                    _add_metric(
                        report.rows,
                        f"Displacement ({case_name})",
                        label,
                        float(np.max(np.abs(U[idx::6]))),
                        float(vals.max()) * uf["length"],
                        "mm",
                    )

        # 3. Çubuk İç Kuvvetleri (Max |M3| ve Max |V2|)
        ff_case = (frame_forces or {}).get(case_name) or {}
        frames_df = parser.get_table("Element Forces - Frames")
        if ff_case and not frames_df.empty:
            sub_ff = frames_df
            if "OutputCase" in frames_df.columns:
                m = frames_df["OutputCase"].astype(str) == str(case_name)
                if m.any():
                    sub_ff = frames_df[m]

            ours_max_m3 = max(
                (max((abs(float(st.M3)) for st in ff.stations), default=0.0) for ff in ff_case.values()),
                default=0.0,
            )
            ours_max_v2 = max(
                (max((abs(float(st.V2)) for st in ff.stations), default=0.0) for ff in ff_case.values()),
                default=0.0,
            )
            sap_m3 = parser.to_float_series(sub_ff, "M3").abs().dropna()
            sap_v2 = parser.to_float_series(sub_ff, "V2").abs().dropna()
            if not sap_m3.empty:
                _add_metric(
                    report.rows,
                    f"FrameForces ({case_name})",
                    "Max |M3|",
                    ours_max_m3,
                    float(sap_m3.max()) * uf["moment"],
                    "N·mm",
                )
            if not sap_v2.empty:
                _add_metric(
                    report.rows,
                    f"FrameForces ({case_name})",
                    "Max |V2|",
                    ours_max_v2,
                    float(sap_v2.max()) * uf["force"],
                    "N",
                )

    return report