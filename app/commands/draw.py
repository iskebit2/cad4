# app/commands/draw.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.commands.base import CommandMeta, CommandResult, EditAction
from app.commands.registry import command, factory
from app.settings.categories import Category
from domain.element import Area, Frame, Line, Link, Point, Polygon


@dataclass
class StartDrawTool:
    mode: str = "line"
    section_name: str | None = None
    rotation_deg: float = 0.0
    thickness: float | None = None
    prop_name: str | None = None


@dataclass
class StartDrawPoint(StartDrawTool):
    mode: str = "point"


@dataclass
class StartDrawLine(StartDrawTool):
    mode: str = "line"


@dataclass
class StartDrawPoly(StartDrawTool):
    mode: str = "poly"

@dataclass
class StartDrawFrame(StartDrawTool):
    mode: str = "frame"

@dataclass
class StartDrawArea(StartDrawTool):
    mode: str = "area"

@dataclass
class StartDrawLink(StartDrawTool):
    mode: str = "link"

@dataclass
class StartDrawSolid(StartDrawTool):
    mode: str = "solid"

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
    "point": "point",
    "line": "line",
    "poly": "sequential",
    "polygon": "sequential",
    "sequential": "sequential",
    "rect": "rectangle",
    "rectangle": "rectangle",
    "single": "single_point",
    "single_point": "single_point",
    "frame": "frame",
    "link": "link",
    "area": "area",
    "solid": "solid"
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
        self._added_points: list[Point] = []

    def _target_math_model(self):
        return getattr(self.project, "math_model", None)

    def _register_point_if_new(self, math_model, pt: Point | None) -> None:
        if pt is None or not isinstance(pt, Point):
            return
        # Zaten bir Node'a bağlıysa veya math_model.points içinde kayıtlıysa tekrar ekleme
        if getattr(pt, "structural_node", None) is not None:
            return
        pts = getattr(math_model, "points", None)
        if isinstance(pts, dict) and getattr(pt, "unique_id", None) not in pts:
            if hasattr(math_model, "add_point"):
                math_model.add_point(pt)
                self._added_points.append(pt)

    def execute(self) -> CommandResult:
        math_model = self._target_math_model()
        if math_model is None:
            return CommandResult(handled=False, message="Aktif model yok", level="warn")

        self._added_points.clear()

        if isinstance(self.element, Point):
            if hasattr(math_model, "add_point"):
                math_model.add_point(self.element)
            else:
                return CommandResult(handled=False, message="add_point bulunamadı", level="warn")

        elif isinstance(self.element, Line):
            self._register_point_if_new(math_model, getattr(self.element, "p1", None))
            self._register_point_if_new(math_model, getattr(self.element, "p2", None))
            if hasattr(math_model, "add_line"):
                math_model.add_line(self.element)
            else:
                return CommandResult(handled=False, message="add_line bulunamadı", level="warn")

        elif isinstance(self.element, Polygon):
            for pt in getattr(self.element, "points", ()):
                self._register_point_if_new(math_model, pt)
            if hasattr(math_model, "add_polygon"):
                math_model.add_polygon(self.element)
            else:
                return CommandResult(handled=False, message="add_polygon bulunamadı", level="warn")
        elif isinstance(self.element, (Frame, Link)):
            line = self.element.line
            if line is not None:
                self._register_point_if_new(math_model, line.p1)
                self._register_point_if_new(math_model, line.p2)
                if getattr(line, "unique_id", None) not in getattr(math_model, "lines", {}):
                    math_model.add_line(line)
            for nd in (self.element.node_i, self.element.node_j):
                if nd is not None and nd.unique_id not in math_model.nodes:
                    math_model.add_node(nd)
            if isinstance(self.element, Frame):
                math_model.add_frame(self.element)
            else:
                math_model.add_link(self.element)

        elif isinstance(self.element, Area):
            poly = self.element.polygon
            if poly is not None:
                for pt in poly.points:
                    self._register_point_if_new(math_model, pt)
                if getattr(poly, "unique_id", None) not in getattr(math_model, "polygons", {}):
                    math_model.add_polygon(poly)
            for nd in self.element.nodes:
                if nd is not None and nd.unique_id not in math_model.nodes:
                    math_model.add_node(nd)
            math_model.add_area(self.element)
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
        math_model = self._target_math_model()
        if math_model is None:
            return
        math_model.remove_element(self.element)
        for pt in reversed(self._added_points):
            math_model.remove_element(pt)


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
    StartDrawPoint,
    CommandMeta(
        label="Draw Point",
        icon="point",
        category=Category.DRAW,
        visible_in_ui=True,
    ),
)
def _start_draw_point(app, cmd: StartDrawPoint) -> CommandResult:
    return _start_draw_mode(app, "point")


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

