# ui/helpers/schema_renderer.py
from __future__ import annotations

from enum import Enum
from typing import Any, Callable

from imgui_bundle import imgui

import app.commands as cmd
from ui.helpers.buffer import BufferedWritePolicy, FieldChange, ImmediatePolicy, WritePolicy
from ui.helpers.path_access import read_path
from ui.helpers.schemas import Action, DEFAULT_PALETTE, Field, Group, Table
from ui.helpers.schemas.base_schema import PRESETS, VECTOR_SCHEMAS, _resolve_app_project, default_write_mode


class SchemaRenderer:
    """Şemaları ImGui widget'larına dönüştürür; değişiklikleri WritePolicy'ye iletir."""

    def __init__(
        self,
        app: Any,
        policy: WritePolicy | None = None,
        immediate_policy: WritePolicy | None = None,
        panel: Any = None,
        read_hook: Callable[[Any, Field], tuple[bool, Any]] | None = None,
    ) -> None:
        self.app = app
        self.policy = policy or BufferedWritePolicy()
        self.immediate_policy = immediate_policy or ImmediatePolicy(app)
        self.panel = panel
        self.read_hook = read_hook

    @staticmethod
    def _is_immediate(items: list[Any], f: Field) -> bool:
        mode = getattr(f, "mode", None)
        if mode == "immediate":
            return True
        if mode == "buffered":
            return False
        return default_write_mode(items) == "immediate"
    # ------------------------------------------------------------------
    # Okuma & Yazma İletimi
    # ------------------------------------------------------------------
    def _read(self, target: Any, f: Field) -> Any:
        if self.read_hook is not None:
            hit, val = self.read_hook(target, f)
            if hit:
                return val
        if f.getter is not None:
            try:
                return f.getter(target)
            except Exception:
                return None
        return read_path(target, f.key)

    def _commit(self, change: FieldChange) -> None:
        if change.immediate:
            self.immediate_policy.write(change)
        else:
            self.policy.write(change)
            if self.panel is not None:
                self.panel._dirty = True

    def _exec_action(self, target: Any, action: Action) -> None:
        if action.command is not None:
            command = action.command(target) if callable(action.command) else action.command
            if command is not None and self.app is not None and hasattr(self.app, "put_command"):
                self.app.put_command(command)
            return
        if callable(action.callback):
            action.callback(target, self.app)

    # ------------------------------------------------------------------
    # Üst Seviye Çizim
    # ------------------------------------------------------------------
    def draw(self, targets: Any, groups: list[Group | Table]) -> None:
        if not groups:
            imgui.text_disabled("Şema tanımlı değil")
            return
        items = targets if isinstance(targets, list) else ([targets] if targets is not None else [])
        if not items:
            return

        for gi, item in enumerate(groups):
            if isinstance(item, Group):
                self._draw_group(items, item, f"top_{gi}")
            elif isinstance(item, Table):
                self._draw_table(items, item, f"top_{gi}")

    def _draw_group(self, items: list[Any], group: Group, key: str) -> None:
        flags = imgui.TreeNodeFlags_.default_open if group.default_open else 0
        if not imgui.collapsing_header(f"{group.title}##grp_{key}", flags):
            return

        imgui.push_id(f"grp_{key}")
        try:
            if group.actions:
                self._draw_actions(items, group.actions)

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
                try:
                    imgui.table_setup_column("Alan", imgui.TableColumnFlags_.width_fixed, 125.0)
                    imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_stretch)
                    imgui.table_setup_column("Birim", imgui.TableColumnFlags_.width_fixed, 55.0)
                    for f in all_fields:
                        self._draw_field(items, f)
                finally:
                    imgui.end_table()

            for ii, it in enumerate(group.items or ()):
                if isinstance(it, Table):
                    self._draw_table(items, it, f"{key}_tbl_{ii}")
                elif isinstance(it, Group):
                    self._draw_group(items, it, f"{key}_grp_{ii}")
        finally:
            imgui.pop_id()

    def _draw_table(self, items: list[Any], table: Table, key: str) -> None:
        flags = imgui.TreeNodeFlags_.default_open if table.default_open else 0
        if not imgui.collapsing_header(f"{table.title}##tbl_{key}", flags):
            return

        imgui.push_id(f"tbl_{key}")
        try:
            actions = getattr(table, "actions", None)
            if actions:
                self._draw_actions(items, actions)

            ncols = max(1, len(table.columns))
            if imgui.begin_table(
                f"##tbl_data_{key}",
                ncols,
                imgui.TableFlags_.borders_inner_h
                | imgui.TableFlags_.row_bg
                | imgui.TableFlags_.no_saved_settings,
            ):
                try:
                    for col in table.columns:
                        imgui.table_setup_column(col)
                    imgui.table_headers_row()
                    for row in table.rows:
                        imgui.table_next_row()
                        for ci, val in enumerate(row):
                            imgui.table_set_column_index(ci)
                            imgui.text("-" if val is None else str(val))
                finally:
                    imgui.end_table()
        finally:
            imgui.pop_id()

    def _draw_actions(self, items: list[Any], actions: list) -> None:
        target = items[0] if len(items) == 1 else items
        drawn = 0
        for ai, act in enumerate(actions):
            if isinstance(act, Action):
                if not act.enabled:
                    continue
                if drawn > 0:
                    imgui.same_line()
                lbl = f"{act.icon} {act.label}" if (act.icon and act.label) else (act.icon or act.label or "?")
                if imgui.button(f"{lbl}##act_{ai}"):
                    self._exec_action(target, act)
                if act.tooltip and imgui.is_item_hovered():
                    imgui.set_tooltip(act.tooltip)
                drawn += 1
            elif isinstance(act, tuple) and len(act) >= 2 and self.app is not None:
                if drawn > 0:
                    imgui.same_line()
                panel_name, lbl = act[0], act[1]
                if imgui.button(f"{lbl}##act_{ai}") and hasattr(self.app, "put_command"):
                    self.app.put_command(cmd.OpenPanel(name=panel_name, kwargs={"target": target}))
                drawn += 1

    # ------------------------------------------------------------------
    # Alan Çizimi
    # ------------------------------------------------------------------
    def _draw_field(self, items: list[Any], f: Field) -> None:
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
                try:
                    changed, new_val = self._widget(f, kind, value)
                    if changed:
                        self._commit(FieldChange(
                            targets=items,
                            key=f.key,
                            value=new_val,
                            field=f,
                            immediate=self._is_immediate(items, f),
                        ))
                except Exception as exc:
                    imgui.text_colored(imgui.ImVec4(1.0, 0.4, 0.4, 1.0), f"⚠ {type(exc).__name__}")
                    if imgui.is_item_hovered():
                        imgui.set_tooltip(str(exc))

            imgui.table_set_column_index(2)
            if f.unit:
                imgui.align_text_to_frame_padding()
                imgui.text_disabled(f.unit)
        finally:
            imgui.pop_id()

    def _draw_command(self, items: list[Any], f: Field) -> None:
        action = f.action
        if action is None:
            imgui.text_disabled("-")
            return
        if action.schema:
            schema = VECTOR_SCHEMAS.get(action.schema)
            if schema:
                self._draw_vector_popup(items, f, action.label, schema)
            else:
                imgui.text_disabled(f"Bilinmeyen picker: {action.schema}")
            return
        if imgui.button(f"{action.label}##cmd_{f.key}"):
            self._exec_action(items[0] if len(items) == 1 else items, action)

    def _draw_vector_popup(self, items: list[Any], f: Field, label: str, schema: dict) -> None:
        components = schema["components"]
        presets = PRESETS.get(schema.get("presets"), {})
        primary = items[0]
        sub_primary = self._read(primary, f)
        if sub_primary is None:
            imgui.text_disabled(f"{label}: tanımsız")
            return

        uid = getattr(primary, "unique_id", id(primary))
        popup_id = f"##vec_{uid}_{f.key}"
        if imgui.button(f"{label}##btn_{uid}_{f.key}"):
            imgui.open_popup(popup_id)

        changed: dict[str, Any] = {}
        if imgui.begin_popup(popup_id):
            try:
                for attr, title in components:
                    sub_field = Field(attr, kind="auto", mode=f.mode)
                    cur = self._read(sub_primary, sub_field)
                    if isinstance(cur, bool):
                        c, nv = imgui.checkbox(f"{title}##{attr}", cur)
                    else:
                        imgui.set_next_item_width(130.0)
                        c, nv = imgui.input_float(
                            f"{title}##{attr}", float(cur or 0.0), 0.0, 0.0, "%.3f"
                        )
                    if c:
                        changed[attr] = nv

                if presets:
                    imgui.separator()
                    for idx, (name, values) in enumerate(presets.items()):
                        if idx > 0:
                            imgui.same_line()
                        if imgui.button(f"{name}##preset_{name}"):
                            changed.update(values)
                            imgui.close_current_popup()
            finally:
                imgui.end_popup()

        if changed:
            subs = [self._read(el, f) for el in items]
            subs = [s for s in subs if s is not None]
            if subs:
                for attr, val in changed.items():
                    sub_field = Field(attr, kind="auto", mode=f.mode)
                    self._commit(FieldChange(
                        targets=subs,
                        key=attr,
                        value=val,
                        field=sub_field,
                        immediate=self._is_immediate(items, f),
                    ))

    # ------------------------------------------------------------------
    # Widget Seçimi & Çizimi
    # ------------------------------------------------------------------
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
        if hasattr(value, "__len__") and hasattr(value, "__getitem__"):
            return "list"
        return "readonly"

    def _widget(self, f: Field, kind: str, value: Any) -> tuple[bool, Any]:
        if value is None and kind not in (
            "info", "readonly", "str", "section_ref", "link_prop_ref",
            "material_ref", "string_select", "dataclass_ref",
        ):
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
        return handler(f, value) if handler else self._readonly(value)

    def _handlers(self) -> dict[str, Callable[[Field, Any], tuple[bool, Any]]]:
        return {
            "bool":          lambda f, v: imgui.checkbox(f"##{f.key}", bool(v)),
            "int":           lambda f, v: imgui.input_int(f"##{f.key}", int(v), step=int(f.step)),
            "float":         lambda f, v: imgui.input_float(f"##{f.key}", float(v), f.step, f.step * 10, f.format),
            "str":           lambda f, v: imgui.input_text(f"##{f.key}", "" if v is None else str(v)),
            "enum":          self._draw_enum,
            "color":         lambda f, v: self._draw_color(f.key, v),
            "float3":        self._draw_float3,
            "section_ref":   lambda f, v: self._draw_catalog_ref(f, v, "sections"),
            "link_prop_ref": lambda f, v: self._draw_catalog_ref(f, v, "link_props"),
            "material_ref":  lambda f, v: self._draw_catalog_ref(f, v, "materials"),
            "string_select": self._draw_string_select,
            "dataclass_ref": self._draw_dataclass_ref,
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
    def _draw_color(key: str, color: Any) -> tuple[bool, tuple[float, float, float]]:
        r, g, b = (
            (float(color[0]), float(color[1]), float(color[2]))
            if color is not None and len(color) >= 3
            else (0.8, 0.8, 0.8)
        )
        changed = False
        if imgui.color_button(f"##sw_{key}", imgui.ImVec4(r, g, b, 1.0)):
            imgui.open_popup(f"##pal_{key}")
        if imgui.begin_popup(f"##pal_{key}"):
            try:
                for i, (pr, pg, pb) in enumerate(DEFAULT_PALETTE):
                    imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(pr, pg, pb, 1.0))
                    if imgui.button(f"##c_{key}_{i}", imgui.ImVec2(24, 24)):
                        r, g, b, changed = pr, pg, pb, True
                        imgui.close_current_popup()
                    imgui.pop_style_color()
                    if (i + 1) % 4 != 0 and i != len(DEFAULT_PALETTE) - 1:
                        imgui.same_line()
            finally:
                imgui.end_popup()
        return changed, (r, g, b)

    def _draw_catalog_ref(self, f: Field, value: Any, attr: str) -> tuple[bool, Any]:
        proj = _resolve_app_project(self.app)
        if proj is None:
            imgui.text_disabled("<proje yok>")
            return False, value
        cont = getattr(proj, attr, None) or {}
        cur_name = value if isinstance(value, str) else getattr(value, "name", "")
        changed = False
        new_val = value
        if imgui.begin_combo(f"##{f.key}", cur_name or "<yok>"):
            try:
                if imgui.selectable("<yok>", not cur_name)[0]:
                    changed, new_val = True, None
                for k, v in sorted(cont.items()):
                    if imgui.selectable(k, k == cur_name)[0]:
                        changed, new_val = True, v
            finally:
                imgui.end_combo()
        return changed, new_val

    def _draw_string_select(self, f: Field, value: Any) -> tuple[bool, Any]:
        choices = list(f.choices or [])
        if not choices:
            proj = _resolve_app_project(self.app)
            if proj is not None:
                if f.key == "section_name":
                    choices = sorted((getattr(proj, "area_sections", None) or {}).keys())
                elif f.key == "similar_to":
                    choices = [""] + sorted((getattr(proj, "stories", None) or {}).keys())
        cur = "" if value is None else str(value)
        if not choices:
            return imgui.input_text(f"##{f.key}", cur)
        if cur and cur not in choices:
            choices = [cur] + choices
        idx = choices.index(cur) if cur in choices else 0
        changed, sel = imgui.combo(f"##{f.key}", idx, choices)
        return changed, (choices[sel] if changed else value)

    def _draw_dataclass_ref(self, f: Field, value: Any) -> tuple[bool, Any]:
        proj = _resolve_app_project(self.app)
        if proj is None or value is None:
            imgui.text_disabled("-" if value is None else f"<{type(value).__name__}>")
            return False, value
        tname = type(value).__name__
        for attr in ("materials", "sections", "area_sections", "link_props", "load_patterns", "stories"):
            cont = getattr(proj, attr, None) or {}
            if cont and any(type(v).__name__ == tname for v in cont.values()):
                return self._draw_catalog_ref(f, value, attr)
        imgui.text_disabled(f"<{tname}>")
        return False, value

    @staticmethod
    def _readonly(value: Any) -> tuple[bool, Any]:
        s = repr(value)
        imgui.text_disabled(s[:77] + "..." if len(s) > 80 else s)
        return False, value