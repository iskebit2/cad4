# ui/base/panel_base.py
from __future__ import annotations

import app.commands as cmd
import copy as _copy
import dataclasses as _dc
from typing import Any

from imgui_bundle import imgui

from app.commands.base import BulkPlan
from app.settings.categories import Category
from ui.helpers.apply_bar import draw_apply_bar

_STATUS_COLORS: dict[str, imgui.ImVec4] = {
    "info": imgui.ImVec4(0.6, 0.8, 0.6, 1.0),
    "warn": imgui.ImVec4(1.0, 0.6, 0.3, 1.0),
    "error": imgui.ImVec4(1.0, 0.4, 0.4, 1.0),
}
_DEFAULT_STATUS_COLOR = imgui.ImVec4(0.7, 0.7, 0.7, 1.0)

def _snapshot_val(val: Any) -> Any:
    if isinstance(val, (int, float, str, bool, type(None))):
        return val
    try:
        return _copy.deepcopy(val)
    except Exception:
        return val


def _apply_schema_field(el: Any, key: str, value: Any) -> None:
    print(f"[setter] type={type(el).__name__} key={key} value={value} "
          f"has_set_coords={hasattr(el, 'set_coords')}")
    tname = type(el).__name__
    if tname in ("Node", "Point") and key in ("x", "y", "z"):
        pt = el if tname == "Point" else getattr(el, "point", None)
        if pt is not None and hasattr(pt, "set_coords"):
            nx = float(value) if key == "x" else pt.x
            ny = float(value) if key == "y" else pt.y
            nz = float(value) if key == "z" else pt.z
            pt.set_coords(nx, ny, nz)
            return
    setattr(el, key, value)

def _is_model_element(obj: Any) -> bool:
        name = type(obj).__name__
        if name.startswith("Viewport") or name.endswith("Proxy"):
            return False
        return hasattr(obj, "unique_id")

def _same_val(a, b, depth: int = 0) -> bool:
    if a is b:
        return True
    if depth > 2:
        return False
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-9
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return False
        n = min(len(a), 8)
        return all(_same_val(x, y, depth + 1) for x, y in zip(a[:n], b[:n]))
    return a == b

