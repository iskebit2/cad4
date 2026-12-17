# app/commands/analysis.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, factory
from app.settings.categories import Category

_ANALYSIS_CAT = Category.ANALYSIS if hasattr(Category, "ANALYSIS") else Category.TOOLS


@dataclass
class RunSeismicEquivalent:
    n_live: float = 0.3
    C_t: float = 0.085
    T_L: float = 6.0


@command(
    RunSeismicEquivalent,
    CommandMeta(
        label="Eşdeğer Deprem Yükü Hesabı",
        icon="seismic",
        category=_ANALYSIS_CAT,
        tooltip="TBDY 2018 eşdeğer deprem yükü ve kat kuvvetlerini hesapla",
        visible_in_ui=True,
    ),
)
def _run_seismic_equivalent(app, cmd: RunSeismicEquivalent) -> CommandResult:
    from tools.seismic_equivalent import SeismicResult

    tool = SeismicResult(app, n_live=cmd.n_live, C_t=cmd.C_t, T_L=cmd.T_L)
    if tool.project is None:
        return CommandResult(handled=False, message="Aktif proje bulunamadı.", level="error")

    results = tool.compute()
    app.seismic_result = tool
    if not results:
        return CommandResult(
            handled=True,
            message="Hesaplanacak otomatik deprem yükü tanımı bulunamadı.",
            level="warn",
        )
    return CommandResult(handled=True, message=tool.summary(), level="success")


@dataclass
class StartWindAnalysis:
    pass


@command(
    StartWindAnalysis,
    CommandMeta(
        label="Rüzgar Analizi Başlat",
        icon="wind",
        category=_ANALYSIS_CAT,
        tooltip="CFD / rüzgar analizi simülasyonunu başlat",
        visible_in_ui=True,
    ),
)
def _start_wind_analysis(app, cmd: StartWindAnalysis) -> CommandResult:
    wind_svc = getattr(app, "wind_service", None)
    if wind_svc is None:
        return CommandResult(handled=False, message="WindService bulunamadı.", level="error")
    key = wind_svc.run()
    # Asenkron: run() None döner; tamamlanma process_queue -> notify_done -> UI.
    if key is None:
        return CommandResult(
            handled=True,
            message="Rüzgar analizi kuyruğa alındı",
            level="info",
        )
    return CommandResult(handled=True, message=f"Rüzgar analizi: {key}")


@dataclass
class ConfigureAnalysis:
    n_live: float | None = None
    n_modes: int | None = None
    run_static: bool | None = None
    run_modal: bool | None = None
    run_spectral: bool | None = None
    run_takeoff: bool | None = None
    use_shear_deform: bool | None = None
    recover_forces: bool | None = None
    include_design_combos: bool | None = None
    spectrum_name: str | None = None


@dataclass
class RunAnalysis:
    ensure_seismic: bool = True


@dataclass
class EnsureSeismicSetup:
    include_design_combos: bool | None = None


@dataclass
class SaveAnalysisResults:
    path: str | None = None


@dataclass
class ClearAnalysisResults:
    pass


@dataclass
class SelectAnalysisCase:
    case_name: str = ""
    frame_idx: int = 0


@dataclass
class ImportSap2000Results:
    path: str = ""


def _svc(app: Any):
    return getattr(app, "analysis_service", None)


@command(
    ConfigureAnalysis,
    CommandMeta(
        label="Analiz Ayarları",
        icon="settings",
        category=_ANALYSIS_CAT,
        tooltip="Analiz parametrelerini güncelle",
        visible_in_ui=False,
    ),
)
def _configure_analysis(app, cmd: ConfigureAnalysis) -> CommandResult:
    svc = _svc(app)
    if svc is None:
        return CommandResult(handled=False, message="AnalysisService bulunamadı.", level="error")
    svc.configure(
        n_live=cmd.n_live,
        n_modes=cmd.n_modes,
        run_static=cmd.run_static,
        run_modal=cmd.run_modal,
        run_spectral=cmd.run_spectral,
        run_takeoff=cmd.run_takeoff,
        use_shear_deform=cmd.use_shear_deform,
        recover_forces=cmd.recover_forces,
        include_design_combos=cmd.include_design_combos,
        spectrum_name=cmd.spectrum_name,
    )
    return CommandResult(handled=True, message="Analiz ayarları güncellendi.")


