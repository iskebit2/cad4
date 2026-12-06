# ui/base/schema_panel.py
from __future__ import annotations

import copy
from typing import Any

from imgui_bundle import imgui

from app.settings.categories import Category
from assets.themes import ICONS
from ui.inspector.adapters import element_to_values, values_to_element
from ui.helpers.schemas import (
    CatalogAdapter,
    Field,
    Group,
    get_path,
    schema_for_object,
    set_path,
)
from ui.widgets.color_picker import color_edit3


class SchemaPanel:
    """PanelBase'den bağımsız, şema tabanlı genel amaçlı temel panel sınıfı.
    Hem doğrudan kullanılabilir hem de özel şema panelleri için alt sınıflanabilir.
    """

    __abstract__ = False
    panel_name = "schema_panel"
    title = "Özellikler"
    category = Category.TOOLS
    quick = False
    shortcut = ""
    menu_label = "Özellikler"
    icon = "settings"
    context = ()

    default_width = 400.0
    default_height = 460.0
    default_pos = (860.0, 110.0)

    def __init__(
        self,
        app=None,
        *,
        title: str | None = None,
        live: bool = False,
        target: Any = None,
        schema: list[Group] | None = None,
    ):
        self.app = app
        if title is not None:
            self.title = title
        self.live = bool(live)

        self.visible: bool = False
        self._first_open: bool = True

        self.target: Any = None
        self.schema: list[Group] = []
        self._draft: dict[str, Any] = {}
        self._original: dict[str, Any] = {}
        self.catalog: CatalogAdapter | None = CatalogAdapter(app) if app is not None else None

        if target is not None:
            self.bind(target, schema)

    # ------------------------------------------------------------------
    # PanelRegistry & UIHost Yaşam Döngüsü API'si
    # ------------------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self.visible

    def show(self) -> None:
        self.open()

    def hide(self) -> None:
        self.close()

    def close(self) -> None:
        self.visible = False

    def toggle(self) -> None:
        if self.visible:
            self.close()
        else:
            self.open()

    def set_context(self, ctx: dict) -> None:
        if "app" in ctx and ctx["app"] is not None:
            self.app = ctx["app"]
            if self.catalog is None:
                self.catalog = CatalogAdapter(self.app)

    def open(
        self,
        target: Any = None,
        schema: list[Group] | None = None,
        *,
        title: str | None = None,
        live: bool | None = None,
        onbind=None,
        **kwargs,
    ) -> None:
        if callable(onbind):
            onbind(self)
            self.visible = True
            return
        if target is not None:
            self.bind(target, schema, title=title, live=live)
            return
        if title is not None:
            self.title = title
        if live is not None:
            self.live = bool(live)
        if self.target is not None:
            self.reload()
        self.visible = True

    # ------------------------------------------------------------------
    # Hedef Nesne ve Şema Bağlama
    # ------------------------------------------------------------------
    def bind(
        self,
        target: Any,
        schema: list[Group] | None = None,
        *,
        title: str | None = None,
        live: bool | None = None,
    ) -> None:
        self.target = target
        if title is not None:
            self.title = title
        if live is not None:
            self.live = bool(live)
        if self.catalog is None and self.app is not None:
            self.catalog = CatalogAdapter(self.app)

        self.schema = schema if schema is not None else schema_for_object(target)
        self.reload()
        self.visible = True

    def reload(self) -> None:
        self._draft.clear()
        self._original.clear()
        if self.target is None:
            return

        vals: dict[str, Any] = {}
        try:
            vals = element_to_values(
                self.target,
                analysis_data=getattr(self.target, "analysis_data", None),
                catalog=self.catalog,
            )
        except Exception:
            vals = {}

        # Adaptörde olmayan doğrudan nesne özniteliklerini (Viewport, Grid vb.) oku
        for grp in self.schema:
            for f in grp.fields:
                if f.kind == "action":
                    continue
                if get_path(vals, f.key) is None:
                    raw = _read_attr_path(self.target, f.key)
                    if raw is not None:
                        set_path(vals, f.key, _normalize_value(f.kind, raw))

        self._original = _deep_copy(vals)
        self._draft = _deep_copy(vals)

    def is_dirty(self) -> bool:
        return self._draft != self._original

    def apply(self) -> bool:       
        if self.target is None or not self.is_dirty():
            return False

        # Domain nesneleri için adaptör yazımı; proxy'lerde atla.
        if not _is_proxy_target(self.target):
            try:
                values_to_element(
                    self.target,
                    self._draft,
                    analysis_data=getattr(self.target, "analysis_data", None),
                    catalog=self.catalog,
                )
            except Exception:
                pass

        wrote_any = False
        for grp in self.schema:
            for f in grp.fields:
                if f.kind in ("action", "info"):
                    continue
                if not f.editable:
                    continue
                val = get_path(self._draft, f.key)
                if _try_write_attr_path(self.target, f.key, val):
                    wrote_any = True

        # Viewport proxy'leri invalidate'i kendi setter'larında yapıyor;
        # yine de hedef bir mark_dirty sunuyorsa çağır.
        if hasattr(self.target, "mark_dirty"):
            self.target.mark_dirty()

        self._original = _deep_copy(self._draft)
        self.on_applied()
        return True

    def cancel(self) -> None:
        self._draft = _deep_copy(self._original)

    def on_applied(self) -> None:
        """Alt sınıflar veya dış dinleyiciler tarafından ezilebilir."""
        if self.app is None:
            return
        import app.commands as cmd
        self.app.put_command(cmd.RefreshGeometry())

    # ------------------------------------------------------------------
    # Çizim ve TopBar
    # ------------------------------------------------------------------
    def draw(self) -> None:
        if not self.visible:
            return

        if self._first_open:
            imgui.set_next_window_pos(imgui.ImVec2(*self.default_pos), imgui.Cond_.first_use_ever)
            imgui.set_next_window_size(imgui.ImVec2(self.default_width, self.default_height), imgui.Cond_.first_use_ever)
            self._first_open = False

        win_title = f"{self.title}###{self.panel_name}_{id(self)}"
        expanded, p_open = imgui.begin(win_title, True)
        try:
            if not p_open:
                self.close()
                return
            if not expanded:
                return

            self._draw_topbar()
            imgui.separator()
            self._draw_body()
        finally:
            imgui.end()

    def _draw_topbar(self) -> None:
        io = imgui.get_io()
        dirty = self.is_dirty()

        if not self.live and io.key_ctrl and imgui.is_key_pressed(imgui.Key.enter) and dirty:
            self.apply()
            dirty = False

        imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(4, 4))
        try:
            if not self.live:
                # Uygula
                if not dirty:
                    imgui.begin_disabled()
                if imgui.button(f"{ICONS.get('apply', '✔')}##sp_apply", imgui.ImVec2(26, 22)):
                    self.apply()
                if imgui.is_item_hovered():
                    imgui.set_tooltip("Uygula (Ctrl+Enter)")
                if not dirty:
                    imgui.end_disabled()

                imgui.same_line(0, 3)

                # İptal / Geri Al
                if not dirty:
                    imgui.begin_disabled()
                if imgui.button(f"{ICONS.get('close', '✖')}##sp_cancel", imgui.ImVec2(26, 22)):
                    self.cancel()
                if imgui.is_item_hovered():
                    imgui.set_tooltip("Değişiklikleri Geri Al")
                if not dirty:
                    imgui.end_disabled()

                imgui.same_line(0, 6)
                imgui.text_disabled("|")
                imgui.same_line(0, 6)

            # Yenile (Hedef nesneden tekrar oku)
            if imgui.button(f"{ICONS.get('refresh', '↻')}##sp_reload", imgui.ImVec2(26, 22)):
                self.reload()
            if imgui.is_item_hovered():
                imgui.set_tooltip("Nesneden Yeniden Yükle")

            # Sağda hedef başlığı ve kirli göstergesi
            if self.target is not None:
                imgui.same_line(0, 8)
                t_name = type(self.target).__name__
                lbl = getattr(self.target, "label", None) or getattr(self.target, "name", "")
                header_txt = f"{t_name}: {lbl}" if lbl else t_name
                imgui.text_colored(imgui.ImVec4(0.75, 0.85, 1.0, 1.0), header_txt)
                if not self.live and dirty:
                    imgui.same_line(0, 6)
                    imgui.text_colored(imgui.ImVec4(1.0, 0.75, 0.3, 1.0), "●")
        finally:
            imgui.pop_style_var(1)

    def _draw_body(self) -> None:
        if self.target is None:
            imgui.text_disabled("Bağlı nesne yok")
            return
        if not self.schema:
            imgui.text_disabled("(şema yok)")
            return

        table_flags = (
            imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.borders_inner_h
            | imgui.TableFlags_.no_saved_settings
        )

        for gi, grp in enumerate(self.schema):
            if grp.default_open:
                imgui.set_next_item_open(True, imgui.Cond_.once)
            if not imgui.collapsing_header(f"{grp.title}##sp_grp_{gi}"):
                continue

            actions = getattr(grp, "actions", None)
            if actions:
                self._draw_group_actions(gi, actions)

            if grp.fields and imgui.begin_table(f"##sp_tbl_{gi}", 2, table_flags):
                imgui.table_setup_column("Key", imgui.TableColumnFlags_.width_fixed, 130.0)
                imgui.table_setup_column("Value", imgui.TableColumnFlags_.width_stretch)
                for f in grp.fields:
                    self._draw_field(f)
                imgui.end_table()

    def _draw_group_actions(self, group_idx: int, actions: list) -> None:
        imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(4, 4))
        try:
            for ai, act in enumerate(actions):
                if ai > 0:
                    imgui.same_line()
                if not getattr(act, "enabled", True):
                    imgui.begin_disabled()
                icon = getattr(act, "icon", None)
                btn_text = f"{icon} {act.label}" if icon else act.label
                clicked = imgui.button(f"{btn_text}##sp_{group_idx}_act_{ai}")
                hovered = imgui.is_item_hovered()
                if not getattr(act, "enabled", True):
                    imgui.end_disabled()
                tip = getattr(act, "tooltip", None)
                if tip and hovered:
                    imgui.set_tooltip(tip)
                if clicked:
                    cmd_obj = getattr(act, "command", None)
                    cb = getattr(act, "callback", None)
                    if cmd_obj is not None and self.app is not None:
                        c = cmd_obj(self.target) if callable(cmd_obj) else cmd_obj
                        if c is not None:
                            self.app.put_command(c)
                    elif callable(cb):
                        cb(self.target, self.app)
        finally:
            imgui.pop_style_var(1)

    def _draw_field(self, f: Field) -> None:
        value = get_path(self._draft, f.key)

        imgui.table_next_row()
        imgui.table_set_column_index(0)
        imgui.align_text_to_frame_padding()
        label = f.label or f.key
        if f.unit:
            label = f"{label} ({f.unit})"
        imgui.text(label)

        imgui.table_set_column_index(1)
        imgui.set_next_item_width(-1)
        imgui.push_id(f.key)
        if not f.editable:
            imgui.begin_disabled()
        try:
            changed, new_val = self._dispatch_field(f, value)
        finally:
            if not f.editable:
                imgui.end_disabled()
            imgui.pop_id()

        if changed:
            set_path(self._draft, f.key, new_val)
            self._on_field_changed(f.key, new_val)
            if self.live:
                self.apply()

    def _on_field_changed(self, key: str, value: Any) -> None:
        if key == "section_name" and self.catalog is not None:
            sec = self.catalog.get_area_section(str(value or ""))
            if sec is not None:
                mat = getattr(sec, "material", None)
                set_path(self._draft, "area_section", f"{sec.name} ({sec.area_type}, t={sec.thickness:g})")
                set_path(self._draft, "material_info", getattr(mat, "name", "—") if mat else "—")
                if get_path(self._draft, "thick_over") is None:
                    set_path(self._draft, "thickness", float(sec.thickness))
            else:
                set_path(self._draft, "area_section", f"{value} (tanımsız)" if value else "—")
                set_path(self._draft, "material_info", "—")

    def _dispatch_field(self, f: Field, value: Any) -> tuple[bool, Any]:
        kind = f.kind

        if kind == "bool":
            c, nv = imgui.checkbox("##v", bool(value))
            return c, bool(nv)

        if kind == "int":
            c, nv = imgui.input_int("##v", int(value or 0))
            return c, int(nv)

        if kind == "float":
            c, nv = imgui.input_float("##v", float(value or 0.0), step=f.step, format=f.format)
            return c, float(nv)

        if kind == "float3":
            vec = list(map(float, value)) if value is not None and len(value) >= 3 else [0.0, 0.0, 0.0]
            c, nv = imgui.input_float3("##v", vec, format=f.format)
            return c, list(nv)

        if kind == "str":
            c, nv = imgui.input_text("##v", str(value or ""))
            return c, str(nv)

        if kind == "color":
            rgb = list(value[:3]) if (value and len(value) >= 3) else [0.5, 0.5, 0.5]
            c, nv = color_edit3("", rgb)
            if not c:
                return False, None
            alpha = value[3] if value and len(value) > 3 else 1.0
            return True, [*nv, alpha]

        if kind == "enum":
            choices = list(f.choices or [])
            cur = str(value) if value is not None else ""
            return _combo_items(choices, cur)

        if kind == "info":
            imgui.text_disabled(str(value) if value is not None else "—")
            return False, None

        if kind == "section_ref":
            if self.catalog is None:
                imgui.text_disabled("(catalog yok)")
                return False, None
            cur = getattr(value, "name", "") if value else ""
            c, picked = _combo_items(self.catalog.list_sections(), cur)
            return (True, self.catalog.get_section(picked)) if c and picked else (False, None)

        if kind == "material_ref":
            if self.catalog is None:
                imgui.text_disabled("(catalog yok)")
                return False, None
            cur = getattr(value, "name", "") if value else ""
            c, picked = _combo_items(self.catalog.list_materials(), cur)
            return (True, self.catalog.get_material(picked)) if c and picked else (False, None)

        if kind == "link_prop_ref":
            if self.catalog is None:
                imgui.text_disabled("(catalog yok)")
                return False, None
            cur = getattr(value, "name", "") if value else ""
            c, picked = _combo_items(self.catalog.list_link_props(), cur)
            return (True, self.catalog.get_link_prop(picked)) if c and picked else (False, None)

        if kind == "string_select":
            if self.catalog is not None and f.key == "section_name":
                c, picked = _combo_items(self.catalog.list_area_sections(), str(value or ""))
                return (True, picked) if c and picked is not None else (False, None)
            c, nv = imgui.input_text("##v", str(value or ""))
            return c, str(nv)

        imgui.text_disabled(repr(value)[:80] if value is not None else "—")
        return False, None


