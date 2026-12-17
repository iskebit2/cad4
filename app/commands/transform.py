"""Taşı / Kopyala / Döndür komutları.

Sayısal komutlar (CLI):   move dx dy [dz]  |  copy dx dy dz [n]  |  rotate açı [cx cy [cz]] [copy]
Etkileşimli (argümansız): move  |  copy  |  rotate   (nokta seçtirir, sonra sayısal komutu kuyruğa atar)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable

from app.services.pick_service import notify
from app.settings.categories import Category

from app.commands.base import CommandMeta, CommandResult
from app.commands.edit_controller import EditResult
from app.commands.elements import ReplicateSelected
from app.commands.registry import command, factory
from app.commands.transform_math import rotation, signed_angle_deg, translation, ucs_normal


@dataclass
class MoveSelected:
    dx: float = 0.0
    dy: float = 0.0
    dz: float = 0.0


@dataclass
class RotateSelected:
    angle_deg: float = 0.0
    cx: float = 0.0
    cy: float = 0.0
    cz: float = 0.0
    ax: float = 0.0
    ay: float = 0.0
    az: float = 1.0
    make_copy: bool = False


@dataclass
class StartMove:
    pass


@dataclass
class StartCopy:
    pass


@dataclass
class StartRotate:
    pass


def _selection(app) -> tuple[Any, list[Any], CommandResult | None]:
    eng = getattr(app, "engine", None)
    ctrl = getattr(app, "edit_controller", None)
    if eng is None or eng.sel_mgr is None or ctrl is None:
        return None, [], CommandResult(handled=False)
    selected = list(eng.sel_mgr.get_selected())
    if not selected:
        return ctrl, [], CommandResult(handled=True, message="Seçili eleman yok.", level="warn")
    return ctrl, selected, None


def _to_result(res: EditResult) -> CommandResult:
    return CommandResult(
        handled=True,
        geometry_dirty=res.ok,
        project_dirty=res.ok,
        message=res.message,
        level="success" if res.ok else "warn",
    )


def _begin_pick(app, prompts: list[str], on_done: Callable[[list[Any]], None], title: str) -> CommandResult:
    svc = getattr(app, "pick_service", None)
    if svc is None:
        return CommandResult(handled=False, message="PickService bulunamadı.", level="error")
    svc.start(prompts, on_done, title=title)
    return CommandResult(handled=True)


def _view_axis(app) -> tuple[float, float, float]:
    vm = getattr(app, "viewport_manager", None)
    vp = getattr(vm, "active", None) if vm is not None else None
    if vp is not None and getattr(vp, "is_2d", False):
        return ucs_normal(getattr(vp, "ucs", None))
    return (0.0, 0.0, 1.0)


@command(
    MoveSelected,
    CommandMeta(label="Seçilileri Taşı (sayısal)", category=Category.EDIT, visible_in_ui=False),
)
def _move_selected(app, cmd: MoveSelected) -> CommandResult:
    ctrl, selected, early = _selection(app)
    if early is not None:
        return early
    return _to_result(ctrl.transform(selected, translation(cmd.dx, cmd.dy, cmd.dz), label="Taşı"))


@command(
    RotateSelected,
    CommandMeta(label="Seçilileri Döndür (sayısal)", category=Category.EDIT, visible_in_ui=False),
)
def _rotate_selected(app, cmd: RotateSelected) -> CommandResult:
    ctrl, selected, early = _selection(app)
    if early is not None:
        return early
    if not all(math.isfinite(v) for v in (cmd.angle_deg, cmd.cx, cmd.cy, cmd.cz, cmd.ax, cmd.ay, cmd.az)):
        return CommandResult(handled=False, message="Geçersiz sayı.", level="warn")
    try:
        fn = rotation((cmd.cx, cmd.cy, cmd.cz), (cmd.ax, cmd.ay, cmd.az), cmd.angle_deg)
    except ValueError as exc:
        return CommandResult(handled=False, message=str(exc), level="warn")
    if cmd.make_copy:
        return _to_result(ctrl.copy(selected, [fn], label="Döndür+Kopyala"))
    return _to_result(ctrl.transform(selected, fn, label="Döndür"))


@command(
    StartMove,
    CommandMeta(
        label="Taşı",
        icon="move",
        category=Category.EDIT,
        default_shortcut="M",
        quick=True,
        tooltip="Seçili elemanları taban ve hedef nokta ile taşı",
        visible_in_ui=True,
    ),
)
def _start_move(app, cmd: StartMove) -> CommandResult:
    _ctrl, _selected, early = _selection(app)
    if early is not None:
        return early

    def done(pts) -> None:
        base, target = pts
        app.put_command(MoveSelected(target.x - base.x, target.y - base.y, target.z - base.z))

    return _begin_pick(app, ["Taban noktası", "Hedef nokta"], done, "Taşı")


@command(
    StartCopy,
    CommandMeta(
        label="Kopyala",
        icon="copy",
        category=Category.EDIT,
        default_shortcut="Shift+C",
        quick=True,
        tooltip="Seçili elemanları taban ve hedef nokta ile kopyala",
        visible_in_ui=True,
    ),
)
def _start_copy(app, cmd: StartCopy) -> CommandResult:
    _ctrl, _selected, early = _selection(app)
    if early is not None:
        return early

    def done(pts) -> None:
        base, target = pts
        app.put_command(
            ReplicateSelected(dx=target.x - base.x, dy=target.y - base.y, dz=target.z - base.z, count=1)
        )

    return _begin_pick(app, ["Taban noktası", "Hedef nokta"], done, "Kopyala")


@command(
    StartRotate,
    CommandMeta(
        label="Döndür",
        icon="rotate",
        category=Category.EDIT,
        default_shortcut="R",
        quick=True,
        tooltip="Seçili elemanları merkez ve iki nokta (başlangıç/hedef açı) ile döndür",
        visible_in_ui=True,
    ),
)
def _start_rotate(app, cmd: StartRotate) -> CommandResult:
    _ctrl, _selected, early = _selection(app)
    if early is not None:
        return early
    axis = _view_axis(app)

    def done(pts) -> None:
        c, a, b = pts
        try:
            angle = signed_angle_deg((c.x, c.y, c.z), (a.x, a.y, a.z), (b.x, b.y, b.z), axis)
        except ValueError as exc:
            notify(app, str(exc), "warn")
            return
        app.put_command(
            RotateSelected(
                angle_deg=angle, cx=c.x, cy=c.y, cz=c.z, ax=axis[0], ay=axis[1], az=axis[2]
            )
        )

    return _begin_pick(
        app, ["Dönme merkezi", "Referans nokta (başlangıç açısı)", "Yeni nokta (hedef açı)"], done, "Döndür"
    )


def _nums(args: list[str]) -> list[float] | None:
    """Türkçe ondalık virgülünü de kabul eder (1,5 → 1.5)."""
    try:
        out = [float(a.replace(",", ".")) for a in args]
    except ValueError:
        return None
    return out if all(math.isfinite(v) for v in out) else None


@factory("move")
def _f_move(args: list[str]):
    if not args:
        return StartMove()
    nums = _nums(args)
    if nums is None or len(nums) not in (2, 3):
        return None
    return MoveSelected(*nums, *([0.0] * (3 - len(nums))))


@factory("copy")
def _f_copy(args: list[str]):
    if not args:
        return StartCopy()
    nums = _nums(args[:3])
    if nums is None or len(nums) != 3 or len(args) > 4:
        return None
    count = 1
    if len(args) == 4:
        if not args[3].strip().lstrip("+").isdigit():
            return None
        count = int(args[3])
    if count < 1:
        return None
    return ReplicateSelected(dx=nums[0], dy=nums[1], dz=nums[2], count=count)


@factory("rotate")
def _f_rotate(args: list[str]):
    if not args:
        return StartRotate()
    make_copy = args[-1].lower() in ("copy", "kopya")
    if make_copy:
        args = args[:-1]
    nums = _nums(args)
    if nums is None or not 1 <= len(nums) <= 4:
        return None
    angle, *rest = nums
    center = [*rest, *([0.0] * (3 - len(rest)))]
    return RotateSelected(angle_deg=angle, cx=center[0], cy=center[1], cz=center[2], make_copy=make_copy)
