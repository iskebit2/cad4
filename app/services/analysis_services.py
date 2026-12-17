# app/services/analysis_services.py
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from analysis.force_recovery import (
    FrameForceResult,
    recover_frame_forces,
    save_analysis_results,
)
from analysis.run import AnalysisBundle, AnalysisOptions, AnalysisService as CoreAnalysisRunner
from analysis.seismic_combos import (
    ensure_seismic_cases_and_combos,
    inspect_seismic_setup,
)
from logging_config import CadLogger

if TYPE_CHECKING:
    from app.cad_app import CadApp

logger = CadLogger.get(__name__)


@dataclass
class AnalysisState:
    n_live: float = 0.3
    n_modes: int = 12
    run_static: bool = True
    run_modal: bool = True
    run_spectral: bool = False
    run_takeoff: bool = True
    use_shear_deform: bool = True
    recover_forces: bool = True
    include_design_combos: bool = True
    spectrum_name: str = ""

    bundle: AnalysisBundle | None = None
    frame_forces: dict[str, dict[int, FrameForceResult]] = field(default_factory=dict)
    selected_static_case: str = ""
    selected_frame_idx: int = 0
    is_running: bool = False
    last_status: str = ""
    last_error: str | None = None


class AnalysisService:
    def __init__(self, app: CadApp) -> None:
        self.app = app
        self.state = AnalysisState()

    def _project(self):
        proj = getattr(self.app, "current_project", None)
        if proj is not None:
            return proj
        ps = getattr(self.app, "project_service", None)
        return getattr(ps, "project", None) if ps is not None else None

    def _math_model(self):
        proj = self._project()
        if proj is not None and getattr(proj, "math_model", None) is not None:
            return proj.math_model
        eng = getattr(self.app, "engine", None)
        return getattr(eng, "math_model", None) if eng is not None else None

    def spectrum_names(self) -> list[str]:
        proj = self._project()
        specs = getattr(proj, "spectrum_functions", None) if proj is not None else None
        return list(specs.keys()) if isinstance(specs, dict) else []

    def inspect_seismic(self) -> Any:
        proj = self._project()
        if proj is None:
            return None
        return inspect_seismic_setup(proj)

    def ensure_seismic(self, include_design_combos: bool | None = None) -> list[str]:
        proj = self._project()
        if proj is None:
            return []
        inc = (
            self.state.include_design_combos
            if include_design_combos is None
            else bool(include_design_combos)
        )
        self.state.include_design_combos = inc
        return ensure_seismic_cases_and_combos(proj, include_design_combos=inc)

    def configure(
        self,
        *,
        n_live: float | None = None,
        n_modes: int | None = None,
        run_static: bool | None = None,
        run_modal: bool | None = None,
        run_spectral: bool | None = None,
        run_takeoff: bool | None = None,
        use_shear_deform: bool | None = None,
        recover_forces: bool | None = None,
        include_design_combos: bool | None = None,
        spectrum_name: str | None = None,
    ) -> AnalysisState:
        st = self.state
        if n_live is not None:
            st.n_live = max(0.0, min(1.0, float(n_live)))
        if n_modes is not None:
            st.n_modes = max(1, min(100, int(n_modes)))
        if run_static is not None:
            st.run_static = bool(run_static)
        if run_modal is not None:
            st.run_modal = bool(run_modal)
        if run_spectral is not None:
            st.run_spectral = bool(run_spectral)
        if run_takeoff is not None:
            st.run_takeoff = bool(run_takeoff)
        if use_shear_deform is not None:
            st.use_shear_deform = bool(use_shear_deform)
        if recover_forces is not None:
            st.recover_forces = bool(recover_forces)
        if include_design_combos is not None:
            st.include_design_combos = bool(include_design_combos)
        if spectrum_name is not None:
            st.spectrum_name = str(spectrum_name)
        return st

    def build_options(self) -> AnalysisOptions:
        st = self.state
        specs = self.spectrum_names()
        if st.spectrum_name and st.spectrum_name in specs:
            spec_name: str | None = st.spectrum_name
        else:
            spec_name = specs[0] if specs else None
            if st.spectrum_name and not specs:
                st.spectrum_name = ""
        return AnalysisOptions(
            n_live=st.n_live,
            n_modes=st.n_modes,
            run_static=st.run_static,
            run_modal=st.run_modal,
            run_spectral=st.run_spectral,
            run_takeoff=st.run_takeoff,
            spectrum_name=spec_name,
            use_shear_deform=st.use_shear_deform,
        )

    def execute_analysis(
        self,
        *,
        ensure_seismic: bool = True,
    ) -> tuple[AnalysisBundle, dict[str, dict[int, FrameForceResult]]]:
        if self.state.is_running:
            raise RuntimeError("Analiz zaten çalışıyor.")

        math_model = self._math_model()
        proj = self._project()
        if math_model is None or proj is None:
            raise RuntimeError("Aktif sahne veya proje bulunamadı.")

        self.state.is_running = True
        self.state.last_error = None
        try:
            if ensure_seismic:
                self.ensure_seismic()

            opts = self.build_options()
            bundle = CoreAnalysisRunner.run(math_model, proj, opts)
            forces: dict[str, dict[int, FrameForceResult]] = {}

            res = bundle.result
            if (
                self.state.recover_forces
                and res is not None
                and res.mesh is not None
                and res.static_results
            ):
                forces = recover_frame_forces(
                    proj,
                    res.mesh,
                    res.static_results,
                    use_shear_deform=opts.use_shear_deform,
                )

            self.apply_results(bundle, forces, project=proj)
            return bundle, forces
        except Exception as exc:
            self.state.last_error = str(exc)
            raise
        finally:
            self.state.is_running = False

    def apply_results(
        self,
        bundle: AnalysisBundle,
        frame_forces: dict[str, dict[int, FrameForceResult]] | None = None,
        *,
        project: Any = None,
    ) -> None:
        proj = project or self._project()
        st = self.state
        st.bundle = bundle
        st.frame_forces = dict(frame_forces or {})
        st.selected_frame_idx = 0
        st.last_error = bundle.errors[0] if bundle.errors else None

        if proj is not None:
            proj.analysis_results = bundle.result
            proj.analysis_results_path = None
            proj.analysis_results_warning = (
                "; ".join(bundle.errors) if bundle.errors else None
            )

        if bundle.result and bundle.result.static_results:
            case_names = list(bundle.result.static_results.keys())
            if st.selected_static_case not in case_names:
                st.selected_static_case = case_names[0]
        else:
            st.selected_static_case = ""

    def has_results(self) -> bool:
        return self.state.bundle is not None and self.state.bundle.result is not None

    def save_results(self, path: str | Path | None = None) -> Path:
        st = self.state
        if st.bundle is None or st.bundle.result is None:
            raise RuntimeError("Kaydedilecek analiz sonucu bulunamadı.")
        proj = self._project()
        if proj is None:
            raise RuntimeError("Aktif proje bulunamadı.")

        ps = getattr(self.app, "project_service", None)
        project_path = getattr(ps, "file_path", None) if ps is not None else None

        if path:
            target = Path(path)
            if target.suffix.lower() != ".cd4res":
                target = target.with_suffix(".cd4res")
        elif project_path:
            target = Path(project_path).with_suffix(".cd4res")
        else:
            target = Path("analysis_results.cd4res")

        saved_path = save_analysis_results(
            target,
            st.bundle.result,
            frame_forces=st.frame_forces or None,
        )
        resolved_saved = saved_path.resolve()
        if project_path and resolved_saved.parent == Path(project_path).resolve().parent:
            proj.analysis_results_path = saved_path.name
        else:
            proj.analysis_results_path = str(resolved_saved)

        proj.analysis_results_warning = None
        if project_path and ps is not None and hasattr(ps, "save_current"):
            ps.save_current()
        return saved_path

    def clear_results(self) -> None:
        st = self.state
        st.bundle = None
        st.frame_forces.clear()
        st.selected_static_case = ""
        st.selected_frame_idx = 0
        st.last_status = ""
        st.last_error = None
        proj = self._project()
        if proj is not None:
            proj.analysis_results = None
            proj.analysis_results_path = None
            proj.analysis_results_warning = None