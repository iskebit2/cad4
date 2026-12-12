from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

# ---------------------------------------------------------------------------
# Opsiyonel bağımlılıklar (yoksa modül yine import edilebilir)
# ---------------------------------------------------------------------------
try:
    import app.commands as cmd
    from app.cad_app import CadApp
    from app.services.analysis_services import AnalysisService
    _CAD4_AVAILABLE = True
except ImportError:
    _CAD4_AVAILABLE = False

try:
    from tools.s2k.s2resultparser import S2ResultParser
    _S2K_AVAILABLE = True
except ImportError:
    _S2K_AVAILABLE = False

# core.units'ten g sabiti (varsa); yoksa fallback
try:
    from core.units import G_M_S2, MEGAGRAM
except ImportError:
    G_M_S2 = 9.80665
    MEGAGRAM = 1000.0


# =============================================================================
# 1. KONFİGÜRASYON
# =============================================================================

@dataclass
class ComparisonConfig:
    """Karşılaştırma parametreleri. Başka dosya için sadece burayı değiştir."""

    file_path: str = r"D:\SAP\simple3\model.cd4"
    mats_dir: str = r"D:\SAP\simple3"
    prefix: str = "simple_steel3"

    # Analiz parametreleri
    n_live: float = 0.3
    n_modes: int = 12
    run_static: bool = True
    run_modal: bool = True
    run_spectral: bool = False
    run_takeoff: bool = True
    use_shear_deform: bool = True
    recover_forces: bool = True
    include_design_combos: bool = True
    ensure_seismic: bool = True

    # Karşılaştırma kontrolü
    max_modal_modes: int = 12          # modal tabloda gösterilecek mod sayısı
    max_joint_rows: int = 10           # düğüm kütlesi tablosunda satır sayısı

    @property
    def sap_results_txt(self) -> Path:
        """SAP2000 sonuç .txt yolu: {mats_dir}/{prefix}.txt"""
        return Path(self.mats_dir) / f"{self.prefix}.txt"


# =============================================================================
# 2. YARDIMCILAR
# =============================================================================
def _as_list(value: Any) -> list:
    """numpy array, list, tuple, None → güvenli Python list."""
    if value is None:
        return []
    if isinstance(value, np.ndarray):
        return value.ravel().tolist()
    if isinstance(value, (list, tuple)):
        return list(value)
    try:
        return list(value)
    except TypeError:
        return []
    
