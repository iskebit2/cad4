from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from scipy import sparse

# cad4 içe aktarımları (proje kökünde çalıştırılmalı)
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


# =============================================================================
# 1. KONFİGÜRASYON — tek satır değiştir, başka dosya karşılaştır
# =============================================================================

@dataclass
class ComparisonConfig:
    file_path: str = r"D:\SAP\simple3\model.cd4"
    mats_dir: str = r"D:\SAP\simple3"
    prefix: str = "simple_steel3"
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
    include_area_to_frame_mass: bool = False
    # Referans SAP periyotları (biliniyorsa; yoksa boş bırak)
    sap_reference_periods: list[float] = field(
        default_factory=lambda: [0.529675, 0.508015, 0.381554, 0.278617, 0.266743, 0.259067]
    )
    @property
    def sap_results_txt(self) -> Path:
        """SAP2000 sonuç .txt yolu: {mats_dir}/{prefix}.txt"""
        return Path(self.mats_dir) / f"{self.prefix}.txt"


# =============================================================================
# 2. SAP2000 MATRİS OKUYUCU (.TXA / .TXE / .TXK / .TXM)
# =============================================================================

@dataclass
class SapMatrixSet:
    case_name: str
    n_eq: int
    n_regular_joints: int
    n_master_joints: int
    n_constraint_eqs: int
    dof_map: dict[str, list[int]]
    K: sparse.csc_matrix
    M: sparse.csc_matrix

    def joint_diag_km(self, joint_label: str) -> dict[str, tuple[int, float, float]]:
        dofs = ("U1", "U2", "U3", "R1", "R2", "R3")
        eqs = self.dof_map.get(str(joint_label))
        if not eqs:
            return {}
        k_diag = self.K.diagonal()
        m_diag = self.M.diagonal()
        out: dict[str, tuple[int, float, float]] = {}
        for dof, eq in zip(dofs, eqs):
            if 0 < eq <= self.n_eq:
                idx = eq - 1
                out[dof] = (eq, float(k_diag[idx]), float(m_diag[idx]))
            else:
                out[dof] = (eq, 0.0, 0.0)
        return out

    def eq_to_joint_dof(self) -> dict[int, tuple[str, str]]:
        mapping: dict[int, tuple[str, str]] = {}
        for jid, eqs in self.dof_map.items():
            for dof, eq in zip(("U1", "U2", "U3", "R1", "R2", "R3"), eqs):
                if eq > 0:
                    mapping[eq] = (jid, dof)
        return mapping


def _parse_txa(txa_path: Path) -> dict[str, int | str]:
    text = txa_path.read_text(encoding="utf-8", errors="replace")
    m_case = re.search(r'for case:\s*"([^"]+)"', text)
    case_name = m_case.group(1) if m_case else ""

    def _find_int(pattern: str) -> int:
        m = re.search(pattern, text)
        return int(m.group(1)) if m else 0

    return {
        "case_name": case_name,
        "n_regular_joints": _find_int(r"number of regular joints\s*=\s*(\d+)"),
        "n_master_joints": _find_int(r"number of internal master joints\s*=\s*(\d+)"),
        "n_eq": _find_int(r"number of active equations\s*=\s*(\d+)"),
        "n_constraint_eqs": _find_int(r"number of constraint equations\s*=\s*(\d+)"),
    }


def _parse_int_or_zero(token: str) -> int:
    s = token.strip()
    if not s or s.upper() in {"NULL", "NONE", "N/A", "NA", "-"}:
        return 0
    try:
        return int(float(s))
    except ValueError:
        return 0


def _parse_txe(txe_path: Path) -> dict[str, list[int]]:
    dof_map: dict[str, list[int]] = {}
    current_joint: str | None = None
    acc: list[int] = []

    for raw_line in txe_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("Note:"):
            continue
        parts = raw_line.split("\t")
        first_col = parts[0].strip() if parts else ""
        rest_tokens = [p.strip() for p in parts[1:] if p.strip() != ""]

        if first_col:
            if current_joint is not None and len(acc) == 6:
                dof_map[current_joint] = acc
            current_joint = first_col
            acc = [_parse_int_or_zero(x) for x in rest_tokens]
        else:
            acc.extend(_parse_int_or_zero(x) for x in rest_tokens)

    if current_joint is not None and len(acc) == 6:
        dof_map[current_joint] = acc
    return dof_map


