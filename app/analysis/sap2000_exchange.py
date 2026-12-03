# app/analysis/sap2000_exchange.py
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd

from app.analysis.force_recovery import FrameForceResult
from tools.s2k.s2resultparser import S2ResultParser


@dataclass
class SummaryDiffRow:
    category: str
    metric: str
    cad4_val: float
    sap2000_val: float
    diff: float
    rel_pct: float | None
    unit: str


@dataclass
class ElementDiffRow:
    label: str
    sub_id: str
    component: str
    cad4_val: float
    sap2000_val: float
    diff: float
    rel_pct: float | None
    unit: str


@dataclass
class Sap2000ComparisonBundle:
    parser: S2ResultParser
    available_cases: list[str] = field(default_factory=list)
    selected_case: str = ""
    summary_rows: list[SummaryDiffRow] = field(default_factory=list)
    modal_rows: list[SummaryDiffRow] = field(default_factory=list)
    joint_rows: list[ElementDiffRow] = field(default_factory=list)
    frame_rows: list[ElementDiffRow] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _rel_pct(cad_val: float, sap_val: float) -> float | None:
    if abs(sap_val) <= 1e-12:
        return None
    return abs(cad_val - sap_val) / abs(sap_val) * 100.0


def _filter_case(df: pd.DataFrame, case_name: str) -> pd.DataFrame:
    if df.empty or not case_name or "OutputCase" not in df.columns:
        return df
    mask = df["OutputCase"].astype(str).str.strip() == str(case_name).strip()
    return df[mask] if mask.any() else df.iloc[0:0]


def discover_sap2000_cases(parser: S2ResultParser) -> list[str]:
    cases: list[str] = []
    seen: set[str] = set()
    for tbl_name in ("Base Reactions", "Joint Displacements", "Element Forces - Frames"):
        df = parser.get_table(tbl_name)
        if df.empty or "OutputCase" not in df.columns:
            continue
        for val in df["OutputCase"].dropna().astype(str).str.strip().unique():
            if val and val not in seen:
                seen.add(val)
                cases.append(val)
    return cases