def _print_header(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def _print_kv(label: str, value: Any, width: int = 38) -> None:
    print(f"  {label:<{width}s}: {value}")


def _print_subtitle(title: str) -> None:
    print(f"\n--- {title} ---")

def _safe_float(value: Any, default: float = 0.0) -> float:
    """
    SAP .txt'den gelen değeri güvenle float'a çevirir.
    - Birleşik string ('0.002044 -0.075532') → ilk token
    - Boş/NA/None → default
    - Sayı → float
    """
    if value is None:
        return default
    if isinstance(value, (int, float)):
        v = float(value)
        return v if np.isfinite(v) else default
    s = str(value).strip()
    if not s or s.upper() in {"NA", "N/A", "<NA>", "NONE", "-"}:
        return default
    # Boşlukla ayrılmış birden fazla token varsa ilkini al
    token = s.replace(",", ".").split()[0]
    try:
        v = float(token)
        return v if np.isfinite(v) else default
    except (ValueError, TypeError):
        return default

def _fmt_or_na(value: Any, fmt: str = ".6g") -> str:
    try:
        if value is None or (isinstance(value, float) and not np.isfinite(value)):
            return "N/A"
        return format(float(value), fmt)
    except (TypeError, ValueError):
        return str(value)


def _safe_ratio(a: float, b: float) -> float:
    return a / b if b else float("nan")


# =============================================================================
# 3. SAP2000 .txt PARSER'LARI
# =============================================================================

def _load_s2k_txt(file_path: str | Path) -> Any:
    if not _S2K_AVAILABLE:
        raise ImportError("S2ResultParser mevcut değil (tools.s2k.s2resultparser).")
    return S2ResultParser(str(file_path))


def _parse_sap_modal(txt: Any) -> dict[str, list[float]]:
    out = {"periods": [], "frequencies": [], "eigenvalues": []}
    table = "Modal Periods And Frequencies"
    if table not in txt.tables:
        return out
    df = txt.tables[table]
    for key, col in (("periods", "Period"),
                     ("frequencies", "Frequency"),
                     ("eigenvalues", "Eigenvalue")):
        if col in df.columns:
            out[key] = [_safe_float(x, default=float("nan")) for x in df[col].tolist()]
    return out


def _parse_sap_joint_masses(txt: Any) -> dict[str, float]:
    table = "Assembled Joint Masses"
    if table not in txt.tables:
        return {}
    df = txt.tables[table]
    if "Joint" not in df.columns or "U1" not in df.columns:
        return {}
    out: dict[str, float] = {}
    for _, row in df.iterrows():
        jid = str(row["Joint"]).strip()
        if not jid or jid.upper() in {"NA", "<NA>"}:
            continue
        raw = _safe_float(row.get("U1", 0.0), default=0.0)
        if raw <= 0:
            continue
        out[jid] = raw * 1000.0 / G_M_S2   # kN → kg
    return out


def _parse_sap_base_reactions(txt: Any, case: str = "DEAD") -> dict[str, float]:
    table = "Base Reactions"
    if table not in txt.tables:
        return {}
    df = txt.tables[table]
    if "OutputCase" not in df.columns:
        return {}
    sub = df[df["OutputCase"] == case]
    if sub.empty:
        return {}
    row = sub.iloc[0]
    keys = ("GlobalFX", "GlobalFY", "GlobalFZ",
            "GlobalMX", "GlobalMY", "GlobalMZ")
    return {
        k: _safe_float(row.get(k, float("nan")), default=float("nan"))
        for k in keys
    }


def _parse_sap_joint_displacements(txt: Any, case: str = "DEAD") -> dict[str, dict[str, float]]:
    table = "Joint Displacements"
    if table not in txt.tables:
        return {}
    df = txt.tables[table]
    if "OutputCase" not in df.columns or "Joint" not in df.columns:
        return {}
    sub = df[df["OutputCase"] == case]
    out: dict[str, dict[str, float]] = {}
    for _, row in sub.iterrows():
        jid = str(row["Joint"]).strip()
        if not jid or jid.upper() in {"NA", "<NA>"}:
            continue
        out[jid] = {
            k: _safe_float(row.get(k, 0.0), default=0.0)
            for k in ("U1", "U2", "U3", "R1", "R2", "R3")
        }
    return out


def _parse_sap_frame_forces(txt: Any, case: str = "DEAD") -> dict[tuple[int, float], dict[str, float]]:
    table = "Element Forces - Frames"
    if table not in txt.tables:
        return {}
    df = txt.tables[table]
    if "OutputCase" not in df.columns or "Frame" not in df.columns:
        return {}
    sub = df[df["OutputCase"] == case]
    out: dict[tuple[int, float], dict[str, float]] = {}
    for _, row in sub.iterrows():
        try:
            fid = int(float(str(row["Frame"]).strip().split()[0]))
        except (TypeError, ValueError):
            continue
        st = _safe_float(row.get("Station", 0.0), default=0.0)
        out[(fid, st)] = {
            k: _safe_float(row.get(k, 0.0), default=0.0)
            for k in ("P", "V2", "V3", "T", "M2", "M3")
        }
    return out


def _parse_sap_material_list(txt: Any) -> dict[str, dict[str, float]]:
    table = "Material List 1 - By Object Type"
    if table not in txt.tables:
        return {}
    df = txt.tables[table]
    if "ObjectType" not in df.columns:
        return {}
    out: dict[str, dict[str, float]] = {}
    for _, row in df.iterrows():
        otype = str(row["ObjectType"]).strip()
        if not otype or otype.upper() in {"NA", "<NA>"}:
            continue
        mat = str(row.get("Material", "?")).strip()
        w = _safe_float(row.get("TotalWeight", 0.0), default=0.0)
        if w <= 0:
            continue
        out.setdefault(otype, {})[mat] = w
    return out


def _parse_sap_modal_participation(txt: Any) -> dict[str, list[float]]:
    table = "Modal Participating Mass Ratios"
    if table not in txt.tables:
        return {}
    df = txt.tables[table]
    out: dict[str, list[float]] = {}
    for col in ("UX", "UY", "UZ", "RX", "RY", "RZ", "SumUX", "SumUY"):
        if col in df.columns:
            out[col] = [_safe_float(x, default=float("nan")) for x in df[col].tolist()]
    return out


def _parse_sap_joint_restraints(txt: Any) -> list[str]:
    table = "Joint Restraint Assignments"
    if table not in txt.tables:
        return []
    df = txt.tables[table]
    if "Joint" not in df.columns:
        return []
    return [str(x).strip() for x in df["Joint"].tolist()]


def parse_sap_txt(file_path: str | Path) -> dict[str, Any]:
    """Tüm .txt tablolarını tek dict'te topla."""
    txt = _load_s2k_txt(file_path)
    return {
        "tables": list(txt.tables.keys()),
        "modal": _parse_sap_modal(txt),
        "joint_masses_kg": _parse_sap_joint_masses(txt),
        "base_reactions_dead": _parse_sap_base_reactions(txt, "DEAD"),
        "joint_displacements_dead": _parse_sap_joint_displacements(txt, "DEAD"),
        "frame_forces_dead": _parse_sap_frame_forces(txt, "DEAD"),
        "material_list": _parse_sap_material_list(txt),
        "modal_participation": _parse_sap_modal_participation(txt),
        "joint_restraints": _parse_sap_joint_restraints(txt),
    }


# =============================================================================
# 4. cad4 HEADLESS YÜKLEME
# =============================================================================

def get_headless_app(width: int = 1280, height: int = 800) -> "CadApp":
    if not _CAD4_AVAILABLE:
        raise ImportError("cad4 modülleri bulunamadı (app.commands, app.cad_app, ...)")
    app = CadApp(width=width, height=height)
    if getattr(app, "analysis_service", None) is None:
        app.analysis_service = AnalysisService(app)
    return app


def load_and_analyze(
    file_path: str,
    cfg: ComparisonConfig,
    app: "CadApp | None" = None,
):
    if app is None:
        app = get_headless_app()
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"cad4 dosyası bulunamadı: {path}")

    ext = path.suffix.lower()
    if ext == ".cd4":
        res = app.execute_command(cmd.OpenProject(path=str(path)))
    elif ext == ".s2k":
        res = app.execute_command(cmd.ImportS2K(path=str(path)))
    else:
        raise ValueError(f"Desteklenmeyen uzantı: {ext}")

    if not getattr(res, "handled", False) or getattr(res, "level", "") == "error":
        raise RuntimeError(f"Dosya yükleme hatası: {getattr(res, 'message', '?')}")

    svc: AnalysisService = app.analysis_service
    svc.configure(
        n_live=cfg.n_live,
        n_modes=cfg.n_modes,
        run_static=cfg.run_static,
        run_modal=cfg.run_modal,
        run_spectral=cfg.run_spectral,
        run_takeoff=cfg.run_takeoff,
        use_shear_deform=cfg.use_shear_deform,
        recover_forces=cfg.recover_forces,
        include_design_combos=cfg.include_design_combos,
    )
    bundle, forces = svc.execute_analysis(ensure_seismic=cfg.ensure_seismic)
    return app, bundle, forces