def _parse_lower_tri_matrix(path: Path, n_eq: int) -> sparse.csc_matrix:
    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []

    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("Note:"):
            continue
        parts = [p.strip() for p in line.split("\t") if p.strip() != ""]
        if len(parts) < 3:
            parts = line.split()
        if len(parts) < 3:
            continue
        try:
            r = int(parts[0]) - 1
            c = int(parts[1]) - 1
            v = float(parts[2])
        except ValueError:
            continue
        if 0 <= r < n_eq and 0 <= c < n_eq and v != 0.0:
            rows.append(r)
            cols.append(c)
            vals.append(v)

    lower = sparse.coo_matrix((vals, (rows, cols)), shape=(n_eq, n_eq), dtype=np.float64).tocsc()
    diag = sparse.diags(lower.diagonal(), format="csc")
    return (lower + lower.T - diag).tocsc()


def load_sap2000_matrices(folder: str | Path, prefix: str = "model4") -> SapMatrixSet:
    base = Path(folder)
    meta = _parse_txa(base / f"{prefix}.TXA")
    n_eq = int(meta["n_eq"])
    return SapMatrixSet(
        case_name=str(meta["case_name"]),
        n_eq=n_eq,
        n_regular_joints=int(meta["n_regular_joints"]),
        n_master_joints=int(meta["n_master_joints"]),
        n_constraint_eqs=int(meta["n_constraint_eqs"]),
        dof_map=_parse_txe(base / f"{prefix}.TXE"),
        K=_parse_lower_tri_matrix(base / f"{prefix}.TXK", n_eq),
        M=_parse_lower_tri_matrix(base / f"{prefix}.TXM", n_eq),
    )


# =============================================================================
# 3. cad4 HEADLESS YÜKLEME
# =============================================================================

def get_headless_app(width: int = 1280, height: int = 800) -> "CadApp":
    if not _CAD4_AVAILABLE:
        raise ImportError("cad4 modülleri bulunamadı (app.commands, app.cad_app, ...)")
    app = CadApp(width=width, height=height)
    if getattr(app, "analysis_service", None) is None:
        app.analysis_service = AnalysisService(app)
    return app


def load_and_analyze(file_path: str, cfg: ComparisonConfig, app: "CadApp | None" = None):
    if app is None:
        app = get_headless_app()
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Dosya bulunamadı: {path}")

    ext = path.suffix.lower()
    if ext == ".cd4":
        res = app.execute_command(cmd.OpenProject(path=str(path)))
    elif ext == ".s2k":
        res = app.execute_command(cmd.ImportS2K(path=str(path)))
    else:
        raise ValueError(f"Desteklenmeyen dosya uzantısı: {ext}")

    if not res.handled or res.level == "error":
        raise RuntimeError(f"Dosya yükleme hatası: {res.message}")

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
# 4. KARŞILAŞTIRMA YARDIMCILARI
# =============================================================================

def _to_dense(mat: Any) -> np.ndarray:
    """Sparse veya dense matrisi güvenli biçimde dense ndarray'e çevirir."""
    if sparse.issparse(mat):
        return mat.toarray()
    if hasattr(mat, "toarray"):          # scipy sparse benzeri
        return mat.toarray()
    return np.asarray(mat)


def _sparse_diag(mat: Any) -> np.ndarray:
    """Sparse veya dense matrisin diyagonalini ndarray olarak döner."""
    if hasattr(mat, "diagonal"):
        return np.asarray(mat.diagonal()).ravel()
    arr = np.asarray(mat)
    return np.diag(arr)


def _shape(mat: Any) -> tuple[int, ...]:
    """Sparse/dense fark etmeksizin matrisin şeklini döner."""
    if hasattr(mat, "shape"):
        return tuple(mat.shape)
    return tuple(np.asarray(mat).shape)


