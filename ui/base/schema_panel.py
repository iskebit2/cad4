# ui/base/schema_panel.py
from __future__ import annotations

import copy
import dataclasses as dc
from typing import Any

from imgui_bundle import imgui

import app.commands as cmd
from app.commands.base import BulkPlan
from app.settings.categories import Category
from ui.base.panel_base import PanelBase
from ui.helpers.panel_actions import draw_apply_bar
from ui.helpers.schema_renderer import SchemaRenderer
from ui.helpers.schemas import _SCHEMAS

_POOLS = ("nodes", "frames", "areas", "links", "polygons", "points", "lines", "solids")
_SKIP = {"point", "structural_node", "structural_elem", "needs_update", "connected"}
_SUBS = ("restraint", "spring", "mass", "added_mass")


def _snap(v: Any) -> Any:
    return v if isinstance(v, (int, float, str, bool, type(None))) else copy.deepcopy(v)


def _same(a: Any, b: Any, depth: int = 0) -> bool:
    if a is b:
        return True
    if depth > 2:
        return False
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-9
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y, depth + 1) for x, y in zip(a, b))
    if dc.is_dataclass(a) and type(a) is type(b):
        return all(_same(getattr(a, f.name), getattr(b, f.name), depth + 1) for f in dc.fields(a))
    return a == b


def _apply_field(el: Any, key: str, value: Any) -> None:
    tname = type(el).__name__
    if tname in ("Node", "Point") and key in ("x", "y", "z"):
        pt = el if tname == "Point" else getattr(el, "point", None)
        if pt is not None and hasattr(pt, "set_coords"):
            pt.set_coords(
                float(value) if key == "x" else pt.x,
                float(value) if key == "y" else pt.y,
                float(value) if key == "z" else pt.z,
            )
            if hasattr(el, "mark_dirty"):
                el.mark_dirty()
            return
    setattr(el, key, value)
    if hasattr(el, "mark_dirty"):
        el.mark_dirty()


def _is_model(obj: Any) -> bool:
    name = type(obj).__name__
    if name.startswith("Viewport") or name.endswith("Proxy"):
        return False
    return hasattr(obj, "unique_id")


class SchemaPanel(PanelBase):
    panel_name = "schema_panel"
    title = "Özellikler"
    category = Category.TOOLS
    icon = "settings"

    def __init__(self, app=None, **overrides):
        super().__init__(app=app, **overrides)
        self._target: Any = None
        self._groups: list | None = None
        self._type_override: str | None = None
        self._renderer = SchemaRenderer(app, panel=self)
        self._orig: list[Any] = []
        self._draft: list[Any] = []
        self._dirty = False

    def open(self, **kw) -> None:
        if "target" in kw or "groups" in kw:
            self.set_target(kw.get("target"), groups=kw.get("groups"), title=kw.get("title"))
            return
        super().open(**kw)

    def set_target(self, target: Any, *, groups: list | None = None, title: str | None = None) -> None:
        self._target = target
        self._groups = groups
        self._type_override = None
        self.title = title or "Özellikler"
        self.visible = True
        self._rebuild()

    def clear_target(self) -> None:
        self._target = None
        self._groups = None
        self._type_override = None
        self._orig = []
        self._draft = []
        self._dirty = False

    def _rebuild(self) -> None:
        raw = self._normalize(self._target)
        self._orig = [o for o in raw if _is_model(o)]
        self._draft = [self._to_draft(o) for o in self._orig]
        self._dirty = False

    def _to_draft(self, obj):
        dp = getattr(self.app, "draft_project", None) if self.app else None
        if dp is None or obj is None:
            return copy.deepcopy(obj)    # ← fallback
        uid = getattr(obj, "unique_id", None)
        if uid is None:
            return copy.deepcopy(obj)
        for holder in (getattr(dp, "math_model", None), getattr(dp, "scene", None)):
            if holder is None:
                continue
            for pool_name in _POOLS:
                pool = getattr(holder, pool_name, None)
                if isinstance(pool, dict) and uid in pool:
                    return pool[uid]
        return copy.deepcopy(obj)        # ← fallback

    def _build_plan(self, orig: Any, draft: Any) -> BulkPlan | None:
        if orig is draft:
            return None
        if dc.is_dataclass(draft):
            keys = [f.name for f in dc.fields(draft) if f.name not in _SKIP]
        else:
            keys = [k for k in vars(draft) if not k.startswith("_") and k not in _SKIP]
            if type(draft).__name__ in ("Node", "Point"):
                keys += [c for c in ("x", "y", "z") if c not in keys]
        before, after = {}, {}
        for k in keys:
            ov, nv = getattr(orig, k, None), getattr(draft, k, None)
            if not _same(ov, nv):
                before[k] = _snap(ov)
                after[k] = _snap(nv)
        return BulkPlan(element=orig, before=before, after=after) if after else None

    def apply(self) -> bool:
        if not self._dirty or not self._orig:
            return False
        plans = [p for o, d in zip(self._orig, self._draft) if (p := self._build_plan(o, d)) is not None]
        if plans and self.app is not None:
            self.app.put_command(cmd.BulkUpdate(plans=plans, setter=_apply_field))
            self.app.put_command(cmd.RefreshGeometry())
        self._dirty = False
        self._rebuild()
        return bool(plans)

    def reset(self) -> None:
        self._rebuild()

    def draw_content(self) -> None:
        if not self._orig and not self._normalize(self._target):
            imgui.text_disabled("Görüntülenecek veri bağlı değil")
            return

        draw_apply_bar(self._dirty, self.apply, self.reset)
        imgui.separator()

        objs = list(self._draft) if self._draft else self._normalize(self._target)
        if not objs:
            return
        active_type = self._pick_type(objs)
        active = [o for o in objs if type(o).__name__ == active_type]
        if not active:
            return

        if len({type(o).__name__ for o in objs}) > 1:
            self._draw_type_tabs(objs)
            imgui.separator()

        groups = self._groups or (_SCHEMAS.get(active_type) or (lambda _o: []))(active[0])
        if not groups:
            imgui.text_disabled(f"{active_type} için şema tanımlı değil")
            return
        self._renderer.draw(active[0] if len(active) == 1 else active, groups)

    @staticmethod
    def _normalize(target: Any) -> list[Any]:
        if isinstance(target, (list, tuple, set)):
            return [t for t in target if t is not None]
        if isinstance(target, dict):
            return [v for v in target.values() if v is not None]
        return [target] if target is not None else []

    def _pick_type(self, objs):
        names = [type(o).__name__ for o in objs]
        if self._type_override in names:
            return self._type_override
        return names[0]

    def _draw_type_tabs(self, objs: list[Any]) -> None:
        counts: dict[str, int] = {}
        for o in objs:
            counts[type(o).__name__] = counts.get(type(o).__name__, 0) + 1
        first = True
        for tname, cnt in counts.items():
            if not first:
                imgui.same_line()
            first = False
            selected = tname == self._pick_type(objs)
            if selected:
                imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(0.25, 0.5, 0.85, 1.0))
            if imgui.button(f"{tname} ({cnt})##type_{tname}"):
                self._type_override = tname
            if selected:
                imgui.pop_style_color()