# =============================================================================
# 5. YAZDIRMA / KARŞILAŞTIRMA BÖLÜMLERİ
# =============================================================================

def print_sap_txt_summary(sap_txt: dict[str, Any], cfg: ComparisonConfig) -> None:
    _print_header("SAP2000 .txt ÖZETİ")
    _print_kv("Dosya", cfg.sap_results_txt)
    _print_kv("Tablo sayısı", len(sap_txt["tables"]))
    _print_kv("Modal mod sayısı", len(sap_txt["modal"]["periods"]))
    _print_kv("Düğüm kütlesi sayısı", len(sap_txt["joint_masses_kg"]))
    _print_kv("Malzeme listesi tipleri", list(sap_txt["material_list"].keys()))
    _print_kv("Mesnet düğümleri", len(sap_txt["joint_restraints"]))


def print_cad4_summary(app: Any, bundle: Any) -> None:
    _print_header("cad4 ANALİZ ÖZETİ")
    _print_kv("Proje", app.current_project)
    if bundle.result:
        _print_kv("Statik durumlar", list(bundle.result.static_results.keys())[:5])
        if bundle.result.modal:
            _print_kv("Modal mod sayısı", bundle.result.modal.n_modes)
        asm = getattr(bundle.result, "mass", None)
        if asm is not None:
            _print_kv("total_self_kg", f"{asm.total_self_kg:.3f}")
            _print_kv("total_dead_kg", f"{asm.total_dead_kg:.3f}")
            _print_kv("total_live_kg", f"{asm.total_live_kg:.3f}")
    if bundle.takeoff:
        _print_kv("Toplam kütle (takeoff, kg)", f"{bundle.takeoff.total_mass_kg:.3f}")