def _nnz(mat: Any) -> int:
    """Sparse/dense fark etmeksizin sıfır olmayan eleman sayısı."""
    if sparse.issparse(mat):
        return int(mat.nnz)
    return int(np.count_nonzero(np.asarray(mat)))


def _print_header(title: str) -> None:
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)


def _print_kv(label: str, value: Any) -> None:
    print(f"  {label:<40s}: {value}")


# =============================================================================
# 5. ANA RAPOR
# =============================================================================
def _parse_sap_txt_results(txt_path: Path) -> dict[str, list[float]]:
    """
    SAP2000 'Display → Show Tables' ile dışa aktarılan .txt dosyasından
    'Modal Periods And Frequencies' ve 'Base Reactions' tablolarını ayrıştırır.

    Beklenen format (SAP2000 tablo export, sekmeyle ayrılmış):
        Table: Modal Periods And Frequencies
        Case  Mode  Period  Frequency  CircFreq  Eigenvalue
        MODAL 1     0.529675  1.887  11.857  ...
        ...
    """
    out: dict[str, list[float]] = {"periods": [], "frequencies": []}
    if not txt_path.is_file():
        return out

    text = txt_path.read_text(encoding="utf-8", errors="replace")
    # "Table: Modal Periods And Frequencies" başlığını bul
    m = re.search(
        r"Table:\s*Modal Periods And Frequencies(.*?)(?:\n\s*\n|\Z)",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not m:
        return out
    block = m.group(1)

    for line in block.splitlines():
        line = line.strip()
        if not line or line.lower().startswith(("case", "table:", "note")):
            continue
        # Sekme veya çoklu boşlukla ayrılmış token'lar
        tokens = re.split(r"\t+|\s{2,}", line)
        tokens = [t.strip() for t in tokens if t.strip()]
        if len(tokens) < 4:
            continue
        # tokens: [Case, Mode, Period, Frequency, ...]
        try:
            period = float(tokens[2])
            freq = float(tokens[3])
        except (ValueError, IndexError):
            continue
        out["periods"].append(period)
        out["frequencies"].append(freq)
    return out

def print_s2k_reference(
    file_path: str,
    results_txt: str | Path | None = None,
) -> dict[str, list[float]]:
    
    _print_header("SAP2000 REFERANS TABLOLARI")
    print(f"  cad4 model          : {file_path}")

    parsed: dict[str, list[float]] = {"periods": [], "frequencies": []}

    # --- 1) .txt varsa: S2ResultParser dene, olmazsa regex fallback ---
    if results_txt is not None:
        txt_path = Path(results_txt)
        print(f"  SAP .txt sonuçları  : {txt_path}")
        if not txt_path.is_file():
            print(f"  [UYARI] .txt bulunamadı: {txt_path}")
        elif _S2K_AVAILABLE:
            try:
                p = S2ResultParser(str(txt_path))
                tables = list(p.tables.keys())
                print(f"  S2ResultParser tabloları: {tables[:8]}{' ...' if len(tables) > 8 else ''}")
                for table in ("Base Reactions", "Modal Periods And Frequencies"):
                    if table in tables:
                        print(f"\n--- {table} ---")
                        print(p.get_table(table))
                # periyotları S2ResultParser'dan çek
                if "Modal Periods And Frequencies" in tables:
                    df = p.get_table("Modal Periods And Frequencies")
                    if "Period" in df.columns:
                        parsed["periods"] = df["Period"].astype(float).tolist()
                        if "Frequency" in df.columns:
                            parsed["frequencies"] = df["Frequency"].astype(float).tolist()
            except Exception as exc:
                print(f"  [UYARI] S2ResultParser(.txt) başarısız: {exc}")

        # fallback: regex parser
        if not parsed["periods"]:
            parsed = _parse_sap_txt_results(txt_path)
            if parsed["periods"]:
                print("\n--- Modal Periods And Frequencies (regex parser) ---")
                for i, (t, f) in enumerate(zip(parsed["periods"], parsed["frequencies"]), 1):
                    print(f"  Mod {i:3d}: T={t:.6f} s | f={f:.6f} Hz")
            else:
                print("  [UYARI] .txt içinde modal tablo bulunamadı.")

    # --- 2) .cd4 üzerinde S2ResultParser (genelde boş, bilgi amaçlı) ---
    if _S2K_AVAILABLE:
        try:
            p = S2ResultParser(file_path)
            tables = list(p.tables.keys())
            if tables:
                print(f"\n  .cd4 içindeki tablolar: {tables[:8]}")
            else:
                print("  [BİLGİ] .cd4 içinde tablo yok (beklenen).")
        except Exception:
            pass  # sessiz geç — .cd4 zaten cad4 dosyası

    return parsed


def print_matrix_summary(sap: SapMatrixSet, cad: Any, cfg: ComparisonConfig) -> None:
    _print_header("1) MATRİS BOYUT & DİYAGONAL ÖZETİ")
    K_sap_d = _sparse_diag(sap.K)
    M_sap_d = _sparse_diag(sap.M)
    K_cad_d = _sparse_diag(cad.K)
    M_cad_d = _sparse_diag(cad.M)

    _print_kv("SAP2000 n_eq", sap.n_eq)
    _print_kv("cad4 K.shape", _shape(cad.K))               # FIX
    _print_kv("SAP2000 K nnz", _nnz(sap.K))
    _print_kv("cad4 K nnz", _nnz(cad.K))                    # FIX: sparse ise nnz
    _print_kv("SAP2000 K diag toplamı", f"{K_sap_d.sum():.6e}")
    _print_kv("cad4    K diag toplamı", f"{K_cad_d.sum():.6e}")
    _print_kv("K diag oranı (sap/cad)", f"{K_sap_d.sum() / K_cad_d.sum():.4e}")
    _print_kv("SAP2000 M diag toplamı", f"{M_sap_d.sum():.6e}")
    _print_kv("cad4    M diag toplamı", f"{M_cad_d.sum():.6e}")
    _print_kv("M diag oranı (sap/cad)", f"{M_sap_d.sum() / M_cad_d.sum():.4e}")

    ks_nz = K_sap_d[K_sap_d != 0]
    kc_nz = K_cad_d[K_cad_d != 0]
    ms_nz = M_sap_d[M_sap_d != 0]
    mc_nz = M_cad_d[M_cad_d != 0]
    _print_kv("K_sap nonzero min/med/max",
              f"{ks_nz.min():.3e} / {np.median(ks_nz):.3e} / {ks_nz.max():.3e}")
    _print_kv("K_cad nonzero min/med/max",
              f"{kc_nz.min():.3e} / {np.median(kc_nz):.3e} / {kc_nz.max():.3e}")
    if len(ms_nz) and len(mc_nz):
        _print_kv("M_sap nonzero min/med/max",
                  f"{ms_nz.min():.3e} / {np.median(ms_nz):.3e} / {ms_nz.max():.3e}")
        _print_kv("M_cad nonzero min/med/max",
                  f"{mc_nz.min():.3e} / {np.median(mc_nz):.3e} / {mc_nz.max():.3e}")


def print_dof_distribution(sap: SapMatrixSet, cad: Any) -> None:
    _print_header("2) SERBESTLİK DAĞILIMI (SAP2000 vs cad4)")
    dof_names = ("U1", "U2", "U3", "R1", "R2", "R3")
    sap_counts = {d: 0 for d in dof_names}
    for eqs in sap.dof_map.values():
        for d, eq in zip(dof_names, eqs):
            if eq > 0:
                sap_counts[d] += 1
    _print_kv("SAP2000 aktif DOF dağılımı", sap_counts)
    _print_kv("SAP2000 toplam aktif DOF", sum(sap_counts.values()))
    _print_kv("SAP2000 constraint eqs", sap.n_constraint_eqs)

    n_total_cad = _shape(cad.K)[0]                          # FIX
    n_fixed_cad = len(cad.fixed_dofs) if cad.fixed_dofs is not None else 0
    n_free_cad = n_total_cad - n_fixed_cad
    _print_kv("cad4 total DOF", n_total_cad)
    _print_kv("cad4 fixed DOF", n_fixed_cad)
    _print_kv("cad4 free DOF", n_free_cad)
    modal_dofs = getattr(cad.modal, "modal_dofs", None)
    _print_kv("cad4 modal_dofs", len(modal_dofs) if modal_dofs is not None else None)

    k_d = _sparse_diag(cad.K)
    m_d = _sparse_diag(cad.M)
    for idx, name in enumerate(("UX", "UY", "UZ", "RX", "RY", "RZ")):
        _print_kv(f"cad4 {name} K_mean/M_mean",
                  f"{np.mean(k_d[idx::6]):.3e} / {np.mean(m_d[idx::6]):.3e}")


def print_modal_comparison(cad: Any, cfg: ComparisonConfig) -> None:
    _print_header("3) MODAL KARŞILAŞTIRMA")
    modal = getattr(cad, "modal", None)
    if modal is None:
        print("  [UYARI] cad4 modal sonucu yok.")
        return
    periods = getattr(modal, "periods", None)
    freqs = getattr(modal, "frequencies", None)
    if periods is None:
        print("  [UYARI] cad4 periyotları yok.")
        return
    periods = np.asarray(periods, dtype=float)
    print(f"  cad4 mod sayısı: {len(periods)}")
    sap_t = np.asarray(cfg.sap_reference_periods, dtype=float)

    n_cmp = min(len(periods), len(sap_t), 6)
    print(f"\n  {'Mod':>3} | {'T_cad (s)':>11} | {'T_sap (s)':>11} | {'oran (sap/cad)':>14} | {'w2_sap/w2_cad':>14}")
    print("  " + "-" * 68)
    for i in range(n_cmp):
        t_cad = periods[i]
        t_sap = sap_t[i]
        ratio_t = t_sap / t_cad if t_cad else np.nan
        w2_cad = (2.0 * np.pi / t_cad) ** 2 if t_cad else np.nan
        w2_sap = (2.0 * np.pi / t_sap) ** 2 if t_sap else np.nan
        
        ratio_w2 = w2_sap / w2_cad if w2_cad else np.nan
        print(f"  {i+1:3d} | {t_cad:11.6f} | {t_sap:11.6f} | {ratio_t:14.4f} | {ratio_w2:14.4f}")


def print_top_mass_equations(sap: SapMatrixSet, n: int = 5) -> None:
    _print_header(f"4) SAP2000 EN BÜYÜK {n} KÜTLE DİYAGONALİ")
    m_diag = sap.M.diagonal()
    eq_map = sap.eq_to_joint_dof()
    top_eqs = np.argsort(m_diag)[::-1][:n] + 1
    for eq in top_eqs:
        jid, dof = eq_map.get(int(eq), ("?", "?"))
        _print_kv(f"eq {int(eq)} -> {jid}.{dof}", f"M_ii={m_diag[int(eq)-1]:.6e}")


def print_static_dead(cad: Any) -> None:
    _print_header("5) cad4 STATİK 'DEAD' ÖZETİ")
    dead = cad.static_results.get("DEAD") if getattr(cad, "static_results", None) else None
    if dead is None:
        print("  [UYARI] DEAD sonucu yok.")
        return
    _print_kv("sum_F", getattr(dead, "sum_F", None))
    _print_kv("sum_R", getattr(dead, "sum_R", None))
    disp = getattr(dead, "displacements", None)
    if disp is not None:
        d_arr = np.asarray(disp)
        _print_kv("displacements shape", d_arr.shape)
        _print_kv("displacements max_abs", f"{np.max(np.abs(d_arr)):.6e}" if d_arr.size else None)


def print_mass_breakdown(bundle: Any) -> None:
    _print_header("6) KÜTLE KIRILIMI (cad4)")
    asm_m = getattr(bundle.result, "mass", None)
    if asm_m is None:
        print("  [UYARI] mass sonucu yok.")
        return
    _print_kv("total_self_kg", f"{asm_m.total_self_kg:.3f}")
    _print_kv("total_dead_kg", f"{asm_m.total_dead_kg:.3f}")
    _print_kv("total_live_kg", f"{asm_m.total_live_kg:.3f}")
    by_src: dict[str, float] = {}
    for c in asm_m.contributions:
        by_src[c.source_type] = by_src.get(c.source_type, 0.0) + c.mass_kg
    for k, v in by_src.items():
        _print_kv(f"  kaynak: {k}", f"{v:.3f} kg")


def print_model_info(app: Any) -> None:
    _print_header("7) cad4 MODEL BİLGİSİ")
    proj = app.current_project
    mm = getattr(proj, "math_model", None)
    if mm is None:
        print("  [UYARI] math_model yok.")
        return
    _print_kv("unit_system", getattr(proj, "unit_system", None))
    _print_kv("Nodes / Frames / Areas / Links",
              f"{len(mm.nodes)} / {len(mm.frames)} / {len(mm.areas)} / {len(mm.links)}")
    for attr in ("constraint_definitions", "diaphragms", "load_patterns", "load_cases", "combinations"):
        val = getattr(proj, attr, None)
        if val is not None and hasattr(val, "__len__"):
            _print_kv(f"proj.{attr}", f"len={len(val)}")

def print_unit_audit(app: Any, sap: SapMatrixSet, cad: Any) -> None:
    _print_header("8) BİRİM DENETİMİ")
    proj = app.current_project
    _print_kv("cad4 unit_system", getattr(proj, "unit_system", None))
    _print_kv("SAP case", sap.case_name)
    _print_kv("SAP n_regular_joints", sap.n_regular_joints)
    _print_kv("SAP n_master_joints", sap.n_master_joints)
    _print_kv("SAP n_constraint_eqs", sap.n_constraint_eqs)
    _print_kv("cad4 fixed_dofs adedi", len(cad.fixed_dofs) if cad.fixed_dofs is not None else None)
    # SAP M diyagonalinin birimi: kütle (kg) mı, ağırlık (N) mı?
    m_diag = _sparse_diag(sap.M)
    _print_kv("SAP M diag toplamı", f"{m_diag.sum():.6e}")
    _print_kv("SAP M diag toplamı / 9.80665", f"{m_diag.sum() / 9.80665:.6e} (N→kg ise)")
    # cad4 M toplamı kg cinsinden
    _print_kv("cad4 M diag toplamı (kg?)", f"{_sparse_diag(cad.M).sum():.6e}")

# =============================================================================
# 6. ORKESTRASYON
# =============================================================================

def run_comparison(cfg: ComparisonConfig) -> dict[str, Any]:
    """
    Tüm SAP2000 ↔ cad4 karşılaştırmasını çalıştırır.

    Akış:
      1. SAP2000 referans tablolarını (.txt) oku → periyotları cfg'ye yaz
      2. cad4 modelini yükle + analiz et (.cd4)
      3. SAP2000 matrislerini yükle (.TXA/.TXE/.TXK/.TXM)
      4. Karşılaştırma raporlarını sırayla yazdır

    Dönüş:
      {
        "app":     CadApp,
        "bundle":  analiz bundle'ı,
        "forces":  frame kuvvetleri dict,
        "sap":     SapMatrixSet,
        "cad":     cad4 result,
        "sap_txt": {"periods": [...], "frequencies": [...]},
      }
    """
    # ------------------------------------------------------------------
    # 1) SAP2000 referans tabloları (.txt) — {mats_dir}/{prefix}.txt
    # ------------------------------------------------------------------
    sap_txt_data = print_s2k_reference(
        cfg.file_path,
        results_txt=cfg.sap_results_txt,
    )

    if sap_txt_data["periods"]:
        if not cfg.sap_reference_periods:
            cfg.sap_reference_periods = list(sap_txt_data["periods"])
            print(f"  [BİLGİ] .txt'den {len(cfg.sap_reference_periods)} periyot yüklendi.")
        else:
            n = min(len(cfg.sap_reference_periods), len(sap_txt_data["periods"]))
            print(f"  [BİLGİ] sap_reference_periods elle verilmiş; .txt'deki ilk {n} değerle kıyaslanacak.")
    else:
        print("  [UYARI] .txt'den periyot okunamadı; modal karşılaştırma sadece cad4 tarafını gösterir.")

    # ------------------------------------------------------------------
    # 2) cad4 modelini yükle + analiz et
    # ------------------------------------------------------------------
    _print_header("cad4 ANALİZ BAŞLATILIYOR")
    try:
        app, bundle, forces = load_and_analyze(cfg.file_path, cfg)
    except Exception as exc:  # noqa: BLE001
        print(f"  [HATA] cad4 analiz başarısız: {exc}")
        raise

    _print_kv("Proje", app.current_project)
    if bundle.result:
        _print_kv("Statik durumlar", list(bundle.result.static_results.keys()))
        if bundle.result.modal:
            _print_kv("Mod sayısı", bundle.result.modal.n_modes)
    if bundle.takeoff:
        _print_kv("Toplam kütle (kg)", f"{bundle.takeoff.total_mass_kg:.3f}")

    cad = bundle.result
    if cad is None:
        raise RuntimeError("cad4 analiz sonucu (bundle.result) boş.")

    # ------------------------------------------------------------------
    # 3) SAP2000 matrislerini yükle (.TXA/.TXE/.TXK/.TXM)
    # ------------------------------------------------------------------
    _print_header("SAP2000 MATRİS YÜKLENİYOR")
    try:
        sap = load_sap2000_matrices(cfg.mats_dir, prefix=cfg.prefix)
    except Exception as exc:  # noqa: BLE001
        print(f"  [HATA] SAP2000 matrisleri yüklenemedi: {exc}")
        raise

    _print_kv("Case", sap.case_name)
    _print_kv("n_eq", sap.n_eq)
    _print_kv("joint sayısı (dof_map)", len(sap.dof_map))
    _print_kv("K nnz", sap.K.nnz)
    _print_kv("M nnz", sap.M.nnz)

    # ------------------------------------------------------------------
    # 4) Karşılaştırma raporları (sıralı)
    # ------------------------------------------------------------------
    print_matrix_summary(sap, cad, cfg)
    print_dof_distribution(sap, cad)
    print_modal_comparison(cad, cfg)
    print_top_mass_equations(sap)
    print_static_dead(cad)
    print_mass_breakdown(bundle)
    print_model_info(app)
    print_unit_audit(app, sap, cad)

    # ------------------------------------------------------------------
    # 5) Özet sonuç sözlüğü
    # ------------------------------------------------------------------
    return {
        "app": app,
        "bundle": bundle,
        "forces": forces,
        "sap": sap,
        "cad": cad,
        "sap_txt": sap_txt_data,
        "config": cfg,
    }


def parse_args() -> ComparisonConfig:
    parser = argparse.ArgumentParser(description="SAP2000 vs cad4 karşılaştırma")
    parser.add_argument("--file", dest="file_path", default=ComparisonConfig.file_path)
    parser.add_argument("--mats-dir", dest="mats_dir", default=ComparisonConfig.mats_dir)
    parser.add_argument("--prefix", dest="prefix", default=ComparisonConfig.prefix)
    parser.add_argument("--n-modes", type=int, default=ComparisonConfig.n_modes)
    parser.add_argument("--no-modal", action="store_true")
    parser.add_argument("--no-static", action="store_true")
    ns = parser.parse_args()
    return ComparisonConfig(
        file_path=ns.file_path,
        mats_dir=ns.mats_dir,
        prefix=ns.prefix,
        n_modes=ns.n_modes,
        run_modal=not ns.no_modal,
        run_static=not ns.no_static,
    )


def main(cfg: ComparisonConfig | None = None) -> None:
    cfg = cfg or parse_args()
    run_comparison(cfg)


if __name__ == "__main__":
    # ===== KULLANIM =====
    # 1) Başka dosya karşılaştırmak için SADECE bu satırı değiştir:
    CONFIG = ComparisonConfig(
        file_path=r"D:\SAP\simple3\model.cd4",
        mats_dir=r"D:\SAP\simple3",
        prefix="simple_steel3",
    )
    # 2) CLI ile de çalıştırılabilir: python compare.py --file ... --mats-dir ... --prefix ...
    import sys
    if len(sys.argv) > 1:
        main(parse_args())
    else:
        main(CONFIG)