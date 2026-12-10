# ui/base/schema_panel.py
from __future__ import annotations

from dataclasses import replace
from enum import Enum
from typing import Any

from imgui_bundle import imgui

from app.settings.categories import Category
from ui.base.panel_base import PanelBase, _same_val
from ui.helpers.schemas import (
    DEFAULT_PALETTE,
    PICKER_SCHEMAS,
    CatalogAdapter,
    Field,
    Group,
    generic_schema_for,
    schema_for_object,
)
import app.commands as cmd

from logging_config import CadLogger
logger = CadLogger.get(__name__)

_MIXED = object()





class SchemaPanel(PanelBase):
    panel_name = "schema_panel"
    title = "Özellikler"
    category = Category.TOOLS
    quick = False
    shortcut = ""
    menu_label = "Özellikler"
    icon = "settings"
    context = ()

    uses_draft = True
    show_apply_bar = True

    def __init__(self, app=None, **overrides):
        super().__init__(app=app, **overrides)
        self.targets: list[Any] = []
        self.active_type: str | None = None
        self.groups: list[Group] = []
        self._custom_entry_keys: set[str] = set()
        self._bind_originals: list[Any] = []
        self._sel_mgr = None
        self._schema_cache: dict[tuple[str, int], list[Group]] = {}
        self._catalog = CatalogAdapter(app) if app is not None else None
        self._attach_selection(app)
        ctrl = getattr(app, "edit_controller", None)
        if ctrl is not None and hasattr(ctrl, "commands"):
            ctrl.commands.add_listener(self._on_edit_command)

    @property
    def active_targets(self) -> list[Any]:
        if not self.targets:
            return []
        if self.active_type is None:
            return self.targets
        return [t for t in self.targets if type(t).__name__ == self.active_type]

    @property
    def is_open(self) -> bool:
        return self.visible

    def open(self, **kw) -> None:
        super().open(**kw)
        if self._sel_mgr is None:
            self._attach_selection(self.app)

    def _attach_selection(self, app) -> None:
        if app is None:
            return
        eng = getattr(app, "engine", None)
        sm = getattr(eng, "sel_mgr", None) if eng else None
        if sm is None:
            return
        if self._sel_mgr is not None and self._sel_mgr is not sm:
            self._sel_mgr.unsubscribe(self._on_selection_changed)
        self._sel_mgr = sm
        sm.subscribe(self._on_selection_changed)
        self._on_selection_changed(list(sm.get_selected()))

    def _on_edit_command(self, result) -> None:
        if getattr(result, "geometry_dirty", False) and self.visible and not self._dirty:
            self._refresh_draft()
            self._update_groups(None)
            
    def _on_selection_changed(self, items: list) -> None:
        if not items:
            proj = self._resolve_project()
            if proj is not None:
                self.bind([proj], title="Proje", readonly=True)
                return
        self.bind(items)

    def close(self) -> None:
        if self._sel_mgr is not None:
            self._sel_mgr.unsubscribe(self._on_selection_changed)
            self._sel_mgr = None
        super().close()

    def toggle(self) -> None:
        if self.visible:
            self.close()
        else:
            self.open()

    def set_context(self, *_args, **_kwargs) -> None:
        pass

    def bind(
        self,
        target,
        groups: list[Group] | None = None,
        *,
        title: str | None = None,
        readonly: bool = False,
    ) -> None:
        if target is None:
            self._bind_originals = []
        elif isinstance(target, (list, tuple, set)):
            self._bind_originals = [t for t in target if t is not None]
        else:
            self._bind_originals = [target]
        self._custom_entry_keys.clear()
        if title is not None:
            self.title = title
        elif self._bind_originals:
            self.title = "Özellikler"
        self._refresh_draft()
        self._update_groups(groups, readonly=readonly)
        self.visible = True

    def _draft_targets(self):
        return self._bind_originals or None

    def _draft_changed(self) -> None:
        self._update_groups(None)
        if callable(getattr(self, "on_changed", None)):
            self.on_changed()

    def _update_groups(self, groups: list[Group] | None, *, readonly: bool = False) -> None:
        self.targets = list(self._draft_data or [])
        types = list(dict.fromkeys(type(t).__name__ for t in self.targets))
        if len(types) == 1:
            self.active_type = types[0]
        elif self.active_type not in types:
            self.active_type = types[0] if types else None

        resolved = list(groups) if groups is not None else self._resolve_schema_for_active()
        if readonly:
            self.groups = [
                Group(
                    title=g.title,
                    fields=[replace(f, editable=False) for f in g.fields],
                    default_open=g.default_open,
                    actions=list(g.actions),
                )
                for g in resolved
            ]
        else:
            self.groups = resolved

    def _resolve_schema_for_active(self) -> list[Group]:
        act = self.active_targets
        if not act:
            return []
        sample = act[0]
        key = (type(sample).__name__, len(act))
        cached = self._schema_cache.get(key)
        if cached is not None:
            return cached

        result = schema_for_object(sample)
        if not result or all(
            g.title.lower() in ("genel", "general") and not g.fields for g in result
        ):
            result = generic_schema_for(sample)
        self._schema_cache[key] = result
        return result

    def _inspect_field(self, objs: list[Any], key: str) -> tuple[Any, list[Any]]:
        raw_vals = [getattr(o, key, None) for o in objs]
        unique_vals: list[Any] = []
        for v in raw_vals:
            if not any(_same_val(v, u) for u in unique_vals):
                unique_vals.append(v)

        if len(unique_vals) == 1:
            return unique_vals[0], unique_vals
        return _MIXED, unique_vals

    def draw_groups(self, obj: Any, groups: list[Group]) -> None:
        table_flags = (
            imgui.TableFlags_.borders_inner_h
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.no_saved_settings
        )

        for gi, group in enumerate(groups):
            flags = imgui.TreeNodeFlags_.default_open if group.default_open else 0
            if not imgui.collapsing_header(f"{group.title}##grp_{gi}", flags):
                continue

            if not group.fields:
                continue

            imgui.push_id(f"grp_{gi}")
            try:
                if imgui.begin_table(f"##schema_tbl_{gi}", 3, table_flags):
                    imgui.table_setup_column("Alan", imgui.TableColumnFlags_.width_fixed, 125.0)
                    imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_stretch)
                    imgui.table_setup_column("Birim", imgui.TableColumnFlags_.width_fixed, 55.0)

                    for f in group.fields:
                        self.draw_field(obj, f)
                    imgui.end_table()
            finally:
                imgui.pop_id()

    def draw_content(self) -> None:
        if not self.targets:
            imgui.text_disabled("Seçili eleman yok")
            return

        act = self.active_targets
        if not act:
            imgui.text_disabled("Ağaçtan bir düğüm seçin")
            return

        types = list(dict.fromkeys(type(t).__name__ for t in self.targets))
        if len(types) > 1:
            for ti, tname in enumerate(types):
                if ti > 0:
                    imgui.same_line()
                cnt = sum(1 for t in self.targets if type(t).__name__ == tname)
                selected = tname == self.active_type
                if selected:
                    imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(0.25, 0.50, 0.85, 1.0))
                if imgui.button(f"{tname} ({cnt})##type_{tname}"):
                    self.active_type = tname
                    self.groups = self._resolve_schema_for_active()
                    self._custom_entry_keys.clear()
                if selected:
                    imgui.pop_style_color()
            imgui.separator()

        act = self.active_targets
        imgui.text_disabled(f"Seçili: {len(act)} {self.active_type}")
        imgui.separator()

        self.draw_groups(act, self.groups)

    def draw_field(self, objs: list[Any], f: Field) -> None:
        if not objs:
            return
            
        common_val, unique_vals = self._inspect_field(objs, f.key)
        is_mixed = common_val is _MIXED

        sample_val = next((v for v in unique_vals if v is not None), None)
        kind = self.get_field_kind(sample_val) if f.kind == "auto" else f.kind
        label = f.label or f.key

        imgui.table_next_row()
        imgui.push_id(f"multi_{self.active_type}_{f.key}")
        try:
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text(label)

            imgui.table_set_column_index(1)
            imgui.set_next_item_width(-1)

            if kind == "command":
                self._draw_multi_action(objs, f)
            elif not f.editable or kind == "info":
                if is_mixed:
                    preview = ", ".join(str(v) for v in unique_vals[:4])
                    if len(unique_vals) > 4:
                        preview += "..."
                    imgui.text_disabled(f"*Farklı* [{preview}]")
                else:
                    imgui.text_disabled("-" if common_val is None else str(common_val))
            elif (
                is_mixed
                and f.key not in self._custom_entry_keys
                and kind in ("float", "int", "str", "enum", "bool")
            ):
                fmt_val = (
                    (lambda v: f"{v:{f.format[1:]}}" if isinstance(v, float) else str(v))
                    if kind == "float"
                    else str
                )
                items = (
                    [f"*Farklı* ({len(unique_vals)} değer)"]
                    + [fmt_val(v) for v in unique_vals]
                    + ["✎ Yeni değer gir..."]
                )
                changed, sel_idx = imgui.combo(f"##mix_{f.key}", 0, items)
                if changed:
                    if sel_idx == len(items) - 1:
                        self._custom_entry_keys.add(f.key)
                    elif sel_idx > 0:
                        picked = unique_vals[sel_idx - 1]
                        self._apply_to_all(objs, f.key, picked)
            else:
                base_val = sample_val if is_mixed else common_val
                changed, new_val = self._draw_single_widget(f, kind, base_val)
                if changed:
                    self._apply_to_all(objs, f.key, new_val)
                    self._custom_entry_keys.discard(f.key)

            imgui.table_set_column_index(2)
            if f.unit:
                imgui.align_text_to_frame_padding()
                imgui.text_disabled(f.unit)
        finally:
            imgui.pop_id()

    @staticmethod
    def get_field_kind(value: Any) -> str:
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
        if isinstance(value, list):
            return "list"
        return "unknown"

    @staticmethod
    def color_edit3(
        label: str,
        color,
        palette=DEFAULT_PALETTE,
        show_popup: bool = True,
        expanded: bool = False,
    ):
        r, g, b = (
            (float(color[0]), float(color[1]), float(color[2]))
            if color and len(color) >= 3
            else (0.8, 0.8, 0.8)
        )
        changed = False

        if label:
            imgui.text(label)
            imgui.same_line()

        if imgui.color_button(f"##{label}_swatch", imgui.ImVec4(r, g, b, 1.0)) and show_popup:
            imgui.open_popup(f"##{label}_palette_popup")

        if show_popup and imgui.begin_popup(f"##{label}_palette_popup"):
            try:
                cols = 4
                for i, (pr, pg, pb) in enumerate(palette):
                    imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(pr, pg, pb, 1.0))
                    imgui.push_style_color(
                        imgui.Col_.button_hovered,
                        imgui.ImVec4(min(pr * 1.15, 1.0), min(pg * 1.15, 1.0), min(pb * 1.15, 1.0), 1.0),
                    )
                    imgui.push_style_color(
                        imgui.Col_.button_active,
                        imgui.ImVec4(pr * 0.85, pg * 0.85, pb * 0.85, 1.0),
                    )
                    clicked = imgui.button(f"##pal_{label}_{i}", imgui.ImVec2(28, 28))
                    imgui.pop_style_color(3)
                    if clicked:
                        r, g, b = pr, pg, pb
                        changed = True
                        imgui.close_current_popup()
                    if (i + 1) % cols != 0 and i != len(palette) - 1:
                        imgui.same_line()
            finally:
                imgui.end_popup()

        if expanded and imgui.collapsing_header(f"RGB##{label}_rgb"):
            imgui.push_item_width(120)
            c, r = imgui.slider_float(f"R##{label}", r, 0.0, 1.0)
            changed = changed or c
            c, g = imgui.slider_float(f"G##{label}", g, 0.0, 1.0)
            changed = changed or c
            c, b = imgui.slider_float(f"B##{label}", b, 0.0, 1.0)
            changed = changed or c
            imgui.pop_item_width()

        return changed, (r, g, b)

    @staticmethod
    def vector6_picker(
        value,
        label: str = "Düzenle",
        uid: str = "",
        components=None,
        presets=None,
        readonly: bool = False,
    ):
        changed = False
        popup = f"##vector6_{uid or label}"

        if components is None or value is None:
            return False, value

        caption = (
            "●"
            if all(getattr(value, attr, False) for attr, _ in components)
            else "◐"
            if any(getattr(value, attr, False) for attr, _ in components)
            else "○"
        )

        if imgui.button(f"{label} [{caption}]##btn_{uid or label}"):
            imgui.open_popup(popup)

        if imgui.begin_popup(popup):
            try:
                for attr, display in components:
                    current = getattr(value, attr, 0.0)
                    if isinstance(current, bool):
                        c, v = imgui.checkbox(f"{display}##{uid}_{attr}", current)
                    else:
                        imgui.set_next_item_width(140)
                        c, v = imgui.input_float(
                            f"{display}##{uid}_{attr}",
                            float(current or 0.0),
                            0.0,
                            0.0,
                            "%.3f",
                        )

                    if c and not readonly:
                        setattr(value, attr, v)
                        changed = True

                if presets and not readonly:
                    imgui.separator()
                    for i, (name, values) in enumerate(presets.items()):
                        if imgui.button(f"{name}##{uid}_{i}"):
                            for (attr, _), v in zip(components, values):
                                setattr(value, attr, v)
                            changed = True
                        if i < len(presets) - 1:
                            imgui.same_line()
            finally:
                imgui.end_popup()

        return changed, value

    def _draw_single_widget(self, f: Field, kind: str, value: Any) -> tuple[bool, Any]:
        if kind == "info":
            imgui.text_disabled("-" if value is None else str(value))
            return False, value

        if kind == "section_ref":
            return self._draw_catalog_ref(f, value, "sections")

        if kind == "link_prop_ref":
            return self._draw_catalog_ref(f, value, "link_props")

        if kind == "string_select":
            return self._draw_string_select(f, value)

        if kind == "float3":
            vals = list(value) if value is not None and len(value) >= 3 else [0.0, 0.0, 0.0]
            changed, new_vals = imgui.input_float3(f"##{f.key}", [float(x) for x in vals[:3]], f.format)
            return changed, tuple(new_vals) if changed else value

        if value is None and kind not in ("str", "color", "bool"):
            imgui.text_disabled("Yok (None)")
            return False, value

        if kind == "str":
            return imgui.input_text(f"##{f.key}", "" if value is None else str(value))

        if kind == "color":
            return self.color_edit3("", value)

        if kind == "dataclass_ref":
            return self._draw_dataclass_ref_widget(f, value)

        if kind == "readonly":
            s = repr(value)
            if len(s) > 80:
                s = s[:77] + "..."
            imgui.text_disabled(s)
            if imgui.is_item_hovered():
                imgui.set_tooltip(repr(value))
            return False, value

        if kind == "bool":
            return imgui.checkbox(f"##{f.key}", bool(value))

        if kind == "int":
            return imgui.input_int(f"##{f.key}", int(value or 0), step=int(f.step))

        if kind == "float":
            return imgui.input_float(
                f"##{f.key}",
                float(value or 0.0),
                f.step,
                f.step * 10,
                f.format,
            )

        if kind == "enum":
            if isinstance(value, Enum):
                enum_type = type(value)
                options = list(enum_type)
                current = options.index(value)
                changed, selected = imgui.combo(
                    f"##{f.key}",
                    current,
                    [item.name for item in options],
                )
                return changed, (options[selected] if changed else value)
            if f.choices:
                cur = str(value) if value is not None else ""
                idx = f.choices.index(cur) if cur in f.choices else 0
                changed, selected = imgui.combo(f"##{f.key}", idx, f.choices)
                return changed, (f.choices[selected] if changed else value)
            imgui.text_disabled("Geçersiz enum")
            return False, value

        if kind == "list":
            imgui.text(str(value))
            return False, value

        imgui.text_disabled(f"Desteklenmeyen: {kind}")
        return False, value

    def _draw_catalog_ref(self, f: Field, value: Any, container_attr: str) -> tuple[bool, Any]:
        proj = self._resolve_project()
        if proj is None:
            imgui.text_disabled("<proje yok>")
            return False, value
        cont = getattr(proj, container_attr, None) or {}
        cur_name = value if isinstance(value, str) else getattr(value, "name", "")
        changed = False
        if imgui.begin_combo(f"##{f.key}", cur_name or "<yok>"):
            if imgui.selectable("<yok>", not cur_name)[0]:
                changed = True
                value = None
            for k, v in sorted(cont.items()):
                c, _ = imgui.selectable(k, k == cur_name)
                if c:
                    changed = True
                    value = v
            imgui.end_combo()
        return changed, value

    def _draw_string_select(self, f: Field, value: Any) -> tuple[bool, Any]:
        choices = list(f.choices or [])
        if not choices and f.key == "section_name":
            proj = self._resolve_project()
            area_secs = getattr(proj, "area_sections", None) or {}
            choices = sorted(area_secs.keys())
        cur = str(value) if value is not None else ""
        if not choices:
            return imgui.input_text(f"##{f.key}", cur)
        if cur and cur not in choices:
            choices = [cur] + choices
        idx = choices.index(cur) if cur in choices else 0
        changed, selected = imgui.combo(f"##{f.key}", idx, choices)
        return changed, (choices[selected] if changed else value)

    def _draw_multi_action(self, objs: list[Any], f: Field) -> None:
        action = f.action
        if not action:
            return
        if not action.enabled:
            imgui.text_disabled("-")
            return

        if action.schema:
            schema = PICKER_SCHEMAS.get(action.schema)
            if schema is None:
                imgui.text_disabled(f"Bilinmeyen şema: {action.schema}")
                return
            if len(objs) == 1:
                val = getattr(objs[0], f.key, None)
                if val is None:
                    imgui.text_disabled("Atanmamış")
                    return
                uid = f"{getattr(objs[0], 'unique_id', id(objs[0]))}_{f.key}"
                changed, new_val = self.vector6_picker(
                    value=val,
                    label=action.label,
                    uid=uid,
                    **schema,
                )
                if changed:
                    setattr(objs[0], f.key, new_val)
                    self._mark_dirty_for(objs)
            else:
                if self._multi_vector6_picker(objs, f.key, action.label, **schema):
                    self._mark_dirty_for(objs)
            return

        target_arg = objs[0] if len(objs) == 1 else list(objs)
        if action.command is not None:
            if imgui.button(f"{action.label}##cmd_{f.key}"):
                c = action.command(target_arg) if callable(action.command) else action.command
                if c is not None and self.app is not None and hasattr(self.app, "put_command"):
                    self.app.put_command(c)
            return

        if action.callback is not None:
            if imgui.button(f"{action.label}##cb_{f.key}"):
                action.callback(target_arg, self.app)

    def _multi_vector6_picker(
        self,
        objs: list[Any],
        key: str,
        label: str = "Düzenle",
        components=None,
        presets=None,
    ) -> bool:
        if not components:
            return False
        vals = [getattr(o, key, None) for o in objs if getattr(o, key, None) is not None]
        if not vals:
            imgui.text_disabled("Atanmamış")
            return False

        any_changed = False
        popup = f"##multi_v6_{key}_{id(self)}"
        if imgui.button(f"{label} ({len(vals)} adet)##btn_mv6_{key}"):
            imgui.open_popup(popup)

        if imgui.begin_popup(popup):
            try:
                for attr, display in components:
                    comp_vals = [getattr(v, attr, 0.0) for v in vals]
                    first = comp_vals[0]
                    is_same = all(
                        (x == first) if isinstance(first, bool) else abs(float(x) - float(first)) <= 1e-9
                        for x in comp_vals
                    )
                    if isinstance(first, bool):
                        lbl = display if is_same else f"{display} (Farklı)"
                        c, new_v = imgui.checkbox(
                            f"{lbl}##mv6_{key}_{attr}", first if is_same else False
                        )
                        if c:
                            for v in vals:
                                setattr(v, attr, bool(new_v))
                            any_changed = True
                    else:
                        imgui.set_next_item_width(140)
                        lbl = display if is_same else f"{display} (Farklı)"
                        c, new_v = imgui.input_float(
                            f"{lbl}##mv6_{key}_{attr}",
                            float(first) if is_same else 0.0,
                            0.0,
                            0.0,
                            "%.3f",
                        )
                        if c:
                            for v in vals:
                                setattr(v, attr, float(new_v))
                            any_changed = True

                if presets:
                    imgui.separator()
                    for i, (name, p_values) in enumerate(presets.items()):
                        if imgui.button(f"{name}##mv6_{key}_{i}"):
                            for v in vals:
                                for (attr, _), pv in zip(components, p_values):
                                    setattr(v, attr, pv)
                            any_changed = True
                        if i < len(presets) - 1:
                            imgui.same_line()
            finally:
                imgui.end_popup()
        return any_changed

    def _draw_dataclass_ref_widget(self, f: Field, value: Any) -> tuple[bool, Any]:
        proj = self._resolve_project()
        if proj is None:
            imgui.text_disabled("<proje yok>")
            return False, value
        container_attr = None
        for attr in (
            "materials",
            "sections",
            "area_sections",
            "link_props",
            "load_patterns",
            "load_cases",
            "combinations",
            "stories",
        ):
            cont = getattr(proj, attr, None) or {}
            if cont and any(type(v).__name__ == type(value).__name__ for v in cont.values()):
                container_attr = attr
                break
        if container_attr is None:
            imgui.text_disabled(f"<{type(value).__name__} referansı>")
            return False, value
        cont = getattr(proj, container_attr)
        cur_name = getattr(value, "name", "")
        changed = False
        if imgui.begin_combo(f"##{f.key}", cur_name or "<yok>"):
            if imgui.selectable("<yok>", not value)[0]:
                changed = True
                value = None
            for k, v in sorted(cont.items()):
                c, _ = imgui.selectable(k, k == cur_name)
                if c:
                    changed = True
                    value = v
            imgui.end_combo()
        return changed, value