class PanelBase:
    __abstract__ = True
    panel_name: str | None = None
    title: str = ""
    category: Category = Category.TOOLS
    quick: bool = False
    menu_label: str | None = None
    icon: str | None = None
    shortcut: str | None = None
    context: tuple[str, ...] = ()

    app = None
    visible: bool = False
    width: int = 480
    height: int = 600
    pos_first_use: tuple[float, float] | None = (20.0, 20.0)
    default_pos: tuple[float, float] | None = (20.0, 20.0)
    uses_draft: bool = True
    show_apply_bar: bool = True
    preview_flags: dict[str, bool] | None = None
    use_standard_layout: bool = False

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__dict__.get("panel_name"):
            cls.__abstract__ = False

    def __init__(self, app=None, **overrides):
        self.app = app
        self._preview_snapshot: dict[str, bool] | None = None
        self._draft_data: list[Any] | None = None
        self._draft_originals: list[Any] = []
        self._dirty: bool = False
        self._dirty_indices: set[int] = set()
        for k, v in overrides.items():
            setattr(self, k, v)

    def _resolve_project(self) -> Any:
        proj = getattr(self, "project", None)
        if proj is not None:
            return proj
        if self.app is None:
            return None
        current = getattr(self.app, "current_project", None)
        if current is not None:
            return current
        svc = getattr(self.app, "project_service", None)
        return getattr(svc, "project", None) if svc is not None else None

    def open(self, **kw) -> None:
        self.visible = True
        if self.uses_draft:
            self._refresh_draft()
        self._apply_preview(True)

    def close(self) -> None:
        self._apply_preview(False)
        self._draft_data = None
        self._draft_originals = []
        self._dirty_indices.clear()
        self._dirty = False
        self.visible = False

    def set_context(self, ctx: dict) -> None:
        for key in self.context:
            if key in ctx:
                setattr(self, key, ctx[key])
        self._on_context_ready()
        self._refresh_draft()

    def _on_context_ready(self) -> None:
        pass

    def _draft_targets(self):
        return None

    def _draft_changed(self) -> None:
        pass

    def _refresh_draft(self) -> None:
        self._dirty_indices.clear()
        if not self.uses_draft:
            self._draft_data = None
            self._dirty = False
            return
        targets = self._draft_targets()
        if targets is None:
            self._draft_data = None
            self._draft_originals = []
            self._dirty = False
            return
        if not isinstance(targets, (list, tuple)):
            targets = [targets]
        self._draft_originals = list(targets)
        self._draft_data = [self._clone_for_draft(t) for t in self._draft_originals]
        self._dirty = False

    def reset(self) -> None:
        self._refresh_draft()

    def apply(self) -> bool:
        if not self._dirty or self._draft_data is None:
            return False
        indices = (
            sorted(self._dirty_indices)
            if self._dirty_indices
            else list(range(len(self._draft_originals)))
        )
        plans: list[BulkPlan] = []
        dirty_originals: list[Any] = []
        for idx in indices:
            if 0 <= idx < len(self._draft_originals) and idx < len(self._draft_data):
                plan = self._build_plan(self._draft_originals[idx], self._draft_data[idx])
                if plan is not None:
                    plans.append(plan)
                    dirty_originals.append(self._draft_originals[idx])
        if plans:
            self.app.put_command(cmd.BulkUpdate(plans=plans, setter=_apply_schema_field))
            for orig in dirty_originals:
                if hasattr(orig, "mark_dirty"):
                    orig.mark_dirty()
            self.app.put_command(cmd.RefreshGeometry())

        # orig henüz kuyruktaki komutla güncellenmediği için taslağı ezme; sadece dirty durumunu sıfırla
        self._dirty_indices.clear()
        self._dirty = False
        self._draft_changed()
        return bool(plans)

    def _clone_for_draft(self, obj):
        try:
            c = _copy.copy(obj)
            pt = getattr(c, "point", None)
            if pt is not None:
                pt_copy = _copy.copy(pt)
                pt_copy.structural_node = None
                c.point = pt_copy
            for sub in ("restraint", "spring", "mass", "added_mass"):
                sv = getattr(c, sub, None)
                if sv is not None:
                    setattr(c, sub, _copy.copy(sv))
            return c
        except Exception:
            return obj

    def _build_plan(self, orig, draft) -> BulkPlan | None:
        if orig is draft:
            return None
        before: dict[str, Any] = {}
        after: dict[str, Any] = {}

        if _dc.is_dataclass(draft):
            field_names = [f.name for f in _dc.fields(draft)]
        else:
            skip = {"point", "structural_node", "structural_elem", "needs_update", "connected"}
            field_names = [k for k in vars(draft).keys() if not k.startswith("_") and k not in skip]

        if type(draft).__name__ in ("Node", "Point"):
            for coord in ("x", "y", "z"):
                if coord not in field_names:
                    field_names.append(coord)

        for key in field_names:
            old_val = getattr(orig, key, None)
            new_val = getattr(draft, key, None)
            if not _same_val(old_val, new_val):
                before[key] = _snapshot_val(old_val)
                after[key] = _snapshot_val(new_val)
        if not after:
            return None
        return BulkPlan(element=orig, before=before, after=after)

    def draw(self) -> None:
        if not self.visible:
            return
        imgui.set_next_window_size(
            imgui.ImVec2(self.width, self.height),
            imgui.Cond_.first_use_ever,
        )
        if self.pos_first_use:
            imgui.set_next_window_pos(
                imgui.ImVec2(*self.pos_first_use),
                imgui.Cond_.first_use_ever,
            )

        win_id = f"{self.title}###{self.panel_name or id(self)}"
        expanded, opened = imgui.begin(win_id, True)
        if not opened:
            imgui.end()
            self.close()
            return
        if expanded:
            if self.uses_draft or self.show_apply_bar:
                self._draw_apply_bar()
                imgui.separator()
            self.draw_content()
        imgui.end()

    def _draw_apply_bar(self) -> None:
        dirty = self._dirty if self.uses_draft else bool(self.has_pending_changes())
        draw_apply_bar(
            dirty=dirty,
            on_apply=self._on_apply_clicked,
            on_reset=self._on_reset_clicked,
        )

    def has_pending_changes(self) -> bool:
        return False

    def _on_apply_clicked(self) -> None:
        if self.uses_draft:
            if self.apply():
                ui = getattr(self.app, "ui", None)
                if ui is not None and hasattr(ui, "on_panel_applied"):
                    ui.on_panel_applied(self)
        else:
            self.on_apply_action()
            self._dirty = False

    def on_apply_action(self) -> None:
        pass

    def _on_reset_clicked(self) -> None:
        if self.uses_draft:
            self.reset()
        else:
            self.on_reset_action()

    def on_reset_action(self) -> None:
        pass

    def draw_content(self) -> None:
        if self.use_standard_layout:
            self.draw_standard_layout()

    def draw_standard_layout(self) -> None:
        self.draw_header()
        imgui.separator()
        self.draw_settings()
        imgui.separator()

        if self._has_visual():
            self.draw_visual()
            imgui.separator()

        if self._has_table():
            self.draw_table()
            imgui.separator()

        self.draw_actions()

    def draw_header(self) -> None:
        pass

    def draw_settings(self) -> None:
        pass

    def draw_visual(self) -> None:
        pass

    def draw_table(self) -> None:
        pass

    def draw_actions(self) -> None:
        pass

    def _has_visual(self) -> bool:
        return type(self).draw_visual is not PanelBase.draw_visual

    def _has_table(self) -> bool:
        return type(self).draw_table is not PanelBase.draw_table

    def section_label(self, text: str) -> None:
        imgui.text_colored(imgui.ImVec4(0.7, 0.8, 0.9, 1.0), text)

    def action_button(
        self,
        label: str,
        width: int = 80,
        enabled: bool = True,
    ) -> bool:
        if not enabled:
            imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(0.3, 0.3, 0.3, 1.0))
        clicked = imgui.button(label, imgui.ImVec2(width, 0))
        if not enabled:
            imgui.pop_style_color()
        return clicked and enabled

    def status_line(self, text: str, kind: str = "info") -> None:
        col = _STATUS_COLORS.get(kind, _DEFAULT_STATUS_COLOR)
        imgui.text_colored(col, text)

    def mark_dirty(self) -> None:
        self._dirty = True

    def _apply_to_all(self, objs, key, value) -> None:
        if key in ("x", "y", "z"):
            print(f"[apply_to_all] key={key} objs={[id(o) for o in objs]} "
                f"draft_ids={[id(d) for d in (self._draft_data or [])]}")
        for o in objs:
            setattr(o, key, value)
        self._mark_dirty_for(objs)

    def _set_field(self, objs, key, value) -> None:
        for o in objs:
            setattr(o, key, value)
        self._mark_dirty_for(objs)

    def _mark_dirty_for(self, objs) -> None:
        if not self.uses_draft:
            for o in objs:
                if hasattr(o, "mark_dirty"):
                    o.mark_dirty()
            return
        if self._draft_data:
            for o in objs:
                for idx, draft in enumerate(self._draft_data):
                    if draft is o:
                        self._dirty_indices.add(idx)
                        break
        self.mark_dirty()

    def queue(self):
        return getattr(self.app, "command_queue", None)

    def _apply_preview(self, active: bool) -> None:
        flags = self.preview_flags
        if not flags:
            return
        app = getattr(self, "app", None)
        eng = getattr(app, "engine", None) if app else None
        if eng is None:
            return

        show = getattr(eng, "show", None)
        if active:
            if self._preview_snapshot is None and isinstance(show, dict):
                self._preview_snapshot = {k: show.get(k, True) for k in flags}
            if isinstance(show, dict):
                for k, v in flags.items():
                    show[k] = bool(v)
        else:
            if self._preview_snapshot and isinstance(show, dict):
                for k, v in self._preview_snapshot.items():
                    show[k] = v
            self._preview_snapshot = None

        pipeline = getattr(eng, "pipeline", None)
        renderer = getattr(eng, "renderer", None) or getattr(pipeline, "renderer", None)
        math_model = getattr(eng, "math_model", None)
        if renderer is not None and self._resolve_project() is not None and math_model is not None:
            renderer.update_geo(math_model)