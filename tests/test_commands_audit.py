# tests/test_commands_audit.py
from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any, get_args, get_origin, get_type_hints

import app.commands as cmd
from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, get_registry
from app.settings.categories import Category
from logging_config import CadLogger

logger = CadLogger.get(__name__)

DEFAULT_TEST_PROJECT = r"D:\Program\cad4\model3.cd4"


@dataclasses.dataclass
class RunAllCommandTests:
    """Gerçek proje verisiyle app.commands altındaki komutları örnekleyip test eder."""

    project_path: str = DEFAULT_TEST_PROJECT
    include_destructive: bool = False
    restore_project: bool = True
    seed_selection: bool = True


_DESTRUCTIVE_NAMES = {
    "NewProject",
    "CloseProject",
    "OpenProject",
    "ReplaceProject",
    "ImportS2K",
    "SaveProject",
    "SaveProjectAs",
    "QuitApp",
    "RunAllCommandTests",
}


class HeadlessEngineStub:
    """OpenGL bağlamı açılmadığında view/visibility/selection komutlarının mantığını test eder."""

    def __init__(self, project: Any) -> None:
        self.w = 1280
        self.h = 800
        self.scene = getattr(project, "scene", None)
        self.math_model = getattr(project, "math_model", None)
        self.renderer = None
        self.presentation_renderer = None
        self.interaction_renderer = None
        self.viewport_create_tool = None
        self.show: dict[str, bool] = {
            "scene": True,
            "grid": True,
            "polygon": True,
            "lines": True,
            "area": True,
            "frame": True,
            "link": True,
            "node": True,
            "restraint": True,
            "interaction": True,
            "snap": True,
            "tool_preview": True,
            "presentation_any": True,
            "loads": True,
            "zones": False,
            "wind_vector": True,
            "labels": True,
            "grid_labels": False,
            "selected_labels": True,
            "global_axis": True,
            "local_axes": False,
            "plane_preview": False,
        }
        self._selected: list[Any] = []
        class _InpMgr:
            def __init__(self, owner: "HeadlessEngineStub") -> None:
                self._owner = owner
                
        class _SelMgr:
            def __init__(self, owner: "HeadlessEngineStub") -> None:
                self._owner = owner
                self._listeners: list = []
                self.named_selections = {}
        
            def subscribe(self, fn) -> None:        # ★ yeni
                if fn not in self._listeners:
                    self._listeners.append(fn)
        
            def unsubscribe(self, fn) -> None:      # ★ yeni
                if fn in self._listeners:
                    self._listeners.remove(fn)

            def get_selected(self) -> list[Any]:
                return list(self._owner._selected)

            def select(self, el: Any, additive: bool = False) -> None:
                if not additive:
                    self._owner._selected = [el]
                elif el not in self._owner._selected:
                    self._owner._selected.append(el)

            def select_multiple(self, items: list[Any], mode: Any = None) -> None:
                self._owner._selected = list(items)

            def clear(self) -> None:
                self._owner._selected.clear()

        self.sel_mgr = _SelMgr(self)
        self.input = _InpMgr(self)

    def set_scene(self, *arg):
        pass

    def tick(self):
        pass

    def clear_hover(self) -> None:
        pass

    def fit_view(self) -> None:
        pass

    def update_geo(self, project: Any = None) -> None:
        if project is not None:
            self.scene = getattr(project, "scene", None)
            self.math_model = getattr(project, "math_model", None)


class _ProjectProbe:
    """Açılan projeden gerçek eleman, kesit, yük deseni ve aks ID'lerini toplar."""

    def __init__(self, project: Any) -> None:
        self.project = project
        self.mm = getattr(project, "math_model", None)
        self.scene = getattr(project, "scene", None)

        self.node_ids: list[int] = list(getattr(self.mm, "nodes", {}).keys())
        self.frame_ids: list[int] = list(getattr(self.mm, "frames", {}).keys())
        self.area_ids: list[int] = list(getattr(self.mm, "areas", {}).keys())
        self.link_ids: list[int] = list(getattr(self.mm, "links", {}).keys())

        poly_dict = getattr(self.mm, "polygons", None) or {}
        self.polygon_ids: list[int] = list(poly_dict.keys())
        self.all_ids: list[int] = list(getattr(self.mm, "all_elements", {}).keys())

        loads = getattr(project, "loads", None)
        patterns = getattr(loads, "patterns", None) or getattr(project, "load_patterns", None) or {}
        self.pattern_names: list[str] = list(patterns.keys()) if isinstance(patterns, dict) else []

        sections = getattr(project, "sections", None) or {}
        self.section_names: list[str] = list(sections.keys()) if isinstance(sections, dict) else []

        materials = getattr(project, "materials", None) or {}
        self.material_names: list[str] = list(materials.keys()) if isinstance(materials, dict) else []

        grid = getattr(self.scene, "grid", None) or getattr(project, "grid", None)
        z_coords = list(getattr(grid, "z_coords", []) or [])
        self.grid_ordinate: float = float(z_coords[0]) if z_coords else 0.0

    def sample_elements(self, limit: int = 3) -> list[Any]:
        if self.mm is None:
            return []
        out: list[Any] = []
        for pool in (
            getattr(self.mm, "frames", {}).values(),
            getattr(self.mm, "nodes", {}).values(),
            getattr(self.mm, "areas", {}).values(),
        ):
            for el in pool:
                out.append(el)
                if len(out) >= limit:
                    return out
        return out


