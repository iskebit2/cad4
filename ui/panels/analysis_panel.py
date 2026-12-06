# ui/panels/analysis_panel.py
from __future__ import annotations

import time
from pathlib import Path

from imgui_bundle import imgui

from analysis.controller import AnalysisController
from analysis.run import AnalysisOptions
from analysis.seismic_combos import (
    ensure_seismic_cases_and_combos,
    inspect_seismic_setup,
)
from app.settings.categories import Category
from logging_config import CadLogger
from ui.base.panel_base import PanelBase
from ui.panels.analysis.results_section import ResultsSection

logger = CadLogger.get(__name__)


class AnalysisManagerPanel(PanelBase):
    panel_name = "analysis_manager"
    title = "Analiz Yöneticisi"
    category = Category.TOOLS
    menu_label = "Analiz Yöneticisi"
    icon = "play"
    uses_draft = False
    show_apply_bar = False
    width = 920
    height = 720
    pos_first_use = (200, 100)
    context = ("app",)

    def __init__(self, app=None, **overrides):
        # --- UI parametreleri (state'ten ayrı) ---
        self.options = AnalysisOptions(
            n_live=0.3,
            n_modes=12,
            run_static=True,
            run_modal=True,
            run_spectral=False,
            run_takeoff=True,
            use_shear_deform=True,
        )
        self._recover_forces = True
        self._include_design_combos = True
        self._auto_stabilize_torsion = True
        self._spectrum_name = ""
        self._spectrum_names: list[str] = []

        self.controller: AnalysisController | None = None
        self._results_section: ResultsSection | None = None

        super().__init__(app=app, **overrides)

        if app is not None:
            self.controller = AnalysisController(app)
            self._results_section = ResultsSection(self.controller.state)

    # ------------------------------------------------------------------
    # Yaşam döngüsü
    # ------------------------------------------------------------------
    def open(self, **kw):
        super().open(**kw)
        self._refresh_spectrum_list()

    def close(self):
        # Worker'ı iptal et, kuyruğu temizle (projeye dokunma)
        if self.controller is not None:
            self.controller.reset(clear_project=False)
        super().close()

    def set_context(self, ctx):
        super().set_context(ctx)
        self._refresh_spectrum_list()

    # ------------------------------------------------------------------
    # Kısayollar
    # ------------------------------------------------------------------
    def _project(self):
        return getattr(self.app, "current_project", None) if self.app else None

    def _math_model(self):
        eng = getattr(self.app, "engine", None) if self.app else None
        return getattr(eng, "math_model", None) if eng else None

    @property
    def _state(self):
        return self.controller.state if self.controller else None

    def _refresh_spectrum_list(self):
        project = self._project()
        self._spectrum_names = (
            list(project.spectrum_functions.keys()) if project else []
        )
        if self._spectrum_name and self._spectrum_name not in self._spectrum_names:
            self._spectrum_name = ""

    # ------------------------------------------------------------------
    # Analiz aksiyonları — controller'a delege
    # ------------------------------------------------------------------
    @staticmethod
    def _clamp(v: float, lo: float, hi: float) -> float:
        return max(lo, min(hi, v))

    def _build_options(self) -> AnalysisOptions:
        self.options.n_live = self._clamp(self.options.n_live, 0.0, 1.0)
        self.options.n_modes = max(1, min(100, self.options.n_modes))
        self.options.spectrum_name = self._spectrum_name or None
        return self.options

    def _run_analysis(self):
        if self.controller is not None:
            self.controller.run(self._build_options())

    def _reset_results(self):
        if self.controller is not None:
            self.controller.reset(clear_project=True)

    def _save_results_to_disk(self):
        if self.controller is not None:
            self.controller.save_results()

    # ------------------------------------------------------------------
    # Çizim — giriş
    # ------------------------------------------------------------------
    def draw_content(self):
        if self.controller is None or self._results_section is None:
            imgui.text_colored(imgui.ImVec4(1, 0.4, 0.4, 1), "Controller yok")
            return

        self.controller.poll()
        state = self.controller.state

        self._draw_options(state)
        imgui.separator()
        self._draw_seismic_preflight()
        imgui.separator()
        self._draw_error_banner(state)
        self._draw_results_section()
        self._draw_status(state)

    def _draw_results_section(self):
        if self._results_section is not None:
            self._results_section.draw()

    def _draw_status(self, state):
        if not state.status:
            return
        imgui.separator()
        imgui.text_colored(imgui.ImVec4(*self._status_color(state)), state.status)
        if state.is_running:
            imgui.same_line()
            dots = "." * (int(time.time() * 2) % 4)
            imgui.text_colored(imgui.ImVec4(1.0, 0.9, 0.4, 1.0), dots)

    @staticmethod
    def _status_color(state) -> tuple[float, float, float, float]:
        if state.is_running:
            return (1.0, 0.5, 0.3, 1.0)
        if state.status.startswith("✓"):
            return (0.4, 1.0, 0.4, 1.0)
        if state.status.startswith("Hata"):
            return (1.0, 0.35, 0.35, 1.0)
        return (0.9, 0.7, 0.4, 1.0)

    # ------------------------------------------------------------------
    # Seçenekler
    # ------------------------------------------------------------------
    def _draw_options(self, state):
        imgui.text_colored(imgui.ImVec4(0.9, 0.85, 0.5, 1.0), "Analiz Seçenekleri")
        imgui.spacing()

        imgui.push_item_width(120)
        _, self.options.n_live = imgui.input_float(
            "n (live çarpanı)", self.options.n_live, step=0.05, format="%.3f"
        )
        imgui.same_line(280)
        _, self.options.n_modes = imgui.input_int(
            "n_modes", self.options.n_modes, step=1
        )
        imgui.pop_item_width()

        _, self.options.run_static = imgui.checkbox(
            "Statik Analiz", self.options.run_static
        )
        imgui.same_line()
        _, self.options.run_modal = imgui.checkbox(
            "Modal Analiz", self.options.run_modal
        )
        imgui.same_line()
        _, self.options.run_spectral = imgui.checkbox(
            "Spectral Analiz", self.options.run_spectral
        )
        imgui.same_line()
        _, self.options.run_takeoff = imgui.checkbox(
            "Metrajlar", self.options.run_takeoff
        )

        _, self.options.use_shear_deform = imgui.checkbox(
            "Kayma Deformasyonu", self.options.use_shear_deform
        )
        imgui.same_line()
        _, self._recover_forces = imgui.checkbox(
            "İç Kuvvet Hesabı", self._recover_forces
        )
        imgui.same_line()
        _, self._auto_stabilize_torsion = imgui.checkbox(
            "Burulmayı Otomatik Sabitle", self._auto_stabilize_torsion
        )
        if imgui.is_item_hovered():
            imgui.set_tooltip(
                "Modelde hiç RX mesneti yoksa, tüm RX DOF'ları sabitlenir. "
                "2 pinned uçlu tek kiriş gibi burulma mekanizması içeren "
                "modellerde analizi çalıştırır; burulma etkileri ihmal edilir."
            )

        # Opsiyonları AnalysisOptions'a yansıt
        self.options.recover_forces = bool(self._recover_forces)
        self.options.include_design_combos = bool(self._include_design_combos)
        self.options.auto_stabilize_torsion = bool(self._auto_stabilize_torsion)

        if self.options.run_spectral:
            if not self._spectrum_names:
                imgui.text_colored(
                    imgui.ImVec4(0.9, 0.6, 0.3, 1.0),
                    "  Uyarı: projede spektrum tanımı yok.",
                )
            else:
                imgui.push_item_width(240)
                if self._spectrum_name not in self._spectrum_names:
                    self._spectrum_name = self._spectrum_names[0]
                cur = self._spectrum_names.index(self._spectrum_name)
                ch, idx = imgui.combo("Spektrum", cur, self._spectrum_names)
                if ch:
                    self._spectrum_name = self._spectrum_names[idx]
                imgui.pop_item_width()

        imgui.spacing()

        disabled = (
            state.is_running
            or self._math_model() is None
            or self._project() is None
        )
        if disabled:
            imgui.push_style_color(
                imgui.Col_.button, imgui.ImVec4(0.3, 0.3, 0.3, 1.0)
            )
        label = "Çalışıyor..." if state.is_running else "Analizi Çalıştır"
        if imgui.button(label, imgui.ImVec2(180, 32)) and not disabled:
            self._run_analysis()
        if disabled:
            imgui.pop_style_color(1)
            if not state.is_running:
                imgui.same_line()
                imgui.text_colored(
                    imgui.ImVec4(0.9, 0.6, 0.3, 1.0), "(sahne veya proje yok)"
                )

        if state.has_results and not state.is_running:
            imgui.same_line()
            if imgui.button("Sonuçları Kaydet (.cd4res)", imgui.ImVec2(210, 32)):
                self._save_results_to_disk()

        if not state.is_running:
            imgui.same_line()
            if imgui.button("SAP2000 Import Result...", imgui.ImVec2(210, 32)):
                self._open_sap2000_result_dialog()

        if imgui.button("Sonuçları Temizle##reset_results", imgui.ImVec2(180, 32)):
            self._reset_results()
        if imgui.is_item_hovered():
            imgui.set_tooltip(
                "Analiz sonuçlarını, iç kuvvetleri ve UI seçimlerini temizler. "
                "Projedeki analysis_results referansı da silinir."
            )

    # ------------------------------------------------------------------
    # Preflight
    # ------------------------------------------------------------------
    def _draw_seismic_preflight(self):
        project = self._project()
        if project is None:
            return

        setup = inspect_seismic_setup(project)
        imgui.text_colored(
            imgui.ImVec4(0.85, 0.85, 0.55, 1.0),
            "Deprem / Drift / Kombinasyon Kontrolü",
        )
        imgui.same_line()
        _, self._include_design_combos = imgui.checkbox(
            "TBDY Tasarım Kombinasyonları Dahil", self._include_design_combos
        )
        self.options.include_design_combos = bool(self._include_design_combos)

        if setup.is_complete:
            imgui.text_colored(
                imgui.ImVec4(0.4, 1.0, 0.4, 1.0),
                "✓ Deprem durumları, göreli öteleme (EXP/EXM/EYP/EYM) "
                "ve tasarım kombinasyonları hazır.",
            )
            return

        missing_parts: list[str] = []
        if setup.missing_patterns:
            missing_parts.append(f"Pattern: {', '.join(setup.missing_patterns)}")
        if setup.missing_cases:
            missing_parts.append(f"LoadCase: {', '.join(setup.missing_cases)}")
        if setup.missing_spectra:
            missing_parts.append(f"SpectrumCase: {', '.join(setup.missing_spectra)}")
        if setup.missing_drift_combos:
            missing_parts.append(f"Drift: {', '.join(setup.missing_drift_combos)}")
        if setup.missing_design_combos:
            missing_parts.append(
                f"Tasarım Komb.: {len(setup.missing_design_combos)} adet"
            )

        imgui.text_colored(
            imgui.ImVec4(0.95, 0.72, 0.35, 1.0),
            "Eksik: " + " | ".join(missing_parts),
        )
        imgui.same_line()
        if imgui.button("Eksikleri Oluştur##build_seismic_combos"):
            created = ensure_seismic_cases_and_combos(
                project,
                include_design_combos=self._include_design_combos,
            )
            self._refresh_spectrum_list()
            if self.controller is not None:
                self.controller.state.status = (
                    f"✓ {len(created)} tanım/kombinasyon eklendi."
                )

    # ------------------------------------------------------------------
    # Hata banner
    # ------------------------------------------------------------------
    def _draw_error_banner(self, state):
        # Analiz uyarıları
        if state.bundle is not None and state.bundle.errors:
            imgui.push_style_color(
                imgui.Col_.child_bg, imgui.ImVec4(0.35, 0.12, 0.12, 1.0)
            )
            imgui.begin_child(
                "##err_banner",
                imgui.ImVec2(0, min(20 + 18 * len(state.bundle.errors), 120)),
                imgui.ChildFlags_.borders,
            )
            imgui.text_colored(
                imgui.ImVec4(1.0, 0.7, 0.7, 1.0), "Analiz uyarıları:"
            )
            for e in state.bundle.errors:
                imgui.bullet_text(str(e))
            imgui.end_child()
            imgui.pop_style_color(1)
            imgui.spacing()

        # Worker hatası (çok satırlı)
        if state.last_error:
            imgui.push_style_color(
                imgui.Col_.child_bg, imgui.ImVec4(0.35, 0.12, 0.12, 1.0)
            )
            imgui.begin_child(
                "##worker_err",
                imgui.ImVec2(0, 80),
                imgui.ChildFlags_.borders,
            )
            imgui.text_colored(
                imgui.ImVec4(1.0, 0.7, 0.7, 1.0), "Çözücü hatası:"
            )
            imgui.text_wrapped(state.last_error)
            imgui.end_child()
            imgui.pop_style_color(1)
            imgui.spacing()

    # ------------------------------------------------------------------
    # SAP2000 import
    # ------------------------------------------------------------------
    def _open_sap2000_result_dialog(self) -> None:
        ui = getattr(self.app, "ui", None) if self.app else None
        dlg = getattr(ui, "file_dialog", None) if ui is not None else None
        if dlg is None:
            if self.controller is not None:
                self.controller.state.status = "Dosya diyaloğu kullanılamıyor."
            return

        def _on_selected(path_str: str) -> None:
            try:
                panel = (
                    ui.get_panel("sap2000_compare")
                    if hasattr(ui, "get_panel")
                    else None
                )
                if panel is None:
                    from ui.panels.sap2000_compare_panel import Sap2000ComparePanel
                    panel = (
                        getattr(self, "_sap_compare_panel", None)
                        or Sap2000ComparePanel(self.app)
                    )
                    self._sap_compare_panel = panel

                state = self.controller.state if self.controller else None
                panel.load_sap2000_file(
                    path_str,
                    bundle=state.bundle if state else None,
                    frame_forces=state.frame_forces if state else None,
                )
                if self.controller is not None:
                    self.controller.state.status = (
                        f"✓ SAP2000 sonuçları yüklendi: {path_str}"
                    )
            except Exception as exc:
                logger.exception("SAP2000 import hatası")
                if self.controller is not None:
                    self.controller.state.status = (
                        f"Hata (SAP2000 Import): {exc}"
                    )

        dlg.open(
            mode="open",
            filters=[".txt", ".s2k"],
            title="SAP2000 Analiz Sonuç Dosyası Seç",
            initial_dir=".",
            on_select=_on_selected,
        )