# ----------------------------------------------------------------------
# Yardımcılar
# ----------------------------------------------------------------------
def _combo_items(names: list[str], cur: str) -> tuple[bool, str | None]:
    items = list(names)
    if cur and cur not in items:
        items.insert(0, cur)
    if not items:
        return False, None
    idx = items.index(cur) if cur in items else -1
    changed, new_idx = imgui.combo("##v", idx, items)
    if not changed or not (0 <= new_idx < len(items)):
        return False, None
    return True, items[new_idx]


def _deep_copy(v: Any) -> Any:
    try:
        return copy.deepcopy(v)
    except Exception:
        return dict(v) if isinstance(v, dict) else v


def _normalize_value(kind: str, raw: Any) -> Any:
    if kind == "float3" and raw is not None:
        return [float(raw[0]), float(raw[1]), float(raw[2])]
    return raw


def _read_attr_path(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split("."):
        if cur is None or not hasattr(cur, part):
            return None
        cur = getattr(cur, part)
    return cur


def _is_proxy_target(obj: Any) -> bool:
    """Viewport proxy'leri gibi adaptörsüz hedefleri tespit eder."""
    name = type(obj).__name__
    return name.startswith("Viewport") or name.endswith("Proxy")


def _try_write_attr_path(obj: Any, path: str, value: Any) -> bool:
    parts = path.split(".")
    cur = obj
    for part in parts[:-1]:
        if cur is None or not hasattr(cur, part):
            return False
        cur = getattr(cur, part)
    last = parts[-1]
    if cur is None or not hasattr(cur, last):
        return False
    try:
        old = getattr(cur, last)
        if hasattr(old, "dtype") and hasattr(old, "shape"):
            import numpy as np
            setattr(cur, last, np.asarray(value, dtype=old.dtype))
        else:
            setattr(cur, last, value)
        return True
    except Exception:
        return False