def compare_modal_periods(sap_txt: dict[str, Any], cad: Any, cfg: ComparisonConfig) -> None:
    _print_header("A) MODAL PERİYOTLAR (.txt vs cad4)")
    sap_p = _as_list(sap_txt["modal"].get("periods"))
    if not sap_p:
        print("  [UYARI] SAP modal periyot yok.")
        return
    modal = getattr(cad, "modal", None)
    cad_p = _as_list(getattr(modal, "periods", None)) if modal is not None else []
    if not cad_p:
        print("  [UYARI] cad4 modal periyot yok.")
        return

    n = min(len(sap_p), len(cad_p), cfg.max_modal_modes)
    print(f"  {'Mod':>3} | {'T_cad (s)':>11} | {'T_sap (s)':>11} | "
          f"{'T_sap/T_cad':>12} | {'f_cad (Hz)':>11} | {'f_sap (Hz)':>11}")
    print("  " + "-" * 74)
    ratios = []
    for i in range(n):
        tc = float(cad_p[i])
        ts = float(sap_p[i])
        fc = 1.0 / tc if tc else float("nan")
        fs = 1.0 / ts if ts else float("nan")
        r = _safe_ratio(ts, tc)
        ratios.append(r)
        print(f"  {i+1:3d} | {tc:11.6f} | {ts:11.6f} | {r:12.4f} | "
              f"{fc:11.6f} | {fs:11.6f}")

    if ratios:
        arr = np.array(ratios, dtype=float)
        arr = arr[np.isfinite(arr)]
        if arr.size:
            _print_subtitle("Oran istatistiği (T_sap/T_cad)")
            _print_kv("ortalama", f"{arr.mean():.4f}")
            _print_kv("std", f"{arr.std():.4f}")
            _print_kv("min/max", f"{arr.min():.4f} / {arr.max():.4f}")


def compare_joint_masses(sap_txt: dict[str, Any], bundle: Any, cfg: ComparisonConfig) -> None:
    _print_header("B) DÜĞÜM KÜTLELERİ (.txt vs cad4)")
    sap_kg = sap_txt["joint_masses_kg"]
    if not sap_kg:
        print("  [UYARI] SAP 'Assembled Joint Masses' yok.")
        return
    asm = getattr(bundle.result, "mass", None)
    cad_m = getattr(asm, "node_masses", {}) or {}

    sap_total = sum(sap_kg.values())
    cad_total = sum(cad_m.values()) if cad_m else 0.0

    _print_kv("SAP düğüm sayısı", len(sap_kg))
    _print_kv("cad4 düğüm sayısı", len(cad_m))
    _print_kv("SAP toplam (kN→kg)", f"{sap_total:.3f}")
    _print_kv("cad4 toplam kg", f"{cad_total:.3f}")
    _print_kv("Oran (sap/cad)", f"{_safe_ratio(sap_total, cad_total):.4f}")

    _print_subtitle(f"İlk {cfg.max_joint_rows} düğüm")
    print(f"  {'Joint':>8} | {'SAP kg':>10} | {'cad4 kg':>10} | {'Oran':>8}")
    print("  " + "-" * 44)
    for jid in list(sap_kg.keys())[: cfg.max_joint_rows]:
        s = sap_kg[jid]
        c = cad_m.get(jid, 0.0)
        print(f"  {jid:>8} | {s:10.3f} | {c:10.3f} | {_safe_ratio(s, c):8.3f}")