@command(
    EnsureSeismicSetup,
    CommandMeta(
        label="Deprem & Kombinasyon Hazırla",
        icon="seismic",
        category=_ANALYSIS_CAT,
        tooltip="Eksik deprem durumları, drift ve tasarım kombinasyonlarını oluştur",
        visible_in_ui=True,
    ),
)
def _ensure_seismic_setup(app, cmd: EnsureSeismicSetup) -> CommandResult:
    svc = _svc(app)
    if svc is None:
        return CommandResult(handled=False, message="AnalysisService bulunamadı.", level="error")
    created = svc.ensure_seismic(include_design_combos=cmd.include_design_combos)
    return CommandResult(
        handled=True,
        project_dirty=bool(created),
        message=f"{len(created)} deprem/kombinasyon tanımı hazırlandı.",
    )


@command(
    RunAnalysis,
    CommandMeta(
        label="Analizi Çalıştır",
        icon="play",
        category=_ANALYSIS_CAT,
        quick=True,
        tooltip="Yapısal modeli analize gönder ve sonuçları hesapla",
        visible_in_ui=True,
    ),
)
def _run_analysis(app, cmd: RunAnalysis) -> CommandResult:
    svc = _svc(app)
    if svc is None:
        return CommandResult(handled=False, message="AnalysisService bulunamadı.", level="error")
    try:
        bundle, _ = svc.execute_analysis(ensure_seismic=cmd.ensure_seismic)
    except Exception as exc:
        return CommandResult(handled=False, message=f"Analiz hatası: {exc}", level="error")

    parts = []
    if bundle.result:
        parts.append(f"Frame={bundle.result.stiffness.frame_count}")
        if bundle.result.static_results:
            parts.append(f"Static={len(bundle.result.static_results)}")
        if bundle.result.modal:
            parts.append(f"n_modes={bundle.result.modal.n_modes}")
    if bundle.takeoff:
        parts.append(f"kütle={bundle.takeoff.total_mass_kg:.1f} kg")
    if bundle.errors:
        parts.append(f"{len(bundle.errors)} uyarı/hata")

    msg = "Analiz tamamlandı" + (f" ({', '.join(parts)})" if parts else ".")
    svc.state.last_status = msg
    return CommandResult(
        handled=True,
        project_dirty=True,
        message=msg,
        level="warn" if bundle.errors else "success",
    )


@command(
    SaveAnalysisResults,
    CommandMeta(
        label="Analiz Sonuçlarını Kaydet",
        icon="save",
        category=_ANALYSIS_CAT,
        tooltip="Analiz sonuçlarını .cd4res dosyasına kaydet",
        visible_in_ui=True,
    ),
)
def _save_analysis_results(app, cmd: SaveAnalysisResults) -> CommandResult:
    svc = _svc(app)
    if svc is None:
        return CommandResult(handled=False, message="AnalysisService bulunamadı.", level="error")
    if not svc.has_results():
        return CommandResult(
            handled=False,
            message="Kaydedilecek analiz sonucu bulunamadı.",
            level="warn",
        )

    if not cmd.path and not getattr(getattr(app, "project_service", None), "file_path", None):
        ui = getattr(app, "ui", None)
        dlg = getattr(ui, "file_dialog", None) if ui is not None else None
        if dlg is not None and hasattr(dlg, "open"):
            dlg.open(
                mode="save",
                filters=[".cd4res"],
                title="Analiz Sonuçlarını Kaydet",
                on_select=lambda p: app.put_command(SaveAnalysisResults(path=p)) if p else None,
            )
            return CommandResult(handled=True)
    try:
        saved = svc.save_results(cmd.path)
    except Exception as exc:
        return CommandResult(handled=False, message=f"Kayıt hatası: {exc}", level="error")
    return CommandResult(
        handled=True,
        project_dirty=True,
        message=f"Analiz sonuçları kaydedildi: {saved}",
        level="success",
    )


@command(
    ClearAnalysisResults,
    CommandMeta(
        label="Analiz Sonuçlarını Temizle",
        icon="clear",
        category=_ANALYSIS_CAT,
        tooltip="Aktif analiz sonuçlarını temizle",
        visible_in_ui=True,
    ),
)
def _clear_analysis_results(app, cmd: ClearAnalysisResults) -> CommandResult:
    svc = _svc(app)
    if svc is None:
        return CommandResult(handled=False, message="AnalysisService bulunamadı.", level="error")
    svc.clear_results()
    return CommandResult(handled=True, project_dirty=True, message="Analiz sonuçları temizlendi.")