def _build_realistic_instance(cmd_type: type, reg: Any, probe: _ProjectProbe) -> tuple[bool, Any | None, str]:
    name = cmd_type.__name__

    # Projeden gerçek ID/değer gerektiren komutlar için özel örnekler
    n0 = probe.node_ids[0] if len(probe.node_ids) > 0 else 1
    n1 = probe.node_ids[1] if len(probe.node_ids) > 1 else n0
    n2 = probe.node_ids[2] if len(probe.node_ids) > 2 else n1
    f0 = probe.frame_ids[0] if probe.frame_ids else n0
    p0 = probe.polygon_ids[0] if probe.polygon_ids else 1
    target_uid = f0 or n0 or 1
    pat_name = probe.pattern_names[0] if probe.pattern_names else "DEAD"
    sec_name = probe.section_names[0] if probe.section_names else ""
    mat_name = probe.material_names[0] if probe.material_names else ""

    special_kwargs: dict[str, dict[str, Any]] = {
        "AddFrame": {"node_i": n0, "node_j": n1, "section_name": sec_name},
        "AddLink": {"node_i": n0, "node_j": n1},
        "AddArea": {"nodes": [n0, n1, n2]},
        "ElementToPlane": {"element_id": p0, "kind": "poly"} if probe.polygon_ids else {"element_id": f0, "kind": "frame"},
        "SelectElements": {"uids": [target_uid]},
        "DeleteElements": {"uids": [target_uid]},
        "Hide": {"uids": [target_uid]},
        "Unhide": {"uids": [target_uid]},
        "ShowOnly": {"uids": [target_uid]},
        "UpdateElementFields": {"uid": target_uid, "values": {"label": "AUDIT_TEST"}},
        "BulkUpdate": {"uids": [target_uid], "changes": {"label": "AUDIT_BULK"}},
        "PropagateGeometryChange": {"uid": n0},
        "ConvertFramesToLinks": {"uids": [f0]} if probe.frame_ids else {"uids": [target_uid]},
        "AssignPolygonAreaLoad": {"polygon_id": p0, "pattern": pat_name, "value": -1.5},
        "RemovePolygonAreaLoad": {"polygon_id": p0, "pattern": pat_name},
        "ResetWindZoneOverride": {"polygon_id": p0},
        "ApplyPolygonAssoc": {"polygon_id": p0},
        "ToggleShow": {"key": "grid"},
        "SetUnitSystem": {"unit_system": "N, mm, C"},
        "OpenGridViewport": {"axis": "z", "ordinate": probe.grid_ordinate},
        "AddDefinition": {"kind": "material", "name": "AUDIT_MAT", "data": {"name": "AUDIT_MAT"}},
        "RenameDefinition": {"kind": "material", "old_name": mat_name or "AUDIT_MAT", "new_name": mat_name or "AUDIT_MAT"},
        "UpdateDefinition": {"kind": "material", "name": mat_name or "AUDIT_MAT", "data": {}},
        "RemoveDefinition": {"kind": "material", "name": "AUDIT_MAT"},
    }

    if name in special_kwargs and dataclasses.is_dataclass(cmd_type):
        valid_fields = {f.name for f in dataclasses.fields(cmd_type)}
        filtered = {k: v for k, v in special_kwargs[name].items() if k in valid_fields}
        try:
            return True, cmd_type(**filtered), ""
        except Exception:
            pass  # Alan adı farklıysa genel fallback'e düş

    if name in getattr(reg, "_types_by_class", {}):
        inst = reg.build(name, [])
        if inst is not None:
            return True, inst, ""

    if not dataclasses.is_dataclass(cmd_type):
        try:
            return True, cmd_type(), ""
        except Exception as exc:
            return False, None, f"Örneklenemedi: {exc}"

    try:
        hints = get_type_hints(cmd_type)
    except Exception:
        hints = {}

    kwargs: dict[str, Any] = {}
    for f in dataclasses.fields(cmd_type):
        has_default = (
            f.default is not dataclasses.MISSING
            or f.default_factory is not dataclasses.MISSING
        )
        if has_default:
            continue
        target_t = hints.get(f.name, str)
        kwargs[f.name] = _dummy_value_for_type(target_t, f.name, probe)

    try:
        return True, cmd_type(**kwargs), ""
    except Exception as exc:
        return False, None, f"Dataclass kurulamadı ({kwargs}): {exc}"


