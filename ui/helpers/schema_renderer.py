# ui/helpers/schema_renderer.py
from __future__ import annotations

from enum import Enum
import inspect
from typing import Any, Callable

from imgui_bundle import imgui

import app.commands as cmd
from ui.helpers.schemas import Action, DEFAULT_PALETTE, Field, Group, Table
from ui.helpers.schemas.base_schema import PRESETS, VECTOR_SCHEMAS


class SchemaRenderer:
    def __init__(self, app, panel=None):
        self.app = app
        self.panel = panel

    def _dirty(self) -> None:
        if self.panel is not None:
            self.panel._dirty = True

    def draw(self, target: Any, groups: list[Group | Table]) -> None:
        if not groups:
            imgui.text_disabled("Şema tanımlı değil")
            return
        for gi, item in enumerate(groups):
            if isinstance(item, Group):
                self._draw_group(target, item, f"top_{gi}")
            elif isinstance(item, Table):
                self._draw_table(target, item, f"top_{gi}")

    def _draw_group(self, target: Any, group: Group, key: str) -> None:
        flags = imgui.TreeNodeFlags_.default_open if group.default_open else 0
        if not imgui.collapsing_header(f"{group.title}##grp_{key}", flags):
            return
        imgui.push_id(f"grp_{key}")
        try:
            if group.actions:
                self._draw_actions(target, group.actions)

            extra_fields = [it for it in (group.items or ()) if isinstance(it, Field)]
            all_fields = list(group.fields or ()) + extra_fields
            if all_fields and imgui.begin_table(
                f"##tbl_{key}",
                3,
                imgui.TableFlags_.borders_inner_h
                | imgui.TableFlags_.row_bg
                | imgui.TableFlags_.sizing_stretch_prop
                | imgui.TableFlags_.no_saved_settings,
            ):
                imgui.table_setup_column("Alan", imgui.TableColumnFlags_.width_fixed, 125.0)
                imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_stretch)
                imgui.table_setup_column("Birim", imgui.TableColumnFlags_.width_fixed, 55.0)
                for f in all_fields:
                    self._draw_field(target, f)
                imgui.end_table()

            for ii, it in enumerate(group.items or ()):
                if isinstance(it, Table):
                    self._draw_table(target, it, f"{key}_tbl_{ii}")
                elif isinstance(it, Group):
                    self._draw_group(target, it, f"{key}_grp_{ii}")
        finally:
            imgui.pop_id()

    def _draw_table(self, target: Any, table: Table, key: str) -> None:
        flags = imgui.TreeNodeFlags_.default_open if table.default_open else 0
        if not imgui.collapsing_header(f"{table.title}##tbl_{key}", flags):
            return
        imgui.push_id(f"tbl_{key}")
        try:
            actions = getattr(table, "actions", None)
            if actions:
                self._draw_actions(target, actions)

            ncols = max(1, len(table.columns))
            if imgui.begin_table(
                f"##tbl_data_{key}",
                ncols,
                imgui.TableFlags_.borders_inner_h
                | imgui.TableFlags_.row_bg
                | imgui.TableFlags_.no_saved_settings,
            ):
                for col in table.columns:
                    imgui.table_setup_column(col)
                imgui.table_headers_row()
                for row in table.rows:
                    imgui.table_next_row()
                    for ci, val in enumerate(row):
                        imgui.table_set_column_index(ci)
                        imgui.text("-" if val is None else str(val))
                imgui.end_table()
        finally:
            imgui.pop_id()

    def _draw_actions(self, target: Any, actions: list) -> None:
        drawn = 0
        for ai, act in enumerate(actions):
            if isinstance(act, Action):
                if not act.enabled:
                    continue
                if drawn > 0:
                    imgui.same_line()
                if act.icon and act.label:
                    lbl = f"{act.icon} {act.label}"
                else:
                    lbl = act.icon or act.label or "?"
                if imgui.button(f"{lbl}##act_{ai}"):
                    self._exec(target, act)
                if act.tooltip and imgui.is_item_hovered():
                    imgui.set_tooltip(act.tooltip)
                drawn += 1
            elif isinstance(act, tuple) and len(act) >= 2 and self.app is not None:
                if drawn > 0:
                    imgui.same_line()
                panel_name, lbl = act[0], act[1]
                if imgui.button(f"{lbl}##act_{ai}"):
                    self.app.put_command(cmd.OpenPanel(name=panel_name, kwargs={"target": target}))
                drawn += 1

    def _exec(self, target: Any, action: Action) -> None:
        if action.command is not None:
            c = action.command(target) if callable(action.command) else action.command
            if c is not None and self.app is not None:
                self.app.put_command(c)
            return
        if callable(action.callback):
            action.callback(target, self.app)

    def _draw_field(self, target: Any, f: Field) -> None:
        items = target if isinstance(target, list) else ([target] if target is not None else [])
        if not items:
            return
        primary = items[0]
        value = self._read(primary, f)
        kind = f.kind if f.kind != "auto" else self._infer_kind(value)

        imgui.table_next_row()
        imgui.push_id(f"fld_{f.key}")
        try:
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text(f.label or f.key)
            imgui.table_set_column_index(1)
            imgui.set_next_item_width(-1)

            if not f.editable or kind == "info":
                imgui.text_disabled("-" if value is None else str(value))
            elif kind == "command":
                self._draw_command(items, f)
            else:
                changed, new_val = self._widget(f, kind, value)
                if changed:
                    self._apply_field_change(target, items, f, new_val)
                    self._dirty()

            imgui.table_set_column_index(2)
            if f.unit:
                imgui.align_text_to_frame_padding()
                imgui.text_disabled(f.unit)
        finally:
            imgui.pop_id()

    def _apply_field_change(self, target: Any, items: list[Any], f: Field, val: Any) -> None:
        if f.setter is not None:
            if self._setter_accepts_app(f.setter):
                # Komut tabanlı toplu setter (target listesini tek komutta işler)
                f.setter(target, val, self.app)
                return
            for obj in items:
                f.setter(obj, val)
                if hasattr(obj, "mark_dirty"):
                    obj.mark_dirty()
            return

        for obj in items:
            setattr(obj, f.key, val)
            if hasattr(obj, "mark_dirty"):
                obj.mark_dirty()

    @staticmethod
    def _setter_accepts_app(setter: Callable) -> bool:
        try:
            params = inspect.signature(setter).parameters.values()
        except (TypeError, ValueError):
            return False
        positional = [
            p for p in params
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
        return has_varargs or len(positional) >= 3

    def _draw_command(self, items: list[Any], f: Field) -> None:
        action = f.action
        if action is None:
            imgui.text_disabled("-")
            return
        if action.schema:
            schema = VECTOR_SCHEMAS.get(action.schema)
            if schema:
                self._draw_vector_popup(items, f.key, action.label, schema)
            else:
                imgui.text_disabled(f"Bilinmeyen picker: {action.schema}")
            return
        if imgui.button(f"{action.label}##cmd_{f.key}"):
            self._exec(items[0] if len(items) == 1 else items, action)

    @staticmethod
    def _read(target: Any, f: Field) -> Any:
        if f.getter is not None:
            try:
                return f.getter(target)
            except Exception:
                return None
        return getattr(target, f.key, None)

    @staticmethod
    def _infer_kind(value: Any) -> str:
        if isinstance(value, bool):
            return "bool"
        if isinstance(value, Enum):
            return "enum"
        if isinstance(value, int):
            return "int"
        if isinstance(value, float):
            return "float"
        if isinstance(value, str):
            return "str"
        if isinstance(value, (list, tuple)):
            return "list"
        return "readonly"

    def _widget(self, f: Field, kind: str, value: Any) -> tuple[bool, Any]:
        if value is None and kind not in ("info", "readonly", "str"):
            value = {
                "float": 0.0,
                "int": 0,
                "bool": False,
                "enum": (f.choices[0] if f.choices else None),
                "float3": (0.0, 0.0, 0.0),
                "color": (0.8, 0.8, 0.8),
            }.get(kind)
            if value is None:
                imgui.text_disabled("Yok (None)")
                return False, None
        handler = self._handlers().get(kind)
        if handler is None:
            return self._readonly(value)
        return handler(f, value)

    def _handlers(self) -> dict[str, Callable]:
        return {
            "bool": lambda f, v: imgui.checkbox(f"##{f.key}", bool(v)),
            "int": lambda f, v: imgui.input_int(f"##{f.key}", int(v) if v is not None else 0, step=int(f.step)),
            "float": lambda f, v: imgui.input_float(
                f"##{f.key}", float(v) if v is not None else 0.0, f.step, f.step * 10, f.format
            ),
            "str": lambda f, v: imgui.input_text(f"##{f.key}", "" if v is None else str(v)),
            "enum": self._draw_enum,
            "color": lambda f, v: self._draw_color(f.key, v),
            "float3": self._draw_float3,
        }

    @staticmethod
    def _draw_enum(f: Field, value: Any) -> tuple[bool, Any]:
        if isinstance(value, Enum):
            opts = list(type(value))
            idx = opts.index(value) if value in opts else 0
            changed, sel = imgui.combo(f"##{f.key}", idx, [o.name for o in opts])
            return changed, (opts[sel] if changed else value)
        if f.choices:
            cur = "" if value is None else str(value)
            idx = f.choices.index(cur) if cur in f.choices else 0
            changed, sel = imgui.combo(f"##{f.key}", idx, f.choices)
            return changed, (f.choices[sel] if changed else value)
        return False, value

    @staticmethod
    def _draw_float3(f: Field, value: Any) -> tuple[bool, Any]:
        vals = (
            [float(value[i]) for i in range(3)]
            if value is not None and len(value) >= 3
            else [0.0, 0.0, 0.0]
        )
        changed, out = imgui.input_float3(f"##{f.key}", vals, f.format)
        return changed, (tuple(out) if changed else value)

    @staticmethod
    def _draw_color(key: str, color) -> tuple[bool, tuple[float, float, float]]:
        r, g, b = (
            (float(color[0]), float(color[1]), float(color[2]))
            if color and len(color) >= 3
            else (0.8, 0.8, 0.8)
        )
        changed = False
        if imgui.color_button(f"##sw_{key}", imgui.ImVec4(r, g, b, 1.0)):
            imgui.open_popup(f"##pal_{key}")
        if imgui.begin_popup(f"##pal_{key}"):
            for i, (pr, pg, pb) in enumerate(DEFAULT_PALETTE):
                imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(pr, pg, pb, 1.0))
                if imgui.button(f"##c_{key}_{i}", imgui.ImVec2(24, 24)):
                    r, g, b, changed = pr, pg, pb, True
                    imgui.close_current_popup()
                imgui.pop_style_color()
                if (i + 1) % 4 != 0 and i != len(DEFAULT_PALETTE) - 1:
                    imgui.same_line()
            imgui.end_popup()
        return changed, (r, g, b)

    @staticmethod
    def _readonly(value: Any) -> tuple[bool, Any]:
        s = repr(value)
        imgui.text_disabled(s[:77] + "..." if len(s) > 80 else s)
        return False, value

    def _draw_vector_popup(self, items, key, label, schema):
        components = schema["components"]
        presets = PRESETS.get(schema.get("presets"), {})

        primary = items[0]
        value = getattr(primary, key, None)
        if value is None:
            imgui.text_disabled(f"{label}: tanımsız")
            return

        uid = getattr(primary, "unique_id", id(primary))
        popup_id = f"##vec_{uid}_{key}"

        if imgui.button(f"{label}##btn_{uid}_{key}"):
            imgui.open_popup(popup_id)

        changed = {}
        if imgui.begin_popup(popup_id):
            try:
                for attr, title in components:
                    current = getattr(value, attr, 0)
                    if isinstance(current, bool):
                        c, nv = imgui.checkbox(f"{title}##{attr}", current)
                    else:
                        c, nv = imgui.input_float(
                            f"{title}##{attr}", float(current), 0.0, 0.0, "%.3f"
                        )
                    if c:
                        changed[attr] = nv

                if presets:
                    imgui.separator()
                    for name, values in presets.items():
                        if imgui.button(f"{name}##preset_{name}"):
                            changed.update(values)
                            imgui.close_current_popup()
            finally:
                imgui.end_popup()

        if changed:
            if self.app is not None and hasattr(self.app, "put_command"):
                from app.commands.base import BulkPlan

                plans = []
                for obj in items:
                    sub = getattr(obj, key, None)
                    if sub is None:
                        continue
                    before = {attr: getattr(sub, attr, None) for attr in changed if hasattr(sub, attr)}
                    after = {attr: val for attr, val in changed.items() if hasattr(sub, attr)}
                    if after:
                        plans.append(BulkPlan(element=sub, before=before, after=after))
                        if hasattr(obj, "mark_dirty"):
                            obj.mark_dirty()
                if plans:
                    self.app.put_command(cmd.BulkUpdate(plans=plans))
            else:
                for obj in items:
                    sub = getattr(obj, key, None)
                    if sub is None:
                        continue
                    for attr, val in changed.items():
                        if hasattr(sub, attr):
                            setattr(sub, attr, val)
                    if hasattr(obj, "mark_dirty"):
                        obj.mark_dirty()

            self._dirty()