@command(
    SelectAnalysisCase,
    CommandMeta(
        label="Analiz Durumu Seç",
        icon="select",
        category=_ANALYSIS_CAT,
        visible_in_ui=False,
    ),
)
def _select_analysis_case(app, cmd: SelectAnalysisCase) -> CommandResult:
    svc = _svc(app)
    if svc is None:
        return CommandResult(handled=False, message="AnalysisService bulunamadı.", level="error")
    if cmd.case_name:
        svc.state.selected_static_case = cmd.case_name
    svc.state.selected_frame_idx = max(0, int(cmd.frame_idx))
    return CommandResult(handled=True)


@command(
    ImportSap2000Results,
    CommandMeta(
        label="SAP2000 Sonuç İçe Aktar...",
        icon="import",
        category=_ANALYSIS_CAT,
        tooltip="SAP2000 sonuç dosyasını seç ve karşılaştırma panelini aç",
        visible_in_ui=True,
    ),
)
def _import_sap2000_results(app, cmd: ImportSap2000Results) -> CommandResult:
    ui = getattr(app, "ui", None)
    panel = ui.get_panel("sap2000_compare") if (ui is not None and hasattr(ui, "get_panel")) else None
    if panel is None or not hasattr(panel, "load_sap2000_file"):
        return CommandResult(
            handled=False,
            message="SAP2000 karşılaştırma paneli bulunamadı.",
            level="warn",
        )

    if not cmd.path:
        dlg = getattr(ui, "file_dialog", None) if ui is not None else None
        if dlg is not None and hasattr(dlg, "open"):
            dlg.open(
                mode="open",
                filters=[".txt", ".s2k"],
                title="SAP2000 Analiz Sonuç Dosyası Seç",
                on_select=lambda p: app.put_command(ImportSap2000Results(path=p)) if p else None,
            )
            return CommandResult(handled=True)
        return CommandResult(handled=False, message="Dosya yolu belirtilmedi.", level="warn")

    svc = _svc(app)
    try:
        panel.load_sap2000_file(
            cmd.path,
            bundle=svc.state.bundle if svc is not None else None,
            frame_forces=svc.state.frame_forces if svc is not None else None,
        )
    except Exception as exc:
        return CommandResult(
            handled=False,
            message=f"SAP2000 sonuç okuma hatası: {exc}",
            level="error",
        )
    return CommandResult(
        handled=True,
        message=f"SAP2000 sonuçları yüklendi: {cmd.path}",
        level="success",
    )


@factory("run_seismic_equivalent")
def _f_run_seismic_equivalent(args: list[str]):
    n_live = float(args[0]) if len(args) > 0 else 0.3
    c_t = float(args[1]) if len(args) > 1 else 0.085
    t_l = float(args[2]) if len(args) > 2 else 6.0
    return RunSeismicEquivalent(n_live=n_live, C_t=c_t, T_L=t_l)


@factory("run_analysis")
def _f_run_analysis(args: list[str]):
    no_seis = bool(
        args and args[0].lower() in {"0", "false", "no", "skip_seismic", "no_seismic", "--no-seismic"}
    )
    return RunAnalysis(ensure_seismic=not no_seis)


@factory("ensure_seismic")
def _f_ensure_seismic(args: list[str]):
    if not args:
        return EnsureSeismicSetup()
    inc = args[0].lower() not in {"0", "false", "no"}
    return EnsureSeismicSetup(include_design_combos=inc)


@factory("save_analysis_results")
def _f_save_analysis_results(args: list[str]):
    return SaveAnalysisResults(path=" ".join(args) if args else None)


@factory("clear_analysis_results")
def _f_clear_analysis_results(args: list[str]):
    return ClearAnalysisResults()


@factory("select_analysis_case")
def _f_select_analysis_case(args: list[str]):
    case_name = args[0] if len(args) > 0 else ""
    frame_idx = int(args[1]) if len(args) > 1 else 0
    return SelectAnalysisCase(case_name=case_name, frame_idx=frame_idx)


@factory("import_sap2000_results")
def _f_import_sap2000_results(args: list[str]):
    return ImportSap2000Results(path=" ".join(args) if args else "")