@command(
    StartDrawFrame,
    CommandMeta(
        label="Draw Frame",
        icon="line",
        category=Category.DRAW,
        visible_in_ui=True,
    ),
)
def _start_draw_line(app, cmd: StartDrawFrame) -> CommandResult:
    return _start_draw_mode(app, "frame")

@command(
    StartDrawLink,
    CommandMeta(
        label="Draw Link",
        icon="line",
        category=Category.DRAW,
        visible_in_ui=True,
    ),
)
def _start_draw_line(app, cmd: StartDrawLink) -> CommandResult:
    return _start_draw_mode(app, "link")

@command(
    StartDrawArea,
    CommandMeta(
        label="Draw Area",
        icon="poly",
        category=Category.DRAW,
        visible_in_ui=True,
    ),
)
def _start_draw_poly(app, cmd: StartDrawArea) -> CommandResult:
    return _start_draw_mode(app, "area")

@command(CommitDrawnElement)
def _commit_drawn_element(app, cmd: CommitDrawnElement) -> CommandResult:
    if cmd.element is None:
        return CommandResult(handled=False, message="Eleman yok", level="warn")
    ctrl = getattr(app, "edit_controller", None)
    action = _CommitDrawnAction(app.current_project, cmd.element)
    if ctrl is not None:
        return ctrl.commands.execute(action)
    return action.execute()


def _start_interactive_plane(app, mode: str, prefix: str) -> CommandResult:
    from domain.plane import Plane

    def _on_plane_picked(ucs, volume, _vp=None):
        svc = getattr(app, "plane_service", None)
        count = len(svc.planes) + 1 if (svc and hasattr(svc, "planes")) else 1
        plane = Plane(name=f"{prefix}_{count}", ucs=ucs, volume=volume)
        if svc is not None:
            svc.add(plane)
            svc.activate(plane)

    ok = app.view_service.start_viewport_creation(
        mode=mode,
        is_2d=True,
        depth_minus=500.0,
        depth_plus=500.0,
        name_prefix=prefix,
        on_created=_on_plane_picked,
    )
    if not ok:
        return CommandResult(handled=False, message="Nokta seçim aracı hazır değil.", level="warn")
    return CommandResult(handled=True, message=f"Düzlem için sahneden nokta seçin ({mode})...")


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
    return _start_interactive_plane(app, mode="3pt", prefix="Plane3Pt")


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
    return _start_interactive_plane(app, mode="2pt_z", prefix="Plane2PtZ")


@factory("draw")
def _f_draw(args: list[str]):
    return StartDrawTool(mode=args[0] if args else "line")


@factory("draw_point")
def _f_draw_point(args: list[str]):
    return StartDrawPoint()


@factory("draw_line")
def _f_draw_line(args: list[str]):
    return StartDrawLine()

@factory("draw_frame")
def _f_draw_frame(args: list[str]):
    return StartDrawFrame()

@factory("draw_link")
def _f_draw_link(args: list[str]):
    return StartDrawLink()

@factory("draw_poly")
def _f_draw_poly(args: list[str]):
    return StartDrawPoly()

@factory("draw_area")
def _f_draw_area(args: list[str]):
    return StartDrawArea()