def compare_base_reactions(sap_txt: dict[str, Any], cad: Any) -> None:
    _print_header("C) TABAN REAKSİYONLARI — DEAD (.txt vs cad4)")
    sap_br = sap_txt["base_reactions_dead"]
    if not sap_br:
        print("  [UYARI] SAP DEAD base reactions yok.")
        return
    dead = (getattr(cad, "static_results", {}) or {}).get("DEAD")
    if dead is None:
        print("  [UYARI] cad4 DEAD statik sonucu yok.")
        return
    cad_R = np.asarray(getattr(dead, "sum_R", []), dtype=float)
    if cad_R.size < 6:
        print("  [UYARI] cad4 sum_R eksik.")
        return

    sap_keys = ("GlobalFX", "GlobalFY", "GlobalFZ",
                "GlobalMX", "GlobalMY", "GlobalMZ")
    cad_names = ("Fx", "Fy", "Fz", "Mx", "My", "Mz")
    print(f"  {'Bileşen':>8} | {'SAP':>14} | {'cad4':>14} | {'Fark %':>10}")
    print("  " + "-" * 56)
    for i, (ks, kc) in enumerate(zip(sap_keys, cad_names)):
        s = sap_br.get(ks, float("nan"))
        c = float(cad_R[i])
        diff = (s - c) / c * 100.0 if c else float("nan")
        print(f"  {kc:>8} | {s:14.5e} | {c:14.5e} | {diff:9.4f}%")


def compare_steel_weight(sap_txt: dict[str, Any], bundle: Any) -> None:
    _print_header("D) ÇELİK AĞIRLIĞI (.txt Material List vs cad4)")
    mat_list = sap_txt["material_list"]
    if not mat_list:
        print("  [UYARI] SAP Material List yok.")
        return
    frame_w = mat_list.get("Frame", {})
    total_w_N = sum(frame_w.values())
    total_mass_kg = total_w_N / G_M_S2

    _print_kv("SAP TotalWeight (N)", f"{total_w_N:.3f}")
    _print_kv("SAP kütle (kg, /g)", f"{total_mass_kg:.3f}")
    for mat, w in frame_w.items():
        _print_kv(f"  - {mat} (N)", f"{w:.3f}")

    asm = getattr(bundle.result, "mass", None)
    if asm is None:
        return
    _print_kv("cad4 total_self_kg", f"{asm.total_self_kg:.3f}")
    _print_kv("Oran (SAP/cad4_self)",
              f"{_safe_ratio(total_mass_kg, asm.total_self_kg):.6f}  ← ~1.0 olmalı")


def compare_mass_breakdown(bundle: Any) -> None:
    _print_header("E) KÜTLE KIRILIMI (cad4)")
    asm = getattr(bundle.result, "mass", None)
    if asm is None:
        print("  [UYARI] cad4 mass sonucu yok.")
        return
    _print_kv("total_self_kg", f"{asm.total_self_kg:.3f}")
    _print_kv("total_dead_kg", f"{asm.total_dead_kg:.3f}")
    _print_kv("total_live_kg", f"{asm.total_live_kg:.3f}")
    _print_kv("n_live", f"{asm.n_live:.3f}")

    by_src: dict[str, float] = {}
    for c in asm.contributions:
        by_src[c.source_type] = by_src.get(c.source_type, 0.0) + c.mass_kg
    if by_src:
        _print_subtitle("Kaynak bazlı (ham kg, factor'süz)")
        for k, v in by_src.items():
            _print_kv(k, f"{v:.3f} kg")


