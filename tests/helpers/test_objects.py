# tests/helpers/test_objects.py
from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any, Callable, get_args, get_origin, get_type_hints

import app.commands as cmd
from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, get_registry
from app.settings.categories import Category
from core.input_manager import InputManager
from core.selection_manager import SelectionManager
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
        self.viewport_manager = None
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
        self.input = InputManager()
        self.sel_mgr = SelectionManager()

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

