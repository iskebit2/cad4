# analysis/controller.py
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from typing import TYPE_CHECKING, Callable

from analysis.force_recovery import recover_frame_forces, save_analysis_results
from analysis.run import AnalysisBundle, AnalysisOptions, AnalysisService
from analysis.seismic_combos import (
    ensure_seismic_cases_and_combos,
    inspect_seismic_setup,
)
from analysis.state import AnalysisState
from logging_config import CadLogger

if TYPE_CHECKING:
    from app.cad_app import CadApp

logger = CadLogger.get(__name__)


# ----------------------------------------------------------------------
# Event'ler — UI poll() ile bunları alır
# ----------------------------------------------------------------------
@dataclass
class AnalysisEvent:
    kind: str                      # "started" | "finished" | "failed" | "cancelled"
    message: str = ""
    elapsed: float = 0.0


# ----------------------------------------------------------------------
# Controller
# ----------------------------------------------------------------------
class AnalysisController:
    """Analiz yaşam döngüsünü yönetir; UI'dan bağımsız.

    Sorumluluklar:
      - Worker thread + queue + token yönetimi
      - State güncelleme (AnalysisState)
      - Proje referansı temizleme (reset)
      - Sonuç dosyasına yazma (persistence)

    UI her frame `poll()` çağırır; event dönerse state zaten güncellenmiştir.
    """

    def __init__(self, app: "CadApp") -> None:
        self.app = app
        self.state = AnalysisState()
        self._worker: threading.Thread | None = None
        self._queue: Queue = Queue()
        self._token: int = 0
        self._t0: float = 0.0
        self._listeners: list[Callable[[AnalysisEvent], None]] = []

    # ------------------------------------------------------------------
    # Event abonelik
    # ------------------------------------------------------------------
    def subscribe(self, fn: Callable[[AnalysisEvent], None]) -> None:
        self._listeners.append(fn)

    def _emit(self, ev: AnalysisEvent) -> None:
        for fn in self._listeners:
            try:
                fn(ev)
            except Exception:
                logger.exception("AnalysisController listener hatası")

    # ------------------------------------------------------------------
    # Yardımcılar
    # ------------------------------------------------------------------
    def _project(self):
        return getattr(self.app, "current_project", None) if self.app else None

    def _math_model(self):
        eng = getattr(self.app, "engine", None) if self.app else None
        return getattr(eng, "math_model", None) if eng else None

    def _invalidate_scene(self) -> None:
        """Sonuç değiştiğinde renderer'ı tazele."""
        try:
            import app.commands as cmd
            self.app.put_command(cmd.RefreshGeometry())
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Çalıştır
    # ------------------------------------------------------------------
    def run(self, options: AnalysisOptions) -> bool:
        """Analizi başlat. Zaten çalışıyorsa False döner."""
        if self.state.is_running:
            return False
        math_model = self._math_model()
        project = self._project()
        if math_model is None or project is None:
            self.state.status = "Sahne/proje yok"
            self._emit(AnalysisEvent("failed", self.state.status))
            return False

        token = self._token + 1
        self._token = token
        self.state.is_running = True
        self.state.status = "Analiz çalışıyor..."
        self.state.last_error = ""
        self._t0 = time.perf_counter()
        self._emit(AnalysisEvent("started", self.state.status))

        do_forces = bool(getattr(options, "recover_forces", True))
        include_design = bool(getattr(options, "include_design_combos", True))

        def _worker():
            try:
                proj = self._project()
                if proj is None:
                    self._queue.put(("err", "Proje kayboldu", token))
                    return

                # Seismic kurulumu idempotent
                setup = inspect_seismic_setup(proj)
                if not setup.is_complete:
                    ensure_seismic_cases_and_combos(
                        proj, include_design_combos=include_design,
                    )

                bundle = AnalysisService.run(math_model, proj, options)

                forces: dict = {}
                if (
                    do_forces
                    and bundle.result is not None
                    and bundle.result.mesh is not None
                    and bundle.result.static_results
                ):
                    forces = recover_frame_forces(
                        proj,
                        bundle.result.mesh,
                        bundle.result.static_results,
                        use_shear_deform=options.use_shear_deform,
                    )
                self._queue.put(("ok", (bundle, forces, proj), token))
            except Exception as exc:
                logger.exception("Analiz worker hatası")
                self._queue.put(("err", repr(exc), token))

        self._worker = threading.Thread(target=_worker, daemon=True)
        self._worker.start()
        return True

    # ------------------------------------------------------------------
    # Poll — UI her frame çağırır
    # ------------------------------------------------------------------
    def poll(self) -> AnalysisEvent | None:
        try:
            kind, payload, token = self._queue.get_nowait()
        except (Empty, ValueError):
            return None

        # Eski worker sonucu → yut
        if token != self._token:
            return None

        elapsed = time.perf_counter() - self._t0
        self.state.elapsed = elapsed
        self.state.is_running = False

        if kind == "ok":
            bundle, forces, project = payload
            # Proje hâlâ aynı mı?
            if project is not self._project():
                return AnalysisEvent("cancelled", "Proje değişti", elapsed)

            project.analysis_results = bundle.result
            project.analysis_results_path = None
            project.analysis_results_warning = None

            self.state.bundle = bundle
            self.state.frame_forces = forces
            self.state.selected_frame_idx = 0

            # Seçimleri güncelle
            if bundle.result and bundle.result.static_results:
                cases = list(bundle.result.static_results.keys())
                if self.state.selected_static_case not in cases:
                    self.state.selected_static_case = cases[0]
            else:
                self.state.selected_static_case = ""

            if forces:
                fcases = list(forces.keys())
                if self.state.selected_force_case not in fcases:
                    self.state.selected_force_case = fcases[0]
            else:
                self.state.selected_force_case = ""

            # Durum mesajı
            parts = [f"{elapsed:.2f}s"]
            if bundle.result:
                parts.append(f"Frame={bundle.result.stiffness.frame_count}")
                if bundle.result.static_results:
                    parts.append(f"Static={len(bundle.result.static_results)}")
                if bundle.result.modal:
                    parts.append(f"n_modes={bundle.result.modal.n_modes}")
            if bundle.takeoff:
                parts.append(f"kütle={bundle.takeoff.total_mass_kg:.1f} kg")
            if bundle.errors:
                parts.append(f"{len(bundle.errors)} hata")
            self.state.status = "✓ " + ", ".join(parts)
            self._invalidate_scene()
            self._emit(AnalysisEvent("finished", self.state.status, elapsed))
            return AnalysisEvent("finished", self.state.status, elapsed)

        # err
        self.state.last_error = str(payload)
        self.state.status = f"Hata: {payload}"
        logger.debug(self.state.status)
        self._emit(AnalysisEvent("failed", self.state.status, elapsed))
        return AnalysisEvent("failed", self.state.status, elapsed)

    # ------------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------------
    def reset(self, *, clear_project: bool = True) -> None:
        """Sonuçları, seçimleri ve (isteğe bağlı) proje referansını temizle."""
        self._token += 1
        self.state.is_running = False
        while True:
            try:
                self._queue.get_nowait()
            except Empty:
                break

        self.state.clear_results()
        self.state.status = "Sonuçlar temizlendi."
        self.state.last_error = ""

        if clear_project:
            project = self._project()
            if project is not None:
                project.analysis_results = None
                project.analysis_results_path = None
                project.analysis_results_warning = None

        self._invalidate_scene()
        self._emit(AnalysisEvent("cancelled", self.state.status))

    # ------------------------------------------------------------------
    # Kaydet
    # ------------------------------------------------------------------
    def save_results(self, target: Path | None = None) -> Path | None:
        if self.state.bundle is None or self.state.bundle.result is None:
            self.state.status = "Kaydedilecek sonuç yok."
            return None
        project = self._project()
        if project is None:
            self.state.status = "Proje bulunamadı."
            return None

        project_service = getattr(self.app, "project_service", None)
        project_path = getattr(project_service, "file_path", None)
        if target is None:
            target = (
                Path(project_path).with_suffix(".cd4res")
                if project_path
                else Path("analysis_results.cd4res")
            )
        try:
            saved_path = save_analysis_results(
                target,
                self.state.bundle.result,
                frame_forces=self.state.frame_forces or None,
            )
        except Exception as exc:
            logger.exception("save_analysis_results hatası")
            self.state.status = f"Hata: sonuç dosyası yazılamadı ({exc})"
            return None

        project.analysis_results_path = (
            saved_path.name if project_path else str(saved_path.resolve())
        )
        project.analysis_results_warning = None

        suffix = ""
        if project_path and project_service is not None:
            try:
                reference_saved = project_service.save_current()
            except Exception:
                reference_saved = False
            suffix = (
                "; proje referansı da kaydedildi"
                if reference_saved
                else "; analiz dosyası yolu proje dosyasına yazılamadı"
            )
        elif not project_path:
            suffix = "; proje kaydedilince sonuç dosyası referansı da saklanacak"
        self.state.status = f"✓ Kaydedildi: {saved_path}{suffix}"
        return saved_path