def compare_modal_participation(sap_txt: dict[str, Any], cad: Any, cfg: ComparisonConfig) -> None:
    _print_header("F) MOD KATILIM ORANLARI (.txt vs cad4)")
    part = sap_txt["modal_participation"]
    if not part:
        print("  [UYARI] SAP modal participation yok.")
        return
    n = min(len(part.get("UX", [])), cfg.max_modal_modes)
    print(f"  SAP ilk {n} mod:")
    for i in range(n):
        vals = [part.get(k, [0.0] * n)[i]
                for k in ("UX", "UY", "UZ", "RX", "RY", "RZ")]
        print(f"    Mod {i+1:2d}: " + " ".join(
            f"{k}={v:.4f}" for k, v in
            zip(("UX", "UY", "UZ", "RX", "RY", "RZ"), vals)))
    modal = getattr(cad, "modal", None)
    if modal is None or not hasattr(modal, "mass_participation"):
        print("  [BİLGİ] cad4'te modal.mass_participation alanı yok.")


def compare_joint_displacements(sap_txt: dict[str, Any], cad: Any) -> None:
    _print_header("G) DÜĞÜM DEPLASMANLARI — DEAD (.txt vs cad4)")
    sap_d = sap_txt["joint_displacements_dead"]
    if not sap_d:
        print("  [UYARI] SAP DEAD joint displacements yok.")
        return
    dead = (getattr(cad, "static_results", {}) or {}).get("DEAD")
    if dead is None:
        print("  [UYARI] cad4 DEAD yok.")
        return
    disp = np.asarray(getattr(dead, "displacements", []), dtype=float)
    sap_max = max((abs(v) for d in sap_d.values() for v in d.values()), default=0.0)
    cad_max = float(np.max(np.abs(disp))) if disp.size else 0.0

    _print_kv("SAP düğüm sayısı", len(sap_d))
    _print_kv("SAP max |disp| (mm)", f"{sap_max:.6e}")
    _print_kv("cad4 max |disp| (mm)", f"{cad_max:.6e}")
    _print_kv("Oran (sap/cad)", f"{_safe_ratio(sap_max, cad_max):.4f}")


def compare_frame_forces(sap_txt: dict[str, Any], forces: dict[str, Any]) -> None:
    _print_header("H) ÇUBUK KUVVETLERİ — DEAD (.txt vs cad4)")
    sap_ff = sap_txt["frame_forces_dead"]
    if not sap_ff:
        print("  [UYARI] SAP DEAD frame forces yok.")
        return
    cad_ff = (forces or {}).get("DEAD")
    if not cad_ff:
        print("  [UYARI] cad4 DEAD frame forces yok.")
        return
    _print_kv("SAP frame-station sayısı", len(sap_ff))
    _print_kv("cad4 DEAD tipi", type(cad_ff).__name__)
    for (fid, st), vals in list(sap_ff.items())[:3]:
        print(f"\n  SAP Frame {fid} @ station={st}:")
        for k, v in vals.items():
            print(f"    {k} = {v:.4e}")


def compare_dof_and_restraints(sap_txt: dict[str, Any], cad: Any) -> None:
    _print_header("I) DOF & MESNET KARŞILAŞTIRMASI")
    sap_restr = sap_txt["joint_restraints"]
    n_total_cad = int(cad.K.shape[0]) if hasattr(cad.K, "shape") else 0
    n_fixed_cad = len(cad.fixed_dofs) if getattr(cad, "fixed_dofs", None) is not None else 0

    _print_kv("SAP mesnet düğüm sayısı", len(sap_restr))
    _print_kv("SAP mesnet düğümleri", sap_restr[:6])
    _print_kv("cad4 total DOF", n_total_cad)
    _print_kv("cad4 fixed DOF", n_fixed_cad)
    _print_kv("cad4 free DOF", n_total_cad - n_fixed_cad)
    if len(sap_restr):
        _print_kv("SAP × 6 vs cad4 fixed",
                  f"{len(sap_restr) * 6} vs {n_fixed_cad}  ← uyuşmalı")


