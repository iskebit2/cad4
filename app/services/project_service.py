# app/services/project_service.py
from __future__ import annotations

from dataclasses import dataclass, field
import gzip
import os
from pathlib import Path
import pickle
from typing import TYPE_CHECKING

from core.design.steel_check import (
    compute_model_geometry_hash,
    load_steel_design_results,
    save_steel_design_results,
)
from core.id_manager import IDManager
from core.units import UnitSystem, convert_project_units
from domain.element import Line, Polygon
from domain.project import Project
from logging_config import CadLogger
from tools.project_catalog import ProjectCatalog

if TYPE_CHECKING:
    from app.cad_app import CadApp

logger = CadLogger.get(__name__)

_PICKLE_MAGIC = b"CAD4PKL1"


@dataclass
class ProjectState:
    project: Project = field(default_factory=Project)
    file_path: str | None = None
    model_text: str = "MODEL: YENİ SAHNE"


class ProjectService:
    def __init__(self, app: CadApp) -> None:
        self.app = app
        self.state = ProjectState()
        self.catalog = ProjectCatalog(self.state.project)
        self.dirty = False
        self._base_title = "CAD4"

    @property
    def project(self) -> Project:
        return self.state.project

    @property
    def file_path(self) -> str | None:
        return self.state.file_path

    @property
    def model_text(self) -> str:
        return self.state.model_text

    def replace(
        self,
        project: Project,
        *,
        path: str | None = None,
        model_text: str | None = None,
    ) -> None:
        logger.debug(f"[Project Service] replace {model_text}")
        self.state.project = project
        self.catalog = ProjectCatalog(project)
        self.state.file_path = path or None
        self.dirty = False
        for name in ("pick_service", "draw_service"):
            svc = getattr(self.app, name, None)
            if svc is not None and svc.is_active:
                (svc.cancel(silent=True) if name == "pick_service" else svc.cancel())
        if model_text is not None:
            self.state.model_text = model_text

        if getattr(self.app, "ui", None) is not None:
            logger.debug("[Project Service] ui reset_all:")
            self.app.ui.reset_all()

        if getattr(self.app, "window", None) is not None:
            self.app.window.set_title(model_text)

        for service_name in ("visibility_service", "plane_service", "draw_service"):
            service = getattr(self.app, service_name, None)
            if service is not None:
                reset = getattr(service, "reset", None)
                if callable(reset):
                    reset()
                elif service_name == "visibility_service":
                    clear = getattr(service, "clear", None)
                    if callable(clear):
                        clear()
        analysis = getattr(self.app, "analysis_service", None)
        reset_analysis = getattr(analysis, "reset", None)
        if callable(reset_analysis):
            reset_analysis()

        sel_mgr = self._resolve_sel_mgr()
        if sel_mgr is not None:
            if hasattr(sel_mgr, "bind_model"):
                sel_mgr.bind_model(project.math_model, project.scene)
            sel_mgr.clear()

        logger.debug("[Project Service] _bind_engine_project:")
        self._bind_engine_project(project)
        logger.debug("[Project Service] _notify_ui:")
        self._notify_ui()

    def new(self) -> None:
        self.replace(Project(), path=None, model_text="MODEL: YENİ SAHNE")

    def close(self) -> None:
        self.replace(Project(), path=None, model_text="MODEL: BOŞ SAHNE")

    def load(self, path: str) -> Project:
        target = Path(path)
        if not target.is_file():
            raise FileNotFoundError(f"Proje dosyası bulunamadı: {path}")

        buf = target.read_bytes()
        if buf.startswith(_PICKLE_MAGIC):
            buf = gzip.decompress(buf[len(_PICKLE_MAGIC):])
        proj: Project = pickle.loads(buf)

        self._post_load_repair(proj)
        self._restore_sidecar_results(proj, target)
        self.replace(
            proj,
            path=str(target),
            model_text=f"CAD4 | {target.name}",
        )
        return proj

    def save(self, path: str) -> str:
        target = Path(path)
        if target.suffix.lower() != ".cd4":
            target = target.with_suffix(".cd4")
        target_path = str(target)
        target.parent.mkdir(parents=True, exist_ok=True)

        main_tmp = target.with_name(f"{target.stem}.save_tmp.cd4")
        des_tmp: Path | None = None
        proj = self.state.project
        try:
            raw = pickle.dumps(proj, protocol=pickle.HIGHEST_PROTOCOL)
            main_tmp.write_bytes(_PICKLE_MAGIC + gzip.compress(raw, compresslevel=5))

            if getattr(proj, "steel_design_results", None):
                des_tmp = target.with_name(f"{target.stem}.save_tmp.cd4des")
                current_hash = proj.steel_design_hash or compute_model_geometry_hash(proj)
                saved_des = save_steel_design_results(
                    des_tmp,
                    proj.steel_design_results,
                    geometry_hash=current_hash,
                    design_method=proj.config.steel.design_method,
                )
                proj.steel_design_path = saved_des.name
                proj.steel_design_hash = current_hash

            os.replace(str(main_tmp), target_path)
            if des_tmp is not None:
                os.replace(str(des_tmp), str(target.with_suffix(".cd4des")))
        finally:
            for tmp in (main_tmp, des_tmp):
                if tmp is not None:
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        pass

        self.state.file_path = target_path
        self.state.model_text = f"MODEL: {target.name}"
        self.mark_clean()
        return target_path

    @staticmethod
    def _post_load_repair(proj: Project) -> None:
        mm = proj.math_model
        for ln in mm.lines.values():
            if isinstance(ln, Line) and hasattr(ln, "_bind_points"):
                ln._bind_points()
        for pg in mm.polygons.values():
            if isinstance(pg, Polygon) and hasattr(pg, "_bind_points"):
                pg._bind_points()

        max_id = max(mm.all_elements.keys(), default=0)
        if max_id > 0:
            IDManager.sync_counter(max_id)

        proj.ensure_defaults()
        mm.mark_dirty()

    def mark_dirty(self) -> None:
        self.dirty = True
        cad_window = getattr(self.app, "cad_window", None)
        window = getattr(cad_window, "window", None)
        if cad_window is not None and window is not None:
            try:
                import glfw
                glfw.set_window_title(window, f"{cad_window.title.rstrip('*')}*")
            except Exception:
                pass

    def mark_clean(self) -> None:
        self.dirty = False
        cad_window = getattr(self.app, "cad_window", None)
        window = getattr(cad_window, "window", None)
        if cad_window is not None and window is not None:
            try:
                import glfw
                glfw.set_window_title(window, cad_window.title.rstrip("*"))
            except Exception:
                pass

    def save_current(self) -> bool:
        if not self.state.file_path:
            return False
        self.save(self.state.file_path)
        return True

    def set_unit_system(self, unit_system: UnitSystem, *, reason: str = "ui") -> bool:
        if self.state.project.unit_system == unit_system:
            return False
        convert_project_units(self.state.project, unit_system, reason=reason)
        self._refresh_engine_after_unit_change()
        self._notify_ui(unit_changed=True)
        return True

    def _save_sidecar_results(self, target: Path) -> None:
        proj = self.state.project
        if not getattr(proj, "steel_design_results", None):
            return
        des_target = target.with_suffix(".cd4des")
        current_hash = proj.steel_design_hash or compute_model_geometry_hash(proj)
        saved_des = save_steel_design_results(
            des_target,
            proj.steel_design_results,
            geometry_hash=current_hash,
            design_method=proj.config.steel.design_method,
        )
        proj.steel_design_path = saved_des.name
        proj.steel_design_hash = current_hash

    def _restore_sidecar_results(self, proj: Project, project_path: Path) -> None:
        proj.steel_design_warning = None
        base_dir = project_path.parent
        des_candidate: Path | None = None
        if getattr(proj, "steel_design_path", None):
            ref = Path(proj.steel_design_path)
            des_candidate = ref if ref.is_absolute() else (base_dir / ref)
        if des_candidate is None or not des_candidate.is_file():
            fallback = project_path.with_suffix(".cd4des")
            if fallback.is_file():
                des_candidate = fallback

        if des_candidate is not None and des_candidate.is_file():
            results, manifest = load_steel_design_results(des_candidate)
            proj.steel_design_results = results
            proj.steel_design_path = des_candidate.name
            saved_hash = manifest.get("geometry_hash")
            proj.steel_design_hash = saved_hash
            current_hash = compute_model_geometry_hash(proj)
            if saved_hash and saved_hash != current_hash:
                proj.steel_design_warning = (
                    "Geometri veya kombinasyonlar değişti; çelik tahkik sonuçları güncel değil."
                )
        elif getattr(proj, "steel_design_path", None):
            proj.steel_design_warning = (
                f"Tahkik dosyası diskte bulunamadı: {proj.steel_design_path}"
            )

    def _sync_grid_and_selection(self, project: Project) -> None:
        eng = getattr(self.app, "engine", None)
        if eng is None:
            return

        grid_r = getattr(eng, "grid", None)
        if grid_r is not None and project.scene is not None and getattr(project.scene, "grid", None):
            if hasattr(grid_r, "set_grid"):
                grid_r.set_grid(project.scene.grid)
            if hasattr(grid_r, "mark_dirty"):
                grid_r.mark_dirty()

        sel_mgr = self._resolve_sel_mgr()
        if sel_mgr is not None:
            if hasattr(sel_mgr, "bind_model"):
                sel_mgr.bind_model(project.math_model, project.scene)
            sel_mgr.clear()

        if hasattr(eng, "clear_hover"):
            eng.clear_hover()

    def _bind_engine_project(self, project: Project) -> None:
        eng = getattr(self.app, "engine", None)
        if eng is None or project.scene is None:
            return

        project.math_model.refresh_bounds()
        project.scene.refresh_bounds()
        eng.set_scene(project)

        ctrl = getattr(self.app, "edit_controller", None) or getattr(eng, "edit", None)
        if ctrl is not None and getattr(ctrl, "commands", None) is not None:
            ctrl.commands.clear()

        self._sync_grid_and_selection(project)

        vm = getattr(self.app, "viewport_manager", None)
        if vm is not None:
            vm.invalidate_all()

        self._fit_viewports()
        eng.fit_view()

    def _fit_viewports(self) -> None:
        eng = getattr(self.app, "engine", None)
        vm = getattr(self.app, "viewport_manager", None)
        if eng is None or vm is None:
            return
        get_bounds = getattr(eng, "combined_bounds", None) or getattr(eng, "_combined_bounds", None)
        if get_bounds is None:
            return
        bounds = get_bounds()
        if bounds is None:
            return
        vp_iter = vm.viewports.values() if isinstance(vm.viewports, dict) else vm.viewports
        for vp in vp_iter:
            vp.camera.update_bounds(bounds.center, bounds.size)
            vp.camera.focus_on_model()

    def _refresh_engine_after_unit_change(self) -> None:
        eng = getattr(self.app, "engine", None)
        if eng is None:
            return
        p = self.state.project
        p.math_model.units = p.unit_system.value
        if p.scene is not None:
            p.scene.units = p.unit_system.value
        for el in p.math_model.all_elements.values():
            if hasattr(el, "mark_dirty"):
                el.mark_dirty()

        grid_r = getattr(eng, "grid", None)
        if grid_r is not None and p.scene is not None and getattr(p.scene, "grid", None):
            if hasattr(grid_r, "set_grid"):
                grid_r.set_grid(p.scene.grid)
            if hasattr(grid_r, "mark_dirty"):
                grid_r.mark_dirty()

        p.math_model.mark_dirty()
        p.math_model.refresh_bounds()
        if p.scene is not None:
            p.scene.mark_dirty()
            p.scene.refresh_bounds()
        eng.update_geo(p)
        p.math_model.clear_dirty()

        vm = getattr(self.app, "viewport_manager", None)
        if vm is not None:
            vm.invalidate_all()
        self._fit_viewports()
        eng.fit_view()

    def _notify_ui(self, unit_changed: bool = False) -> None:
        ui = getattr(self.app, "ui", None)
        if ui is None:
            return
        ui.on_project_changed()
        if unit_changed:
            ui.on_unit_changed()

    def _resolve_sel_mgr(self):
        sel_mgr = getattr(self.app, "sel_mgr", None)
        if sel_mgr is not None:
            return sel_mgr
        eng = getattr(self.app, "engine", None)
        return getattr(eng, "sel_mgr", None) if eng is not None else None