def build_sap2000_comparison(
    parser: S2ResultParser,
    project: Any,
    bundle: Any | None,
    frame_forces: dict[str, dict[int, FrameForceResult]] | None,
    selected_case: str | None = None,
) -> Sap2000ComparisonBundle:
    cases = discover_sap2000_cases(parser)
    res = getattr(bundle, "result", None) if bundle is not None else None
    static_map: dict[str, Any] = getattr(res, "static_results", {}) or {}

    if selected_case and (selected_case in cases or selected_case in static_map):
        active_case = selected_case
    elif cases:
        active_case = next((c for c in cases if c in static_map), cases[0])
    elif static_map:
        active_case = next(iter(static_map))
    else:
        active_case = ""

    out = Sap2000ComparisonBundle(
        parser=parser,
        available_cases=cases or list(static_map.keys()),
        selected_case=active_case,
    )

    if res is None:
        out.warnings.append("CAD4 aktif analiz sonucu yok; yalnızca SAP2000 verileri gösteriliyor.")
        return out

    uf = parser.unit_factors()

    # 1. Modal Karşılaştırma
    modal = getattr(res, "modal", None)
    m_per_df = parser.get_table("Modal Periods And Frequencies")
    m_rat_df = parser.get_table("Modal Participating Mass Ratios")
    if modal is not None and not m_per_df.empty:
        t_sap = parser.to_float_series(m_per_df, "Period").dropna().to_numpy()
        ux_sap = (
            parser.to_float_series(m_rat_df, "UX").dropna().to_numpy()
            if not m_rat_df.empty
            else np.array([])
        )
        uy_sap = (
            parser.to_float_series(m_rat_df, "UY").dropna().to_numpy()
            if not m_rat_df.empty
            else np.array([])
        )
        n_cmp = min(int(getattr(modal, "n_modes", 0)), len(t_sap))
        for i in range(n_cmp):
            c_t = float(modal.periods[i])
            s_t = float(t_sap[i])
            row = SummaryDiffRow(
                category="Modal",
                metric=f"Mod {i + 1} Periyot (T)",
                cad4_val=c_t,
                sap2000_val=s_t,
                diff=c_t - s_t,
                rel_pct=_rel_pct(c_t, s_t),
                unit="s",
            )
            out.modal_rows.append(row)
            if i < 3:
                out.summary_rows.append(row)

            if i < len(ux_sap) and getattr(modal, "total_mass_x", 0.0) > 0.0:
                c_ux = float(modal.effective_mass_x[i]) / modal.total_mass_x * 100.0
                s_ux = float(ux_sap[i])
                out.modal_rows.append(
                    SummaryDiffRow(
                        category="Modal",
                        metric=f"Mod {i + 1} UX Katılım",
                        cad4_val=c_ux,
                        sap2000_val=s_ux,
                        diff=c_ux - s_ux,
                        rel_pct=_rel_pct(c_ux, s_ux),
                        unit="%",
                    )
                )
            if i < len(uy_sap) and getattr(modal, "total_mass_y", 0.0) > 0.0:
                c_uy = float(modal.effective_mass_y[i]) / modal.total_mass_y * 100.0
                s_uy = float(uy_sap[i])
                out.modal_rows.append(
                    SummaryDiffRow(
                        category="Modal",
                        metric=f"Mod {i + 1} UY Katılım",
                        cad4_val=c_uy,
                        sap2000_val=s_uy,
                        diff=c_uy - s_uy,
                        rel_pct=_rel_pct(c_uy, s_uy),
                        unit="%",
                    )
                )

    # 2. Statik Taban Reaksiyonları & Tepe Deplasmanları
    s_res = static_map.get(active_case)
    if s_res is not None:
        R = np.asarray(getattr(s_res, "reactions", []), dtype=float)
        U = np.asarray(getattr(s_res, "displacements", []), dtype=float)

        base_df = _filter_case(parser.get_table("Base Reactions"), active_case)
        if not base_df.empty and R.size >= 6:
            for idx, col in enumerate(("GlobalFX", "GlobalFY", "GlobalFZ")):
                vals = parser.to_float_series(base_df, col).dropna()
                if not vals.empty:
                    c_v = float(np.sum(R[idx::6]))
                    s_v = float(vals.iloc[0]) * uf["force"]
                    out.summary_rows.append(
                        SummaryDiffRow(
                            category=f"BaseReaction [{active_case}]",
                            metric=col,
                            cad4_val=c_v,
                            sap2000_val=s_v,
                            diff=c_v - s_v,
                            rel_pct=_rel_pct(c_v, s_v),
                            unit="N",
                        )
                    )

        disp_df = _filter_case(parser.get_table("Joint Displacements"), active_case)
        if not disp_df.empty and U.size >= 6:
            for idx, col, lbl in (
                (0, "U1", "Max |UX|"),
                (1, "U2", "Max |UY|"),
                (2, "U3", "Max |UZ|"),
            ):
                vals = parser.to_float_series(disp_df, col).abs().dropna()
                if not vals.empty:
                    c_v = float(np.max(np.abs(U[idx::6])))
                    s_v = float(vals.max()) * uf["length"]
                    out.summary_rows.append(
                        SummaryDiffRow(
                            category=f"Displacement [{active_case}]",
                            metric=lbl,
                            cad4_val=c_v,
                            sap2000_val=s_v,
                            diff=c_v - s_v,
                            rel_pct=_rel_pct(c_v, s_v),
                            unit="mm",
                        )
                    )

            # Düğüm bazlı U1/U2/U3 eşleştirmesi (node.label <-> Joint)
            node_disp: dict[str, Any] = getattr(s_res, "node_displacements", {}) or {}
            mm = getattr(project, "math_model", None)
            label_to_key: dict[str, str] = {}
            if mm is not None:
                for uid, node in getattr(mm, "nodes", {}).items():
                    lbl = str(getattr(node, "label", "")).strip()
                    if lbl:
                        label_to_key[lbl] = str(uid)
                        label_to_key[str(uid)] = str(uid)

            if "Joint" in disp_df.columns and node_disp:
                u1_s = parser.to_float_series(disp_df, "U1")
                u2_s = parser.to_float_series(disp_df, "U2")
                u3_s = parser.to_float_series(disp_df, "U3")
                for row_idx, jt_raw in enumerate(disp_df["Joint"].astype(str).str.strip()):
                    n_key = label_to_key.get(jt_raw) or (jt_raw if jt_raw in node_disp else None)
                    if n_key is None or n_key not in node_disp:
                        continue
                    uv = np.asarray(node_disp[n_key], dtype=float)
                    if uv.size < 3:
                        continue
                    for comp_idx, comp_name, ser in ((0, "UX", u1_s), (1, "UY", u2_s), (2, "UZ", u3_s)):
                        sv = ser.iloc[row_idx]
                        if pd.isna(sv):
                            continue
                        c_v = float(uv[comp_idx])
                        s_v = float(sv) * uf["length"]
                        out.joint_rows.append(
                            ElementDiffRow(
                                label=jt_raw,
                                sub_id=n_key,
                                component=comp_name,
                                cad4_val=c_v,
                                sap2000_val=s_v,
                                diff=c_v - s_v,
                                rel_pct=_rel_pct(c_v, s_v),
                                unit="mm",
                            )
                        )

        # 3. Çubuk İç Kuvvetleri (Frame label <-> Frame)
        ff_case = (frame_forces or {}).get(active_case) or {}
        ff_df = _filter_case(parser.get_table("Element Forces - Frames"), active_case)
        if ff_case and not ff_df.empty and "Frame" in ff_df.columns:
            label_to_ff: dict[str, FrameForceResult] = {}
            for ff in ff_case.values():
                lbl = str(getattr(ff, "label", "")).strip()
                if lbl:
                    label_to_ff[lbl] = ff
                label_to_ff[str(getattr(ff, "frame_id", ""))] = ff

            p_s = parser.to_float_series(ff_df, "P")
            v2_s = parser.to_float_series(ff_df, "V2")
            m3_s = parser.to_float_series(ff_df, "M3")
            sta_s = parser.to_float_series(ff_df, "Station")

            for row_idx, fr_raw in enumerate(ff_df["Frame"].astype(str).str.strip()):
                ff = label_to_ff.get(fr_raw)
                if ff is None or not getattr(ff, "stations", None):
                    continue
                sta_val = float(sta_s.iloc[row_idx]) * uf["length"] if not pd.isna(sta_s.iloc[row_idx]) else 0.0
                nearest = min(ff.stations, key=lambda st: abs(float(st.x) - sta_val))

                for comp, ser, cad_val, scale, unit in (
                    ("N (P)", p_s, float(nearest.N), uf["force"], "N"),
                    ("V2", v2_s, float(nearest.V2), uf["force"], "N"),
                    ("M3", m3_s, float(nearest.M3), uf["moment"], "N·mm"),
                ):
                    sv = ser.iloc[row_idx]
                    if pd.isna(sv):
                        continue
                    s_v = float(sv) * scale
                    out.frame_rows.append(
                        ElementDiffRow(
                            label=fr_raw,
                            sub_id=f"x={sta_val:.0f}mm",
                            component=comp,
                            cad4_val=cad_val,
                            sap2000_val=s_v,
                            diff=cad_val - s_v,
                            rel_pct=_rel_pct(cad_val, s_v),
                            unit=unit,
                        )
                    )

    return out