def print_model_info(app: Any) -> None:
    _print_header("J) cad4 MODEL BİLGİSİ")
    proj = app.current_project
    mm = getattr(proj, "math_model", None)
    if mm is None:
        print("  [UYARI] math_model yok.")
        return
    _print_kv("unit_system", getattr(proj, "unit_system", None))
    _print_kv("Nodes / Frames / Areas / Links",
              f"{len(mm.nodes)} / {len(mm.frames)} / "
              f"{len(mm.areas)} / {len(mm.links)}")
    for attr in ("constraint_definitions", "diaphragms", "load_patterns",
                 "load_cases", "combinations"):
        val = getattr(proj, attr, None)
        if val is not None and hasattr(val, "__len__"):
            _print_kv(f"proj.{attr}", f"len={len(val)}")


# =============================================================================
# 6. ORKESTRASYON
# =============================================================================

def run_comparison(cfg: ComparisonConfig) -> dict[str, Any]:
    """SAP2000 .txt ↔ cad4 tam karşılaştırma."""
    # 1) SAP .txt
    sap_txt_path = cfg.sap_results_txt
    if not sap_txt_path.is_file():
        raise FileNotFoundError(f"SAP .txt bulunamadı: {sap_txt_path}")
    sap_txt = parse_sap_txt(sap_txt_path)
    print_sap_txt_summary(sap_txt, cfg)

    # 2) cad4
    app, bundle, forces = load_and_analyze(cfg.file_path, cfg)
    print_cad4_summary(app, bundle)
    cad = bundle.result
    if cad is None:
        raise RuntimeError("cad4 analiz sonucu (bundle.result) boş.")

    # 3) Karşılaştırma bölümleri
    compare_modal_periods(sap_txt, cad, cfg)
    compare_joint_masses(sap_txt, bundle, cfg)
    compare_base_reactions(sap_txt, cad)
    compare_steel_weight(sap_txt, bundle)
    compare_mass_breakdown(bundle)
    compare_modal_participation(sap_txt, cad, cfg)
    compare_joint_displacements(sap_txt, cad)
    compare_frame_forces(sap_txt, forces)
    compare_dof_and_restraints(sap_txt, cad)
    print_model_info(app)

    # 4) Dönüş sözlüğü
    return {
        "app": app,
        "bundle": bundle,
        "forces": forces,
        "sap_txt": sap_txt,
        "cad": cad,
        "config": cfg,
    }


# =============================================================================
# 7. CLI
# =============================================================================

def parse_args() -> ComparisonConfig:
    parser = argparse.ArgumentParser(description="SAP2000 .txt vs cad4 karşılaştırma")
    parser.add_argument("--file", dest="file_path", default=ComparisonConfig.file_path)
    parser.add_argument("--mats-dir", dest="mats_dir", default=ComparisonConfig.mats_dir)
    parser.add_argument("--prefix", dest="prefix", default=ComparisonConfig.prefix)
    parser.add_argument("--n-modes", type=int, default=ComparisonConfig.n_modes)
    parser.add_argument("--no-modal", action="store_true")
    parser.add_argument("--no-static", action="store_true")
    parser.add_argument("--no-shear-deform", action="store_true")
    ns = parser.parse_args()
    return ComparisonConfig(
        file_path=ns.file_path,
        mats_dir=ns.mats_dir,
        prefix=ns.prefix,
        n_modes=ns.n_modes,
        run_modal=not ns.no_modal,
        run_static=not ns.no_static,
        use_shear_deform=not ns.no_shear_deform,
    )


def main(cfg: ComparisonConfig | None = None) -> None:
    cfg = cfg or parse_args()
    run_comparison(cfg)


if __name__ == "__main__":
    # Başka dosya için SADECE bu bloğu düzenle:
    CONFIG = ComparisonConfig(
        file_path=r"D:\SAP\simple3\model.cd4",
        mats_dir=r"D:\SAP\simple3",
        prefix="simple_steel3",     # → simple_steel3.txt otomatik
    )
    if len(sys.argv) > 1:
        main(parse_args())
    else:
        main(CONFIG)