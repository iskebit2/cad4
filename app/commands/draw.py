# app/commands/draw.py

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.commands.base import CommandMeta, CommandResult, EditAction
from app.commands.registry import command, factory
from app.settings.categories import Category


@dataclass
class StartDrawTool:
    mode: str = "line"


@dataclass
class StartDrawLine(StartDrawTool):
    mode: str = "line"


@dataclass
class StartDrawPoly(StartDrawTool):
    mode: str = "poly"


@dataclass
class CommitDrawnElement:
    element: Any = None


@dataclass
class StartPlane3pt:
    pass


@dataclass
class StartPlane2ptZ:
    pass


_DRAW_MODES = {
    "line": "line",
    "poly": "sequential",
    "polygon": "sequential",
    "sequential": "sequential",
    "rect": "rectangle",
    "rectangle": "rectangle",
    "single": "single_point",
    "single_point": "single_point",
}


def _get_draw_service(app):
    svc = getattr(app, "draw_service", None)
    if svc is not None:
        return svc
    eng = getattr(app, "engine", None)
    return getattr(eng, "draw_mgr", None) if eng is not None else None


class _CommitDrawnAction(EditAction):
    def __init__(self, project, element: Any) -> None:
        self.project = project
        self.element = element

    def execute(self) -> CommandResult:
        from domain.line import Line
        from domain.polygon import Polygon

        if isinstance(self.element, Line):
            self.project.add_line(self.element)
        elif isinstance(self.element, Polygon):
            self.project.add_polygon(self.element)
        else:
            return CommandResult(
                handled=False,
                message=f"Desteklenmeyen: {type(self.element).__name__}",
                level="warn",
            )
        return CommandResult(
            handled=True,
            geometry_dirty=True,
            message=f"{type(self.element).__name__} oluşturuldu",
            level="success",
        )

    def undo(self) -> None:
        from domain.line import Line
        from domain.polygon import Polygon

        if isinstance(self.element, Line):
            self.project.lines.pop(getattr(self.element, "unique_id", None), None)
        elif isinstance(self.element, Polygon):
            self.project.polygons.pop(getattr(self.element, "unique_id", None), None)


def _start_draw_mode(app, raw_mode: str) -> CommandResult:
    draw_svc = _get_draw_service(app)
    if draw_svc is None:
        return CommandResult(handled=False, message="DrawService bulunamadı", level="warn")
    mode = _DRAW_MODES.get(raw_mode.lower().strip())
    if mode is None:
        return CommandResult(handled=True, message=f"Geçersiz mod: {raw_mode}", level="warn")
    draw_svc.start(mode=mode)
    return CommandResult(handled=True, message=f"Çizim modu: {mode}")


@command(StartDrawTool)
def _start_draw_tool(app, cmd: StartDrawTool) -> CommandResult:
    return _start_draw_mode(app, cmd.mode)


@command(
    StartDrawLine,
    CommandMeta(
        label="Draw Line",
        icon="line",
        category=Category.DRAW,
        visible_in_ui=True,
    ),
)
def _start_draw_line(app, cmd: StartDrawLine) -> CommandResult:
    return _start_draw_mode(app, "line")


@command(
    StartDrawPoly,
    CommandMeta(
        label="Draw Poly",
        icon="poly",
        category=Category.DRAW,
        visible_in_ui=True,
    ),
)
def _start_draw_poly(app, cmd: StartDrawPoly) -> CommandResult:
    return _start_draw_mode(app, "poly")


@command(CommitDrawnElement)
def _commit_drawn_element(app, cmd: CommitDrawnElement) -> CommandResult:
    if cmd.element is None:
        return CommandResult(handled=False, message="Eleman yok", level="warn")
    ctrl = getattr(app, "edit_controller", None)
    action = _CommitDrawnAction(app.current_project, cmd.element)
    if ctrl is not None:
        return ctrl.commands.execute(action)
    return action.execute()


@command(
    StartPlane3pt,
    CommandMeta(
        label="3 Nokta ile Düzlem",
        icon="start_plane3pt",
        category=Category.DRAW,
        visible_in_ui=True,
    ),
)
def _start_plane_3pt(app, cmd: StartPlane3pt) -> CommandResult:
    plane_svc = getattr(app, "plane_service", None)
    if plane_svc is not None and hasattr(plane_svc, "start_3pt"):
        plane_svc.start_3pt()
        return CommandResult(handled=True)
    pdm = getattr(app.engine, "plane_draw_mgr", None) if app.engine else None
    if pdm is None:
        return CommandResult(handled=False)
    if pdm.is_active:
        pdm.cancel()
    pdm.start_3pt()
    return CommandResult(handled=True)


@command(
    StartPlane2ptZ,
    CommandMeta(
        label="2 Nokta + Z Düzlem",
        icon="start_plane2pt_z",
        category=Category.DRAW,
        visible_in_ui=True,
    ),
)
def _start_plane_2pt_z(app, cmd: StartPlane2ptZ) -> CommandResult:
    plane_svc = getattr(app, "plane_service", None)
    if plane_svc is not None and hasattr(plane_svc, "start_2pt_z"):
        plane_svc.start_2pt_z()
        return CommandResult(handled=True)
    pdm = getattr(app.engine, "plane_draw_mgr", None) if app.engine else None
    if pdm is None:
        return CommandResult(handled=False)
    if pdm.is_active:
        pdm.cancel()
    pdm.start_2pt_z()
    return CommandResult(handled=True)


@factory("draw")
def _f_draw(args: list[str]):
    return StartDrawTool(mode=args[0] if args else "line")


@factory("draw_line")
def _f_draw_line(args: list[str]):
    return StartDrawLine()


@factory("draw_poly")
def _f_draw_poly(args: list[str]):
    return StartDrawPoly()