# ------------------------------------------------------------------
# Veri Değiş-Tokuşu (Exchange): SAP2000 -> CAD4 AnalysisResults
# ------------------------------------------------------------------
def apply_sap2000_to_project(
    parser: S2ResultParser,
    project: Any,
    bundle: Any | None,
    frame_forces: dict[str, dict[int, FrameForceResult]] | None,
    *,
    exchange_modal: bool = True,
    exchange_static: bool = True,
    exchange_frames: bool = True,
) -> dict[str, int]:
    """
    SAP2000 sonuçlarını CAD4 project.analysis_results ve frame_forces yapısına aktarır.
    Orijinal CAD4 sonucunu geri yükleme için project._cad4_backup_analysis altında saklar.
    """
    if project is None:
        raise ValueError("Aktif proje yok.")

    if not hasattr(project, "_cad4_backup_analysis"):
        project._cad4_backup_analysis = {
            "analysis_results": copy.deepcopy(getattr(project, "analysis_results", None)),
            "frame_forces": copy.deepcopy(frame_forces or {}),
        }

    res = getattr(bundle, "result", None) if bundle is not None else getattr(project, "analysis_results", None)
    if res is None:
        res = SimpleNamespace(
            K=np.zeros((0, 0)),
            fixed_dofs=[],
            stiffness=SimpleNamespace(frame_count=0, skipped=[]),
            static_results={},
            modal=None,
            mass=None,
            mesh=None,
            warnings=[],
        )
        project.analysis_results = res
        if bundle is not None:
            bundle.result = res

    uf = parser.unit_factors()
    mm = getattr(project, "math_model", None)
    stats = {"modal_modes": 0, "static_cases": 0, "frame_records": 0}

    # 1. Modal Exchange
    if exchange_modal:
        m_per = parser.get_table("Modal Periods And Frequencies")
        m_rat = parser.get_table("Modal Participating Mass Ratios")
        m_fac = parser.get_table("Modal Participation Factors")
        if not m_per.empty:
            periods = parser.to_float_series(m_per, "Period").dropna().to_numpy(dtype=float)
            freqs = (
                parser.to_float_series(m_per, "Frequency").dropna().to_numpy(dtype=float)
                if "Frequency" in m_per.columns
                else np.where(periods > 0, 1.0 / periods, 0.0)
            )
            n_m = len(periods)
            ux_pct = (
                parser.to_float_series(m_rat, "UX").fillna(0.0).to_numpy(dtype=float)[:n_m]
                if not m_rat.empty and "UX" in m_rat.columns
                else np.zeros(n_m)
            )
            uy_pct = (
                parser.to_float_series(m_rat, "UY").fillna(0.0).to_numpy(dtype=float)[:n_m]
                if not m_rat.empty and "UY" in m_rat.columns
                else np.zeros(n_m)
            )
            uz_pct = (
                parser.to_float_series(m_rat, "UZ").fillna(0.0).to_numpy(dtype=float)[:n_m]
                if not m_rat.empty and "UZ" in m_rat.columns
                else np.zeros(n_m)
            )
            gx = (
                parser.to_float_series(m_fac, "UX").fillna(0.0).to_numpy(dtype=float)[:n_m]
                if not m_fac.empty and "UX" in m_fac.columns
                else np.zeros(n_m)
            )
            gy = (
                parser.to_float_series(m_fac, "UY").fillna(0.0).to_numpy(dtype=float)[:n_m]
                if not m_fac.empty and "UY" in m_fac.columns
                else np.zeros(n_m)
            )
            gz = (
                parser.to_float_series(m_fac, "UZ").fillna(0.0).to_numpy(dtype=float)[:n_m]
                if not m_fac.empty and "UZ" in m_fac.columns
                else np.zeros(n_m)
            )

            existing_modal = getattr(res, "modal", None)
            tot_mx = float(getattr(existing_modal, "total_mass_x", 100.0)) or 100.0
            tot_my = float(getattr(existing_modal, "total_mass_y", 100.0)) or 100.0
            tot_mz = float(getattr(existing_modal, "total_mass_z", 100.0)) or 100.0

            res.modal = SimpleNamespace(
                n_modes=n_m,
                periods=periods,
                frequencies=freqs,
                participation_factor_x=gx,
                participation_factor_y=gy,
                participation_factor_z=gz,
                effective_mass_x=(ux_pct / 100.0) * tot_mx,
                effective_mass_y=(uy_pct / 100.0) * tot_my,
                effective_mass_z=(uz_pct / 100.0) * tot_mz,
                total_mass_x=tot_mx,
                total_mass_y=tot_my,
                total_mass_z=tot_mz,
            )
            stats["modal_modes"] = n_m

    # 2. Statik Düğüm Deplasman & Reaksiyon Exchange
    if exchange_static:
        if getattr(res, "static_results", None) is None:
            res.static_results = {}
        disp_df = parser.get_table("Joint Displacements")
        reac_df = parser.get_table("Joint Reactions")

        label_to_uid: dict[str, str] = {}
        if mm is not None:
            for uid, node in getattr(mm, "nodes", {}).items():
                lbl = str(getattr(node, "label", "")).strip()
                if lbl:
                    label_to_uid[lbl] = str(uid)
                label_to_uid[str(uid)] = str(uid)

        for case_name in discover_sap2000_cases(parser):
            sub_d = _filter_case(disp_df, case_name)
            sub_r = _filter_case(reac_df, case_name)
            if sub_d.empty and sub_r.empty:
                continue

            node_disp: dict[str, np.ndarray] = {}
            disp_list: list[np.ndarray] = []
            if not sub_d.empty and "Joint" in sub_d.columns:
                cols = [parser.to_float_series(sub_d, c).fillna(0.0).to_numpy() for c in ("U1", "U2", "U3", "R1", "R2", "R3")]
                for i, jt in enumerate(sub_d["Joint"].astype(str).str.strip()):
                    key = label_to_uid.get(jt, jt)
                    vec = np.array(
                        [
                            cols[0][i] * uf["length"],
                            cols[1][i] * uf["length"],
                            cols[2][i] * uf["length"],
                            cols[3][i],
                            cols[4][i],
                            cols[5][i],
                        ],
                        dtype=float,
                    )
                    node_disp[key] = vec
                    disp_list.append(vec)

            node_reac: dict[str, np.ndarray] = {}
            reac_list: list[np.ndarray] = []
            if not sub_r.empty and "Joint" in sub_r.columns:
                cols = [parser.to_float_series(sub_r, c).fillna(0.0).to_numpy() for c in ("F1", "F2", "F3", "M1", "M2", "M3")]
                for i, jt in enumerate(sub_r["Joint"].astype(str).str.strip()):
                    key = label_to_uid.get(jt, jt)
                    vec = np.array(
                        [
                            cols[0][i] * uf["force"],
                            cols[1][i] * uf["force"],
                            cols[2][i] * uf["force"],
                            cols[3][i] * uf["moment"],
                            cols[4][i] * uf["moment"],
                            cols[5][i] * uf["moment"],
                        ],
                        dtype=float,
                    )
                    node_reac[key] = vec
                    reac_list.append(vec)

            u_flat = np.concatenate(disp_list) if disp_list else np.zeros(6, dtype=float)
            r_flat = np.concatenate(reac_list) if reac_list else np.zeros(6, dtype=float)
            existing_case = res.static_results.get(case_name)
            applied_f = (
                getattr(existing_case, "applied_forces", -r_flat)
                if existing_case is not None
                else -r_flat
            )

            res.static_results[case_name] = SimpleNamespace(
                displacements=u_flat,
                applied_forces=applied_f,
                reactions=r_flat,
                node_displacements=node_disp,
                node_reactions=node_reac,
            )
            stats["static_cases"] += 1

    # 3. Çubuk İç Kuvvetleri Exchange
    if exchange_frames and frame_forces is not None:
        ff_df = parser.get_table("Element Forces - Frames")
        if not ff_df.empty and "Frame" in ff_df.columns and mm is not None:
            label_to_frame: dict[str, tuple[int, Any]] = {}
            for uid, fr in getattr(mm, "frames", {}).items():
                lbl = str(getattr(fr, "label", "")).strip()
                if lbl:
                    label_to_frame[lbl] = (int(uid), fr)
                label_to_frame[str(uid)] = (int(uid), fr)

            for case_name in discover_sap2000_cases(parser):
                sub_ff = _filter_case(ff_df, case_name)
                if sub_ff.empty:
                    continue
                case_dict = frame_forces.setdefault(case_name, {})

                sta_arr = parser.to_float_series(sub_ff, "Station").fillna(0.0).to_numpy() * uf["length"]
                p_arr = parser.to_float_series(sub_ff, "P").fillna(0.0).to_numpy() * uf["force"]
                v2_arr = parser.to_float_series(sub_ff, "V2").fillna(0.0).to_numpy() * uf["force"]
                v3_arr = parser.to_float_series(sub_ff, "V3").fillna(0.0).to_numpy() * uf["force"]
                t_arr = parser.to_float_series(sub_ff, "T").fillna(0.0).to_numpy() * uf["moment"]
                m2_arr = parser.to_float_series(sub_ff, "M2").fillna(0.0).to_numpy() * uf["moment"]
                m3_arr = parser.to_float_series(sub_ff, "M3").fillna(0.0).to_numpy() * uf["moment"]

                grouped: dict[str, list[int]] = {}
                for idx, fr_lbl in enumerate(sub_ff["Frame"].astype(str).str.strip()):
                    grouped.setdefault(fr_lbl, []).append(idx)

                for fr_lbl, idxs in grouped.items():
                    if fr_lbl not in label_to_frame:
                        continue
                    uid, fr_obj = label_to_frame[fr_lbl]
                    length = float(fr_obj.get_length()) if hasattr(fr_obj, "get_length") else max(float(sta_arr[idxs[-1]]), 1.0)
                    stations = []
                    for i in idxs:
                        x_mm = float(sta_arr[i])
                        stations.append(
                            SimpleNamespace(
                                ratio=(x_mm / length) if length > 0 else 0.0,
                                x=x_mm,
                                N=float(p_arr[i]),
                                V2=float(v2_arr[i]),
                                V3=float(v3_arr[i]),
                                T=float(t_arr[i]),
                                M2=float(m2_arr[i]),
                                M3=float(m3_arr[i]),
                            )
                        )
                    stations.sort(key=lambda s: s.x)
                    first_s, last_s = stations[0], stations[-1]
                    end_i = np.array([first_s.N, first_s.V2, first_s.V3, first_s.T, first_s.M2, first_s.M3], dtype=float)
                    end_j = np.array([last_s.N, last_s.V2, last_s.V3, last_s.T, last_s.M2, last_s.M3], dtype=float)

                    case_dict[uid] = FrameForceResult(
                        frame_id=uid,
                        label=fr_lbl,
                        length=length,
                        end_i=end_i,
                        end_j=end_j,
                        stations=stations,
                    )
                    stats["frame_records"] += 1

    return stats


def restore_cad4_analysis_backup(project: Any, bundle: Any | None, frame_forces: dict[str, dict[int, FrameForceResult]] | None) -> bool:
    backup = getattr(project, "_cad4_backup_analysis", None) if project is not None else None
    if not backup:
        return False
    project.analysis_results = copy.deepcopy(backup.get("analysis_results"))
    if bundle is not None:
        bundle.result = project.analysis_results
    if frame_forces is not None:
        frame_forces.clear()
        frame_forces.update(copy.deepcopy(backup.get("frame_forces", {})))
    return True