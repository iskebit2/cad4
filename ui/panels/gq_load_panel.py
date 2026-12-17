# ui/panels/gq_load_panel.py
from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from app.settings.categories import Category
from core.units import Dimension, UnitSystem, unit_label
from data.material_data import MATERIAL_WEIGHTS
from loads.load_definition import LoadDefinition
from loads.load_manager import LoadManager
from ui.base.panel_base import PanelBase

# core/units.py içinde ayrıca sabit aramak zorunda kalmamak için yerel liste
_DISPLAY_UNITS: tuple[UnitSystem, ...] = (
    UnitSystem.KN_M,
    UnitSystem.KGF_M,
    UnitSystem.TONF_M,
    UnitSystem.N_MM,
)


class GQLoadPanel(PanelBase):
    __abstract__ = False
    panel_name = "gq_load_panel"
    title = "G / Q Yük Tanımları"
    category = Category.LOADS
    quick = False
    context = ()
    uses_draft = False
    show_apply_bar = False

    width = 560
    height = 520
    pos_first_use = (120.0, 90.0)

    def __init__(self, app: Any = None, manager: LoadManager | None = None, **overrides: Any) -> None:
        self.manager = manager or LoadManager(material_weights=MATERIAL_WEIGHTS)
        self._display_unit: UnitSystem = UnitSystem.KN_M
        self._new_id: str = ""
        self._new_name: str = ""
        self._new_type: str = "G"
        self._new_value: float = 0.0
        self._status: str = ""
        super().__init__(app=app, **overrides)

    # ------------------------------------------------------------------
    def draw_content(self) -> None:
        # 1. Görüntüleme Birimi Seçici
        unit_labels = [u.value for u in _DISPLAY_UNITS]
        cur_idx = _DISPLAY_UNITS.index(self._display_unit) if self._display_unit in _DISPLAY_UNITS else 0

        imgui.text("Görüntüleme Birimi:")
        imgui.same_line(150)
        imgui.set_next_item_width(180)
        changed_u, new_u_idx = imgui.combo("##gq_disp_unit", cur_idx, unit_labels)
        if changed_u and 0 <= new_u_idx < len(_DISPLAY_UNITS):
            self._display_unit = _DISPLAY_UNITS[new_u_idx]

        u_lbl = unit_label(Dimension.AREA_LOAD, self._display_unit)
        imgui.separator()

        # 2. Yeni Yük Tanımı Formu
        self.section_label("Yeni Yük Tanımı Ekle")
        flags_form = imgui.TableFlags_.sizing_stretch_prop | imgui.TableFlags_.no_saved_settings
        if imgui.begin_table("##gq_form_tbl", 2, flags_form):
            imgui.table_setup_column("Alan", imgui.TableColumnFlags_.width_fixed, 120.0)
            imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_stretch)

            # ID
            imgui.table_next_row()
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text("ID")
            imgui.table_set_column_index(1)
            imgui.set_next_item_width(-1)
            ch_id, val_id = imgui.input_text("##gq_id", self._new_id)
            if ch_id:
                self._new_id = val_id

            # Tip (G / Q)
            imgui.table_next_row()
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text("Tip")
            imgui.table_set_column_index(1)
            types = ["G", "Q"]
            t_idx = types.index(self._new_type) if self._new_type in types else 0
            imgui.set_next_item_width(-1)
            ch_t, new_t_idx = imgui.combo("##gq_type", t_idx, types)
            if ch_t and 0 <= new_t_idx < len(types):
                self._new_type = types[new_t_idx]

            # Ad
            imgui.table_next_row()
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text("Ad")
            imgui.table_set_column_index(1)
            imgui.set_next_item_width(-1)
            ch_n, val_n = imgui.input_text("##gq_name", self._new_name)
            if ch_n:
                self._new_name = val_n

            # Değer
            imgui.table_next_row()
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text(f"Değer ({u_lbl})")
            imgui.table_set_column_index(1)
            imgui.set_next_item_width(-1)
            ch_v, val_v = imgui.input_float("##gq_val", float(self._new_value), 0.1, 1.0, "%.3f")
            if ch_v:
                self._new_value = float(val_v)

            imgui.end_table()

        can_add = bool(self._new_id.strip()) and bool(self._new_name.strip())
        if self.action_button("+ Ekle", width=110, enabled=can_add):
            self._add_definition(u_lbl)

        imgui.separator()

        # 3. Mevcut Tanımlar Tablosu
        defs = self.manager.list_definitions()
        self.section_label(f"Tanımlı Yükler ({len(defs)})")

        tbl_flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.scroll_y
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.no_saved_settings
        )
        if imgui.begin_table("##gq_list_tbl", 5, tbl_flags, imgui.ImVec2(0.0, 220.0)):
            imgui.table_setup_column("ID", imgui.TableColumnFlags_.width_fixed, 70.0)
            imgui.table_setup_column("Tip", imgui.TableColumnFlags_.width_fixed, 40.0)
            imgui.table_setup_column("Ad", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column(f"Değer ({u_lbl})", imgui.TableColumnFlags_.width_fixed, 120.0)
            imgui.table_setup_column("", imgui.TableColumnFlags_.width_fixed, 32.0)
            imgui.table_headers_row()

            to_delete: str | None = None
            for idx, d in enumerate(defs):
                val = self.manager.get_value(d.id, target_unit=self._display_unit)
                imgui.table_next_row()

                imgui.table_set_column_index(0)
                imgui.text(str(d.id))

                imgui.table_set_column_index(1)
                imgui.text(str(d.load_type))

                imgui.table_set_column_index(2)
                imgui.text(str(d.name))

                imgui.table_set_column_index(3)
                imgui.text(f"{val:.3f} {u_lbl}")

                imgui.table_set_column_index(4)
                if imgui.small_button(f"X##del_gq_{idx}"):
                    to_delete = d.id

            imgui.end_table()

            if to_delete is not None:
                self.manager.remove_definition(to_delete)
                self._status = f"'{to_delete}' silindi."

        if self._status:
            imgui.separator()
            self.status_line(self._status, "info")

    # ------------------------------------------------------------------
    def _add_definition(self, u_lbl: str) -> None:
        lid = self._new_id.strip()
        name = self._new_name.strip()
        try:
            self.manager.add_definition(
                LoadDefinition(
                    id=lid,
                    name=name,
                    load_type=self._new_type,
                    value=float(self._new_value),
                    unit=u_lbl,
                    source="user",
                )
            )
            self._status = f"'{lid}' eklendi."
            self._new_id = ""
            self._new_name = ""
            self._new_value = 0.0
        except Exception as exc:
            self._status = f"Hata: {exc}"