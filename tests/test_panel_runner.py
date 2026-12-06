# tests/test_panel_runner.py
from __future__ import annotations
import glfw
import numpy as np
from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from typing import Any, Callable
from dataclasses import dataclass, field

from assets.themes import _load_fonts, _apply_dark_theme

from app.cad_app import CadApp
import app.commands as cmd
from ui.helpers.schemas import _SCHEMAS


# --------------------------------------------------
# Mock'lar (gerekirse)
# --------------------------------------------------
class MockObject:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
    def __getattr__(self, name):
        return None



import copy
from typing import Any

from imgui_bundle import imgui

from ui.base.panel_base import PanelBase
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


class SchemaPanel(PanelBase):
    """ui/inspector/schemas.py içindeki Group/Field şemalarını ve
    adapters.py dönüşümlerini doğrudan çalıştıran genel amaçlı panel.
    """

    def __init__(
        self,
        app=None,
        *,
        title: str = "Özellikler",
        live: bool = False,
        **overrides,
    ):
        self.live = live
        self.target: Any = None
        self.schema: list[Group] = []
        self.draft: dict[str, Any] = {}
        self._original: dict[str, Any] = {}
        self.catalog: CatalogAdapter | None = CatalogAdapter(app) if app is not None else None
        super().__init__(app=app, title=title, **overrides)

    # ------------------------------------------------------------------
    # Bağlama ve Veri Senkronizasyonu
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
            self.live = live
        if self.catalog is None and self.app is not None:
            self.catalog = CatalogAdapter(self.app)

        self.schema = schema if schema is not None else schema_for_object(target)
        self.reload()
        self.visible = True

    def open(self, target: Any = None, schema: list[Group] | None = None, **kwargs) -> None:
        if target is not None:
            self.bind(target, schema)
        else:
            super().open(**kwargs)

    def reload(self) -> None:
        self.draft.clear()
        self._original.clear()
        if self.target is None:
            return

        vals = element_to_values(
            self.target,
            analysis_data=getattr(self.target, "analysis_data", None),
            catalog=self.catalog,
        )
        # Adaptörde bulunmayan ancak şemada geçen ekstra yolları (ör. Viewport/custom objeler) oku
        for grp in self.schema:
            for f in grp.fields:
                if f.kind == "action":
                    continue
                if get_path(vals, f.key) is None:
                    raw = _read_attr_path(self.target, f.key)
                    if raw is not None:
                        set_path(vals, f.key, raw)

        self._original = _deep_copy(vals)
        self.draft = _deep_copy(vals)

    def is_dirty(self) -> bool:
        return self.draft != self._original

    def apply(self) -> bool:
        if self.target is None or not self.is_dirty():
            return False

        values_to_element(
            self.target,
            self.draft,
            analysis_data=getattr(self.target, "analysis_data", None),
            catalog=self.catalog,
        )
        # Özel (adaptör dışı) nesne yolları varsa doğrudan yaz
        for grp in self.schema:
            for f in grp.fields:
                if f.kind in ("action", "info"):
                    continue
                val = get_path(self.draft, f.key)
                _try_write_attr_path(self.target, f.key, val)

        if hasattr(self.target, "mark_dirty"):
            self.target.mark_dirty()

        self._original = _deep_copy(self.draft)
        self._notify_geometry_changed()
        return True

    def cancel(self) -> None:
        self.draft = _deep_copy(self._original)

    def _notify_geometry_changed(self) -> None:
        if self.app is None:
            return
        import app.commands as cmd
        self.app.put_command(cmd.RefreshGeometry())

    # ------------------------------------------------------------------
    # Çizim
    # ------------------------------------------------------------------
    def draw_content(self) -> None:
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

        if not self.live:
            imgui.separator()
            dirty = self.is_dirty()
            if not dirty:
                imgui.begin_disabled()
            if imgui.button("Uygula"):
                self.apply()
            imgui.same_line()
            if imgui.button("Sıfırla"):
                self.cancel()
            if not dirty:
                imgui.end_disabled()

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
        value = get_path(self.draft, f.key)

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
            set_path(self.draft, f.key, new_val)
            self._on_field_changed(f.key, new_val)
            if self.live:
                self.apply()

    def _on_field_changed(self, key: str, value: Any) -> None:
        if key == "section_name" and self.catalog is not None:
            sec = self.catalog.get_area_section(str(value or ""))
            if sec is not None:
                mat = getattr(sec, "material", None)
                set_path(self.draft, "area_section", f"{sec.name} ({sec.area_type}, t={sec.thickness:g})")
                set_path(self.draft, "material_info", getattr(mat, "name", "—") if mat else "—")
                if get_path(self.draft, "thick_over") is None:
                    set_path(self.draft, "thickness", float(sec.thickness))
            else:
                set_path(self.draft, "area_section", f"{value} (tanımsız)" if value else "—")
                set_path(self.draft, "material_info", "—")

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


def _read_attr_path(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split("."):
        if cur is None or not hasattr(cur, part):
            return None
        cur = getattr(cur, part)
    return cur


def _try_write_attr_path(obj: Any, path: str, value: Any) -> None:
    parts = path.split(".")
    cur = obj
    for part in parts[:-1]:
        if cur is None or not hasattr(cur, part):
            return
        cur = getattr(cur, part)
    last = parts[-1]
    if cur is not None and hasattr(cur, last):
        try:
            setattr(cur, last, value)
        except Exception:
            pass


# --------------------------------------------------
# Ana akış
# --------------------------------------------------
app = CadApp()
p = r"D:\Program\cad4\model.cd4"
app.put_command(cmd.OpenProject(path=p))
app.tick(0.016)

proj = app.current_project
print("Project:", proj)

if not proj.math_model.frames:
    raise RuntimeError("Frame yok — test verisi eksik")

frame = next(iter(proj.math_model.frames.values()))

panel = SchemaPanel(app, live=False)
panel.bind(frame)

# --------------------------------------------------
# GLFW / ImGui
# --------------------------------------------------
if not glfw.init():
    raise RuntimeError("GLFW başlatılamadı")

window = glfw.create_window(1100, 750, "CAD4 Inspector Test", None, None)
if not window:
    glfw.terminate()
    raise RuntimeError("GLFW window oluşturulamadı")

glfw.make_context_current(window)
glfw.swap_interval(1)

imgui.create_context()
io = imgui.get_io()
io.config_flags |= imgui.ConfigFlags_.docking_enable
io.config_windows_move_from_title_bar_only = True

impl = GlfwRenderer(window)
_load_fonts()
_apply_dark_theme()

from OpenGL.GL import (
    glViewport, glClearColor, glClear, GL_COLOR_BUFFER_BIT,
)



while not glfw.window_should_close(window):
    glfw.poll_events()
    impl.process_inputs()
    imgui.new_frame()

    imgui.begin("Başla")

    panel.draw()
    imgui.end()
    imgui.render()

    width, height = glfw.get_framebuffer_size(window)
    glViewport(0, 0, width, height)
    glClearColor(0.12, 0.13, 0.15, 1.0)
    glClear(GL_COLOR_BUFFER_BIT)

    impl.render(imgui.get_draw_data())
    glfw.swap_buffers(window)

impl.shutdown()
imgui.destroy_context()
glfw.terminate()