def _dummy_value_for_type(tp: Any, field_name: str, probe: _ProjectProbe) -> Any:
    low = field_name.lower()
    origin = get_origin(tp)
    if origin is list:
        args = get_args(tp)
        inner = args[0] if args else int
        if inner is int and "node" in low and len(probe.node_ids) >= 3:
            return probe.node_ids[:3]
        return [_dummy_value_for_type(inner, field_name, probe)]
    if tp is bool:
        return False
    if tp is int:
        if "poly" in low and probe.polygon_ids:
            return probe.polygon_ids[0]
        if "frame" in low and probe.frame_ids:
            return probe.frame_ids[0]
        if "node" in low and probe.node_ids:
            return probe.node_ids[0]
        if probe.all_ids:
            return probe.all_ids[0]
        return 1
    if tp is float:
        return 1.0
    if tp is str:
        if "unit" in low:
            return "N, mm, C"
        if "axis" in low:
            return "z"
        if "preset" in low:
            return "iso"
        if "mode" in low:
            return "line"
        if "key" in low:
            return "grid"
        if "pattern" in low and probe.pattern_names:
            return probe.pattern_names[0]
        if "section" in low and probe.section_names:
            return probe.section_names[0]
        if "material" in low and probe.material_names:
            return probe.material_names[0]
        if "name" in low:
            return "iso"
        return "test"
    return "test"


@command(
    RunAllCommandTests,
    meta=CommandMeta(
        label="Tüm Komutları Test Et (Gerçek Proje)",
        category=Category.TOOLS,
        tooltip="Diskteki projeyi açıp app.commands altındaki komutları test eder",
    ),
)
def handle_run_all_command_tests(app: Any, cmd_obj: RunAllCommandTests) -> CommandResult:
    reg = get_registry()
    types_map = reg.all_types()

    ps = getattr(app, "project_service", None)
    orig_project = getattr(ps, "project", None) if ps is not None else None
    orig_path = getattr(ps, "file_path", None) if ps is not None else None
    orig_label = getattr(ps, "model_text", None) if ps is not None else None

    if cmd_obj.project_path and Path(cmd_obj.project_path).is_file():
        open_res = app.execute_command(cmd.OpenProject(path=cmd_obj.project_path))
        if not open_res.handled or open_res.level == "error":
            return CommandResult(
                handled=False,
                message=f"Test projesi açılamadı ({cmd_obj.project_path}): {open_res.message}",
                level="error",
            )

    proj = getattr(app, "current_project", None)
    if getattr(app, "engine", None) is None:
        app.engine = HeadlessEngineStub(proj)

    probe = _ProjectProbe(proj)

    failures: list[str] = []
    passed = 0
    skipped = 0

    # Silme komutlarını sona bırak ki diğer komutlar gerçek elemanlarla çalışsın
    ordered_items = sorted(
        types_map.items(),
        key=lambda kv: (1 if "Delete" in kv[0] or "Remove" in kv[0] else 0, kv[0]),
    )

    for class_name, cmd_type in ordered_items:
        if not cmd_obj.include_destructive and class_name in _DESTRUCTIVE_NAMES:
            skipped += 1
            continue

        if cmd_obj.seed_selection and getattr(app.engine, "sel_mgr", None) is not None:
            sample = probe.sample_elements(limit=2)
            if sample:
                app.engine.sel_mgr.select_multiple(sample)

        ok_build, instance, build_err = _build_realistic_instance(cmd_type, reg, probe)
        if not ok_build or instance is None:
            failures.append(f"[BUILD] {class_name}: {build_err}")
            continue

        try:
            res: CommandResult = app.execute_command(instance)
        except Exception as exc:
            failures.append(f"[EXEC-EXC] {class_name}: {type(exc).__name__}: {exc}")
            continue

        if res is None:
            failures.append(f"[EXEC-NONE] {class_name}: CommandResult None döndü")
        elif not res.handled or res.level == "error":
            failures.append(
                f"[RESULT] {class_name}: handled={res.handled}, level={res.level}, msg={res.message!r}"
            )
        else:
            passed += 1

    if cmd_obj.restore_project and ps is not None and orig_project is not None:
        try:
            ps.replace(orig_project, path=orig_path, model_text=orig_label)
        except Exception as exc:
            failures.append(f"[RESTORE] Proje geri yüklenemedi: {exc}")

    summary = (
        f"Gerçek proje komut testi ({Path(cmd_obj.project_path).name}): "
        f"{passed} başarılı, {len(failures)} hata, {skipped} atlandı."
    )
    if failures:
        detail = "\n".join(failures)
        logger.warning("%s\n%s", summary, detail)
        return CommandResult(
            handled=True,
            geometry_dirty=True,
            message=f"{summary}\n{detail}",
            level="error",
        )

    logger.info(summary)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=summary,
        level="success",
    )


def run_command_audit(
    project_path: str = DEFAULT_TEST_PROJECT,
    *,
    include_destructive: bool = False,
    restore_project: bool = False,
) -> CommandResult:
    from app.cad_app import CadApp

    app = CadApp(width=1280, height=800)
    res = app.execute_command(
        RunAllCommandTests(
            project_path=project_path,
            include_destructive=include_destructive,
            restore_project=restore_project,
        )
    )
    print(res.message, flush=True)
    return res


if __name__ == "__main__":
    audit_res = run_command_audit()
    raise SystemExit(0 if audit_res.level != "error" else 1)