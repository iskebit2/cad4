# ui/panels/load_manager_panel.py
from __future__ import annotations

from copy import deepcopy
from typing import Any

from imgui_bundle import imgui
from tools.wind_scene_adapter import WindSceneAdapter
from core.units import UnitSystem
from app.settings.categories import Category
from domain.definition import (
    AutoSeismicTSC2018,
    ComboItem,
    LoadCase,
    LoadCombination,
    LoadManager,
    LoadPattern,
    StaticLoadAssignment,
)
from ui.base.panel_base import PanelBase
from ui.helpers.panel_actions import action_button, draw_apply_bar


_PATTERN_TYPES = ("Dead", "Live", "Snow", "Wind", "Quake", "Other")
_CASE_TYPES = ("LinStatic", "LinModal", "ResponseSpectrum")
_COMBO_TYPES = ("Linear Add", "Envelope", "SRSS")
_SOIL_CLASSES = ("ZA", "ZB", "ZC", "ZD", "ZE")
_SEISMIC_DIRS = ("X", "Y", "EX", "EY")


class LoadManagerPanel(PanelBase):
    panel_name = "load_manager"
    title = "Load Manager"
    category = Category.LOADS
    quick = True
    icon = "⇊"
    context = ("project",)
    width = 820
    height = 680
    pos_first_use = (360.0, 70.0)

    def __init__(self, app=None, **overrides):
        self.project: Any = None
        self._draft_patterns: dict[str, LoadPattern] = {}
        self._draft_cases: dict[str, LoadCase] = {}
        self._draft_combos: dict[str, LoadCombination] = {}
        self._draft_config: Any = None
        self._draft_loads: LoadManager = LoadManager()

        # Yeni Patern girişleri
        self._new_pat_name: str = ""
        self._new_pat_type_idx: int = 0
        self._new_pat_sw: float = 0.0

        # Yeni Yük Durumu girişleri
        self._new_case_name: str = ""
        self._new_case_type_idx: int = 0
        self._new_case_pat_idx: int = 0
        self._new_case_sf: float = 1.0
        self._case_add_pat_idx: dict[str, int] = {}
        self._case_add_sf: dict[str, float] = {}

        # Yeni Kombinasyon girişleri
        self._new_combo_name: str = ""
        self._new_combo_type_idx: int = 0
        self._new_combo_item_idx: int = 0
        self._new_combo_sf: float = 1.0
        self._combo_add_src_idx: dict[str, int] = {}
        self._combo_add_sf: dict[str, float] = {}

        # Yeni Otomatik Deprem girişleri
        self._new_eq_pat: str = "EQX"
        self._new_eq_dir_idx: int = 0
        self._new_eq_soil_idx: int = 2  # ZC
        self._new_eq_ss: float = 0.85
        self._new_eq_s1: float = 0.25
        self._new_eq_r: float = 8.0
        self._new_eq_d: float = 3.0
        self._new_eq_i: float = 1.0

        self._dirty_flag: bool = False
        self._status_text: str = ""
        super().__init__(app=app, **overrides)

    def open(self, **kwargs) -> None:
        super().open(**kwargs)
        self._refresh_draft()

    def _on_context_ready(self) -> None:
        self._refresh_draft()

    # ------------------------------------------------------------------
    # Proje & Draft Yönetimi
    # ------------------------------------------------------------------
    def _source_project(self) -> Any:
        if self.project is not None:
            return self.project
        if self.app is not None:
            ps = getattr(self.app, "project_service", None)
            if ps is not None and getattr(ps, "project", None) is not None:
                return ps.project
            return getattr(self.app, "current_project", None)
        return None

    def _refresh_draft(self) -> None:
        proj = self._source_project()
        self._original = proj
        if proj is None:
            self.draft = None
            self._draft_patterns = {}
            self._draft_cases = {}
            self._draft_combos = {}
            self._draft_config = None
            self._draft_loads = LoadManager()
            self._dirty = False
            self._dirty_flag = False
            return

        self._draft_patterns = deepcopy(getattr(proj, "load_patterns", {}) or {})
        self._draft_cases = deepcopy(getattr(proj, "load_cases", {}) or {})
        self._draft_combos = deepcopy(getattr(proj, "combinations", {}) or {})
        self._draft_config = deepcopy(getattr(proj, "config", None))

        raw_loads = getattr(proj, "loads", None)
        self._draft_loads = deepcopy(raw_loads) if isinstance(raw_loads, LoadManager) else LoadManager()
        legacy_eq = getattr(proj, "auto_seismics", None) or {}
        for k, v in legacy_eq.items():
            self._draft_loads.auto_seismic.setdefault(k, deepcopy(v))

        self.draft = {
            "load_patterns": self._draft_patterns,
            "load_cases": self._draft_cases,
            "combinations": self._draft_combos,
            "config": self._draft_config,
            "loads": self._draft_loads,
        }
        self._dirty = False
        self._dirty_flag = False

    def _mark_changed(self, msg: str = "") -> None:
        self._dirty_flag = True
        self._dirty = True
        if msg:
            self._status_text = msg

    def has_pending_changes(self) -> bool:
        return bool(self._dirty_flag or self._dirty)

    def on_apply_action(self) -> None:
        proj = self._source_project()
        if proj is None:
            return
        proj.load_patterns = deepcopy(self._draft_patterns)
        proj.load_cases = deepcopy(self._draft_cases)
        proj.combinations = deepcopy(self._draft_combos)
        if self._draft_config is not None:
            proj.config = deepcopy(self._draft_config)
        proj.loads = deepcopy(self._draft_loads)
        if hasattr(proj, "auto_seismics"):
            proj.auto_seismics = proj.loads.auto_seismic

        self._status_text = "Proje yük tanımları uygulandı."
        if self.app is not None:
            ui = getattr(self.app, "ui", None)
            if ui is not None and hasattr(ui, "on_project_changed"):
                ui.on_project_changed()
        self._refresh_draft()

    def on_reset_action(self) -> None:
        self._refresh_draft()
        self._status_text = "Değişiklikler geri alındı."

    # ------------------------------------------------------------------
    # Ana Çizim
    # ------------------------------------------------------------------
    def draw_content(self) -> None:
        draw_apply_bar(
            self.has_pending_changes(),
            self.on_apply_action,
            self.on_reset_action,
        )
        imgui.separator()
        proj = self._source_project()
        if proj is None:
            imgui.text_colored(imgui.ImVec4(0.95, 0.55, 0.4, 1.0), "Proje bağlı değil.")
            return

        if imgui.begin_tab_bar("##load_manager_tabs"):
            if imgui.begin_tab_item(f"Paternler ({len(self._draft_patterns)})##tab_pat")[0]:
                self._draw_patterns_tab()
                imgui.end_tab_item()

            if imgui.begin_tab_item(f"Yük Durumları ({len(self._draft_cases)})##tab_case")[0]:
                self._draw_cases_tab()
                imgui.end_tab_item()

            if imgui.begin_tab_item(f"Kombinasyonlar ({len(self._draft_combos)})##tab_combo")[0]:
                self._draw_combinations_tab()
                imgui.end_tab_item()

            eq_cnt = len(self._draft_loads.auto_seismic)
            if imgui.begin_tab_item(f"Deprem ({eq_cnt})##tab_eq")[0]:
                self._draw_seismic_tab()
                imgui.end_tab_item()

            if imgui.begin_tab_item("Rüzgar / Kar / Aktarım##tab_env")[0]:
                self._draw_wind_snow_tab()
                imgui.end_tab_item()

            imgui.end_tab_bar()

        if self._status_text:
            imgui.separator()
            self.status_line(self._status_text, "info")

    # ------------------------------------------------------------------
    # 1. SEKME: Yük Paternleri
    # ------------------------------------------------------------------
    def _draw_patterns_tab(self) -> None:
        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.scroll_y
        )
        if imgui.begin_table("##lm_pat_tbl", 4, flags, imgui.ImVec2(0, -42)):
            imgui.table_setup_column("Patern Adı", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("Tasarım Türü", imgui.TableColumnFlags_.width_fixed, 130)
            imgui.table_setup_column("Öz Ağırlık Çarpanı", imgui.TableColumnFlags_.width_fixed, 130)
            imgui.table_setup_column("Sil", imgui.TableColumnFlags_.width_fixed, 44)
            imgui.table_headers_row()

            for name in sorted(self._draft_patterns.keys()):
                pat = self._draft_patterns[name]
                imgui.table_next_row()

                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text(name)

                imgui.table_set_column_index(1)
                cur_type = str(getattr(pat, "design_type", "Dead"))
                cur_idx = _PATTERN_TYPES.index(cur_type) if cur_type in _PATTERN_TYPES else 0
                imgui.push_item_width(-1)
                ch_t, new_idx = imgui.combo(f"##pt_{name}", cur_idx, list(_PATTERN_TYPES))
                imgui.pop_item_width()
                if ch_t and _PATTERN_TYPES[new_idx] != cur_type:
                    pat.design_type = _PATTERN_TYPES[new_idx]
                    self._mark_changed()

                imgui.table_set_column_index(2)
                cur_sw = float(getattr(pat, "self_wt_mult", 0.0) or 0.0)
                imgui.push_item_width(-1)
                ch_sw, new_sw = imgui.input_float(f"##psw_{name}", cur_sw, step=0.1, format="%.2f")
                imgui.pop_item_width()
                if ch_sw and abs(new_sw - cur_sw) > 1e-9:
                    pat.self_wt_mult = float(new_sw)
                    self._mark_changed()

                imgui.table_set_column_index(3)
                if imgui.button(f"X##pdel_{name}", imgui.ImVec2(32, 0)):
                    del self._draft_patterns[name]
                    self._mark_changed(f"'{name}' taslaktan kaldırıldı.")
                    break

            imgui.end_table()

        imgui.separator()
        imgui.text("Yeni:")
        imgui.same_line()
        imgui.push_item_width(180)
        _, self._new_pat_name = imgui.input_text_with_hint("##new_pat_name", "Patern adı (örn. LIVE)", self._new_pat_name, 128)
        imgui.pop_item_width()

        imgui.same_line()
        imgui.push_item_width(110)
        _, self._new_pat_type_idx = imgui.combo("##new_pat_type", self._new_pat_type_idx, list(_PATTERN_TYPES))
        imgui.pop_item_width()

        imgui.same_line()
        imgui.text("SelfWt:")
        imgui.same_line()
        imgui.push_item_width(80)
        _, self._new_pat_sw = imgui.input_float("##new_pat_sw", self._new_pat_sw, step=0.1, format="%.2f")
        imgui.pop_item_width()

        clean = self._new_pat_name.strip()
        can_add = bool(clean) and clean not in self._draft_patterns
        imgui.same_line()
        if action_button("+ Ekle", width=80, enabled=can_add):
            ptype = _PATTERN_TYPES[self._new_pat_type_idx]
            self._draft_patterns[clean] = LoadPattern(
                name=clean,
                design_type=ptype,
                self_wt_mult=float(self._new_pat_sw),
            )
            self._new_pat_name = ""
            self._new_pat_sw = 0.0
            self._mark_changed(f"'{clean}' ({ptype}) eklendi.")

    # ------------------------------------------------------------------
    # 2. SEKME: Yük Durumları (Load Cases)
    # ------------------------------------------------------------------
    def _draw_cases_tab(self) -> None:
        pat_names = sorted(self._draft_patterns.keys())
        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.scroll_y
        )
        if imgui.begin_table("##lm_case_tbl", 4, flags, imgui.ImVec2(0, -42)):
            imgui.table_setup_column("Durum Adı", imgui.TableColumnFlags_.width_fixed, 150)
            imgui.table_setup_column("Analiz Türü", imgui.TableColumnFlags_.width_fixed, 130)
            imgui.table_setup_column("Atanan Yükler & Çarpanlar", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("Çalıştır / Sil", imgui.TableColumnFlags_.width_fixed, 115)
            imgui.table_headers_row()

            for cname in sorted(self._draft_cases.keys()):
                lc = self._draft_cases[cname]
                imgui.table_next_row()

                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text(cname)

                imgui.table_set_column_index(1)
                imgui.align_text_to_frame_padding()
                imgui.text_disabled(str(getattr(lc, "case_type", "LinStatic")))

                imgui.table_set_column_index(2)
                assigns = getattr(lc, "static_assignments", None)
                if isinstance(assigns, list):
                    for idx, sa in enumerate(assigns):
                        imgui.text(f"{sa.load_name}:")
                        imgui.same_line()
                        imgui.push_item_width(65)
                        ch_sf, new_sf = imgui.input_float(
                            f"##csf_{cname}_{idx}", float(sa.load_sf), step=0.0, format="%.2f"
                        )
                        imgui.pop_item_width()
                        if ch_sf and abs(new_sf - sa.load_sf) > 1e-9:
                            sa.load_sf = float(new_sf)
                            self._mark_changed()
                        imgui.same_line()
                        if imgui.small_button(f"-##cdel_sa_{cname}_{idx}"):
                            assigns.pop(idx)
                            self._mark_changed()
                            break

                    if pat_names:
                        p_idx = min(self._case_add_pat_idx.get(cname, 0), len(pat_names) - 1)
                        s_val = self._case_add_sf.get(cname, 1.0)
                        imgui.push_item_width(110)
                        _, p_idx = imgui.combo(f"##cadd_p_{cname}", p_idx, pat_names)
                        imgui.pop_item_width()
                        self._case_add_pat_idx[cname] = p_idx
                        imgui.same_line()
                        imgui.push_item_width(55)
                        _, s_val = imgui.input_float(f"##cadd_s_{cname}", s_val, step=0.0, format="%.2f")
                        imgui.pop_item_width()
                        self._case_add_sf[cname] = s_val
                        imgui.same_line()
                        if imgui.small_button(f"+##cadd_btn_{cname}"):
                            assigns.append(
                                StaticLoadAssignment(
                                    load_type="Load pattern",
                                    load_name=pat_names[p_idx],
                                    load_sf=float(s_val),
                                )
                            )
                            self._mark_changed()
                else:
                    imgui.text_disabled("Modal / Spektrum")

                imgui.table_set_column_index(3)
                run_val = bool(getattr(lc, "run_case", True))
                ch_r, new_r = imgui.checkbox(f"Run##crun_{cname}", run_val)
                if ch_r and new_r != run_val:
                    lc.run_case = new_r
                    self._mark_changed()
                imgui.same_line()
                if imgui.button(f"X##cdel_{cname}", imgui.ImVec2(32, 0)):
                    del self._draft_cases[cname]
                    self._mark_changed(f"'{cname}' yük durumu silindi.")
                    break

            imgui.end_table()

        imgui.separator()
        imgui.text("Yeni:")
        imgui.same_line()
        imgui.push_item_width(150)
        _, self._new_case_name = imgui.input_text_with_hint("##new_case_name", "Durum adı", self._new_case_name, 128)
        imgui.pop_item_width()

        imgui.same_line()
        imgui.push_item_width(130)
        _, self._new_case_type_idx = imgui.combo("##new_case_type", self._new_case_type_idx, list(_CASE_TYPES))
        imgui.pop_item_width()

        if pat_names:
            if self._new_case_pat_idx >= len(pat_names):
                self._new_case_pat_idx = 0
            imgui.same_line()
            imgui.push_item_width(110)
            _, self._new_case_pat_idx = imgui.combo("##new_case_pat", self._new_case_pat_idx, pat_names)
            imgui.pop_item_width()

            imgui.same_line()
            imgui.push_item_width(65)
            _, self._new_case_sf = imgui.input_float("##new_case_sf", self._new_case_sf, step=0.0, format="%.2f")
            imgui.pop_item_width()

        clean_case = self._new_case_name.strip()
        can_add_case = bool(clean_case) and clean_case not in self._draft_cases
        imgui.same_line()
        if action_button("+ Ekle", width=80, enabled=can_add_case):
            ctype = _CASE_TYPES[self._new_case_type_idx]
            assigns_new: list[StaticLoadAssignment] = []
            if pat_names and ctype == "LinStatic":
                assigns_new.append(
                    StaticLoadAssignment(
                        load_type="Load pattern",
                        load_name=pat_names[self._new_case_pat_idx],
                        load_sf=float(self._new_case_sf),
                    )
                )
            self._draft_cases[clean_case] = LoadCase(
                name=clean_case,
                case_type=ctype,
                design_type="Dead",
                run_case=True,
                static_assignments=assigns_new,
            )
            self._new_case_name = ""
            self._mark_changed(f"'{clean_case}' yük durumu eklendi.")

    # ------------------------------------------------------------------
    # 3. SEKME: Yük Kombinasyonları
    # ------------------------------------------------------------------
    def _draw_combinations_tab(self) -> None:
        source_names = sorted(set(self._draft_cases.keys()) | set(self._draft_patterns.keys()))
        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.scroll_y
        )
        if imgui.begin_table("##lm_combo_tbl", 4, flags, imgui.ImVec2(0, -42)):
            imgui.table_setup_column("Kombinasyon", imgui.TableColumnFlags_.width_fixed, 150)
            imgui.table_setup_column("Tip", imgui.TableColumnFlags_.width_fixed, 115)
            imgui.table_setup_column("Kalemler (Çarpan * Yük)", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("Sil", imgui.TableColumnFlags_.width_fixed, 44)
            imgui.table_headers_row()

            for cb_name in sorted(self._draft_combos.keys()):
                combo = self._draft_combos[cb_name]
                imgui.table_next_row()

                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text(cb_name)

                imgui.table_set_column_index(1)
                cur_ct = combo.combo_type if combo.combo_type in _COMBO_TYPES else _COMBO_TYPES[0]
                ct_idx = _COMBO_TYPES.index(cur_ct)
                imgui.push_item_width(-1)
                ch_ct, new_ct_idx = imgui.combo(f"##cbt_{cb_name}", ct_idx, list(_COMBO_TYPES))
                imgui.pop_item_width()
                if ch_ct:
                    combo.combo_type = _COMBO_TYPES[new_ct_idx]
                    self._mark_changed()

                imgui.table_set_column_index(2)
                for idx, it in enumerate(combo.items):
                    imgui.push_item_width(60)
                    ch_sf, new_sf = imgui.input_float(
                        f"##cbsf_{cb_name}_{idx}", float(it.scale_factor), step=0.0, format="%.2f"
                    )
                    imgui.pop_item_width()
                    if ch_sf and abs(new_sf - it.scale_factor) > 1e-9:
                        it.scale_factor = float(new_sf)
                        self._mark_changed()
                    imgui.same_line()
                    imgui.text(f"× {it.case_or_pattern_name}")
                    imgui.same_line()
                    if imgui.small_button(f"-##cbdel_it_{cb_name}_{idx}"):
                        combo.items.pop(idx)
                        self._mark_changed()
                        break

                if source_names:
                    s_idx = min(self._combo_add_src_idx.get(cb_name, 0), len(source_names) - 1)
                    sf_v = self._combo_add_sf.get(cb_name, 1.0)
                    imgui.push_item_width(110)
                    _, s_idx = imgui.combo(f"##cbadd_s_{cb_name}", s_idx, source_names)
                    imgui.pop_item_width()
                    self._combo_add_src_idx[cb_name] = s_idx
                    imgui.same_line()
                    imgui.push_item_width(55)
                    _, sf_v = imgui.input_float(f"##cbadd_f_{cb_name}", sf_v, step=0.0, format="%.2f")
                    imgui.pop_item_width()
                    self._combo_add_sf[cb_name] = sf_v
                    imgui.same_line()
                    if imgui.small_button(f"+##cbadd_b_{cb_name}"):
                        combo.items.append(
                            ComboItem(
                                case_or_pattern_name=source_names[s_idx],
                                scale_factor=float(sf_v),
                            )
                        )
                        self._mark_changed()

                imgui.table_set_column_index(3)
                if imgui.button(f"X##cbdel_{cb_name}", imgui.ImVec2(32, 0)):
                    del self._draft_combos[cb_name]
                    self._mark_changed(f"'{cb_name}' kombinasyonu silindi.")
                    break

            imgui.end_table()

        imgui.separator()
        imgui.text("Yeni:")
        imgui.same_line()
        imgui.push_item_width(150)
        _, self._new_combo_name = imgui.input_text_with_hint("##new_combo_name", "Kombinasyon adı", self._new_combo_name, 128)
        imgui.pop_item_width()

        imgui.same_line()
        imgui.push_item_width(115)
        _, self._new_combo_type_idx = imgui.combo("##new_combo_type", self._new_combo_type_idx, list(_COMBO_TYPES))
        imgui.pop_item_width()

        if source_names:
            if self._new_combo_item_idx >= len(source_names):
                self._new_combo_item_idx = 0
            imgui.same_line()
            imgui.push_item_width(115)
            _, self._new_combo_item_idx = imgui.combo("##new_combo_src", self._new_combo_item_idx, source_names)
            imgui.pop_item_width()

            imgui.same_line()
            imgui.push_item_width(65)
            _, self._new_combo_sf = imgui.input_float("##new_combo_sf", self._new_combo_sf, step=0.0, format="%.2f")
            imgui.pop_item_width()

        clean_combo = self._new_combo_name.strip()
        can_add_combo = bool(clean_combo) and clean_combo not in self._draft_combos
        imgui.same_line()
        if action_button("+ Ekle", width=80, enabled=can_add_combo):
            items_new: list[ComboItem] = []
            if source_names:
                items_new.append(
                    ComboItem(
                        case_or_pattern_name=source_names[self._new_combo_item_idx],
                        scale_factor=float(self._new_combo_sf),
                    )
                )
            self._draft_combos[clean_combo] = LoadCombination(
                name=clean_combo,
                combo_type=_COMBO_TYPES[self._new_combo_type_idx],
                items=items_new,
            )
            self._new_combo_name = ""
            self._mark_changed(f"'{clean_combo}' kombinasyonu eklendi.")

    # ------------------------------------------------------------------
    # 4. SEKME: Eşdeğer Deprem Yükleri (AutoSeismicTSC2018)
    # ------------------------------------------------------------------
    
    def _draw_seismic_tab(self) -> None:
        eq_map = self._draft_loads.auto_seismic

        # ------------------------------------------------------------------
        # 1. Mevcut deprem yükü tablosu — 5 satır yeter
        # ------------------------------------------------------------------
        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
        )
        if imgui.begin_table("##lm_eq_tbl", 9, flags, imgui.ImVec2(0, 0)):
            imgui.table_setup_column("Patern", imgui.TableColumnFlags_.width_fixed, 75)
            imgui.table_setup_column("Yön", imgui.TableColumnFlags_.width_fixed, 65)
            imgui.table_setup_column("Zemin", imgui.TableColumnFlags_.width_fixed, 65)
            imgui.table_setup_column("Ss", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("S1", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("R", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("D", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("I", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("Sil", imgui.TableColumnFlags_.width_fixed, 38)
            imgui.table_headers_row()

            for pat_name in sorted(eq_map.keys()):
                eq = eq_map[pat_name]
                imgui.table_next_row()

                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text(pat_name)

                imgui.table_set_column_index(1)
                cur_dir = eq.direction if eq.direction in _SEISMIC_DIRS else _SEISMIC_DIRS[0]
                d_idx = _SEISMIC_DIRS.index(cur_dir)
                imgui.push_item_width(-1)
                ch_d, nd_idx = imgui.combo(f"##eqd_{pat_name}", d_idx, list(_SEISMIC_DIRS))
                imgui.pop_item_width()
                if ch_d:
                    eq.direction = _SEISMIC_DIRS[nd_idx]
                    self._mark_changed()

                imgui.table_set_column_index(2)
                cur_sc = eq.site_class if eq.site_class in _SOIL_CLASSES else "ZC"
                sc_idx = _SOIL_CLASSES.index(cur_sc)
                imgui.push_item_width(-1)
                ch_sc, nsc_idx = imgui.combo(f"##eqsc_{pat_name}", sc_idx, list(_SOIL_CLASSES))
                imgui.pop_item_width()
                if ch_sc:
                    eq.site_class = _SOIL_CLASSES[nsc_idx]
                    self._mark_changed()

                for col_i, attr in ((3, "ss"), (4, "s1"), (5, "r_coeff"), (6, "d_coeff"), (7, "i_coeff")):
                    imgui.table_set_column_index(col_i)
                    val = float(getattr(eq, attr, 0.0) or 0.0)
                    imgui.push_item_width(-1)
                    ch_v, new_v = imgui.input_float(f"##eq_{pat_name}_{attr}", val, step=0.0, format="%.3f")
                    imgui.pop_item_width()
                    if ch_v and abs(new_v - val) > 1e-9:
                        setattr(eq, attr, float(new_v))
                        self._mark_changed()

                imgui.table_set_column_index(8)
                if imgui.button(f"X##eqdel_{pat_name}", imgui.ImVec2(28, 0)):
                    del eq_map[pat_name]
                    self._mark_changed(f"'{pat_name}' deprem yükü silindi.")
                    break

            imgui.end_table()

        # ------------------------------------------------------------------
        # 2. Yeni ekleme satırı (mevcut)
        # ------------------------------------------------------------------
        imgui.separator()
        imgui.text("Yeni:")
        imgui.same_line()
        imgui.push_item_width(80)
        _, self._new_eq_pat = imgui.input_text("##new_eq_pat", self._new_eq_pat, 32)
        imgui.pop_item_width()

        imgui.same_line()
        imgui.push_item_width(60)
        _, self._new_eq_dir_idx = imgui.combo("##new_eq_dir", self._new_eq_dir_idx, list(_SEISMIC_DIRS))
        imgui.pop_item_width()

        imgui.same_line()
        imgui.push_item_width(58)
        _, self._new_eq_soil_idx = imgui.combo("##new_eq_soil", self._new_eq_soil_idx, list(_SOIL_CLASSES))
        imgui.pop_item_width()

        imgui.same_line()
        imgui.text("Ss:")
        imgui.same_line()
        imgui.push_item_width(55)
        _, self._new_eq_ss = imgui.input_float("##new_eq_ss", self._new_eq_ss, step=0.0, format="%.2f")
        imgui.pop_item_width()

        imgui.same_line()
        imgui.text("S1:")
        imgui.same_line()
        imgui.push_item_width(55)
        _, self._new_eq_s1 = imgui.input_float("##new_eq_s1", self._new_eq_s1, step=0.0, format="%.2f")
        imgui.pop_item_width()

        imgui.same_line()
        imgui.text("R:")
        imgui.same_line()
        imgui.push_item_width(48)
        _, self._new_eq_r = imgui.input_float("##new_eq_r", self._new_eq_r, step=0.0, format="%.1f")
        imgui.pop_item_width()

        clean_eq = self._new_eq_pat.strip()
        can_add_eq = bool(clean_eq) and clean_eq not in eq_map
        imgui.same_line()
        if action_button("+ Ekle", width=75, enabled=can_add_eq):
            if clean_eq not in self._draft_patterns:
                self._draft_patterns[clean_eq] = LoadPattern(name=clean_eq, design_type="Quake", self_wt_mult=0.0)
            eq_map[clean_eq] = AutoSeismicTSC2018(
                load_pattern=clean_eq,
                direction=_SEISMIC_DIRS[self._new_eq_dir_idx],
                site_class=_SOIL_CLASSES[self._new_eq_soil_idx],
                ss=float(self._new_eq_ss),
                s1=float(self._new_eq_s1),
                r_coeff=float(self._new_eq_r),
                d_coeff=float(self._new_eq_d),
                i_coeff=float(self._new_eq_i),
            )
            self._mark_changed(f"'{clean_eq}' deprem yükü eklendi.")

        # ------------------------------------------------------------------
        # 3. HESAPLA butonu + kısa sonuç tablosu
        # ------------------------------------------------------------------
        if not eq_map:
            return

        imgui.separator()
        imgui.text_colored(
            imgui.ImVec4(0.75, 0.88, 1.0, 1.0),
            "Eşdeğer Deprem Yükü (TSC 2018)",
        )

        # Hesapla butonu
        if imgui.button("Hesapla", (120, 30)):
            proj = self._source_project()
            if proj is None:
                self._seismic_results = {}
            else:
                try:
                    from tools.seismic_equivalent import compute_all_seismic
                    self._seismic_results = compute_all_seismic(proj, n_live=0.3)
                except Exception as e:
                    self._seismic_results = {}
                    self._status_text = f"Deprem hesabı hatası: {e}"

        if not hasattr(self, "_seismic_results") or not self._seismic_results:
            imgui.text_disabled("Kütle için Hesapla'ya basın.")
            return

        flags = imgui.TableFlags_.borders | imgui.TableFlags_.sizing_stretch_prop

        for pat_name, result in sorted(self._seismic_results.items()):
            imgui.spacing()
            imgui.text_colored(
                imgui.ImVec4(0.9, 0.8, 0.5, 1.0),
                f"▸ {pat_name} ({result.direction})",
            )

            # Kısa tablo — 4 satır
            if imgui.begin_table(f"##seismic_short_{pat_name}", 4, flags):
                imgui.table_setup_column("Parametre", imgui.TableColumnFlags_.width_stretch)
                imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_fixed, 140)
                imgui.table_setup_column("Parametre", imgui.TableColumnFlags_.width_stretch)
                imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_fixed, 140)
                imgui.table_headers_row()

                rows = [
                    ("T1 (s)", f"{result.T1:.3f}"),
                    ("S_a(T1) (g)", f"{result.S_a_T1:.4f}"),
                    ("V_t (kN)", f"{result.V_t_kN:.2f}"),
                    ("V_t / W", f"{result.V_t_over_W:.4f}"),
                ]
                for i in range(0, len(rows), 2):
                    imgui.table_next_row()
                    for j in range(2):
                        if i + j < len(rows):
                            lbl, val = rows[i + j]
                            imgui.table_set_column_index(j * 2)
                            imgui.align_text_to_frame_padding()
                            imgui.text(lbl)
                            imgui.table_set_column_index(j * 2 + 1)
                            imgui.text(val)
                        else:
                            imgui.table_set_column_index(j * 2)
                            imgui.text("")
                            imgui.table_set_column_index(j * 2 + 1)
                            imgui.text("")
                imgui.end_table()

            # Kat kesme kuvvetleri
            if result.story_forces:
                if imgui.collapsing_header(f"Kat Kesme Kuvvetleri — {pat_name}"):
                    self._draw_story_forces_from_result(result)

            # Uyarılar
            if result.warnings:
                for w in result.warnings:
                    self.status_line(w, "warn")


    def _draw_story_forces_from_result(self, result) -> None:
        """SeismicResult.story_forces'ı tabloya yazar."""
        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.scroll_y
        )
        if imgui.begin_table(f"##story_forces_{result.load_pattern}", 5, flags, imgui.ImVec2(0, 160)):
            imgui.table_setup_column("Kat", imgui.TableColumnFlags_.width_fixed, 80)
            imgui.table_setup_column("H (m)", imgui.TableColumnFlags_.width_fixed, 80)
            imgui.table_setup_column("m_i (ton)", imgui.TableColumnFlags_.width_fixed, 90)
            imgui.table_setup_column("F_i (kN)", imgui.TableColumnFlags_.width_fixed, 100)
            imgui.table_setup_column("ΣV (kN)", imgui.TableColumnFlags_.width_fixed, 100)
            imgui.table_headers_row()

            for sf in result.story_forces:
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.text(sf.name)
                imgui.table_set_column_index(1)
                imgui.text(f"{sf.elevation_m:.2f}")
                imgui.table_set_column_index(2)
                imgui.text(f"{sf.mass_ton:.2f}")
                imgui.table_set_column_index(3)
                imgui.text(f"{sf.force_kN:.2f}")
                imgui.table_set_column_index(4)
                imgui.text(f"{sf.cumulative_kN:.2f}")

            imgui.end_table()
        
    # ============================================================================
    # Yardımcılar
    # ============================================================================

    def _site_class_params(self, site_class: str) -> tuple[float, float, float, float]:
        """TSC 2018 zemin sınıfı parametreleri. Returns (T_A, T_B, F_S, F_1)."""
        params = {
            "ZA": (0.03, 0.08, 0.8, 0.8),
            "ZB": (0.08, 0.20, 0.9, 0.9),
            "ZC": (0.15, 0.60, 1.0, 1.0),
            "ZD": (0.20, 1.20, 1.2, 1.2),
            "ZE": (0.30, 2.00, 1.4, 1.4),
        }
        return params.get(site_class, (0.15, 0.60, 1.0, 1.0))


    def _design_spectrum(self, T: float, T_A: float, T_B: float,
                        S_DS: float, S_D1: float, T_L: float = 6.0) -> float:
        """TSC 2018 tasarım spektrumu S_a(T) (g cinsinden)."""
        if T <= 0:
            return 0.4 * S_DS
        if T <= T_A:
            return (0.4 + 0.6 * T / T_A) * S_DS
        if T <= T_B:
            return S_DS
        if T <= T_L:
            return S_D1 / T
        return S_D1 * T_L / (T ** 2)

    # ------------------------------------------------------------------
    # 5. SEKME: Rüzgar, Kar & Alan Yükü Aktarımları
    # ------------------------------------------------------------------
    def _draw_wind_snow_tab(self) -> None:
        """Rüzgar / Kar / Aktarım sekmesi — zone tablosu + CPE + tasarım basıncı."""

        # ------------------------------------------------------------------
        # 1. Rüzgar / Kar config tablosu (mevcut)
        # ------------------------------------------------------------------
        if self._draft_config is not None:
            flags = imgui.TableFlags_.borders | imgui.TableFlags_.sizing_stretch_prop
            if imgui.begin_table("##lm_env_cfg_tbl", 4, flags):
                imgui.table_setup_column("Rüzgar Parametresi", imgui.TableColumnFlags_.width_stretch)
                imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_fixed, 110)
                imgui.table_setup_column("Kar Parametresi", imgui.TableColumnFlags_.width_stretch)
                imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_fixed, 110)
                imgui.table_headers_row()

                w = self._draft_config.wind
                s = self._draft_config.snow
                rows = [
                    ("Temel Rüzgar Hızı vb0 (m/s)", w, "vb0", "##w_vb0",
                    "Zemin Kar Yükü sk (kN/m²)", s, "sk", "##s_sk"),
                    ("Referans Yükseklik z0", w, "z0", "##w_z0",
                    "Maruziyet Katsayısı Ce", s, "exposure_coefficient", "##s_ce"),
                    ("Yükseklik z1", w, "z1", "##w_z1",
                    "Isıl Katsayı Ct", s, "thermal_coefficient", "##s_ct"),
                    ("Yükseklik z2", w, "z2", "##w_z2",
                    "Şekil Katsayısı μ", s, "shape_coefficient", "##s_mu"),
                ]
                for l_lbl, l_obj, l_attr, l_id, r_lbl, r_obj, r_attr, r_id in rows:
                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    imgui.align_text_to_frame_padding()
                    imgui.text(l_lbl)
                    imgui.table_set_column_index(1)
                    self._table_float(l_obj, l_attr, l_id)

                    imgui.table_set_column_index(2)
                    imgui.align_text_to_frame_padding()
                    imgui.text(r_lbl)
                    imgui.table_set_column_index(3)
                    self._table_float(r_obj, r_attr, r_id)

                imgui.end_table()

        imgui.spacing()
        imgui.separator()

        # ------------------------------------------------------------------
        # 2. Rüzgar Sonuçları — yön seçici + özet
        # ------------------------------------------------------------------
        lm = self._draft_loads
        imgui.text_colored(imgui.ImVec4(0.75, 0.88, 1.0, 1.0), "Rüzgar Sonuçları")

        if not lm.wind_results:
            imgui.text_disabled("Henüz rüzgar analizi yapılmamış.")
            imgui.text_disabled("Wind Zone Editor'den Calc ile analiz yapın.")
            return

        # Yön seçici
        dir_keys = sorted(lm.wind_results.keys())
        if not hasattr(self, "_wind_tab_dir_idx"):
            self._wind_tab_dir_idx = 0
        if self._wind_tab_dir_idx >= len(dir_keys):
            self._wind_tab_dir_idx = 0

        imgui.text("Yön:")
        imgui.same_line()
        imgui.push_item_width(100)
        _, self._wind_tab_dir_idx = imgui.combo(
            "##wind_tab_dir", self._wind_tab_dir_idx, dir_keys
        )
        imgui.pop_item_width()
        dir_key = dir_keys[self._wind_tab_dir_idx]

        res = lm.wind_results[dir_key]
        zones = lm.wind_zones.get(dir_key, [])

        # ------------------------------------------------------------------
        # 3. Engine özeti (q_p, q_b, z_ref, e)
        # ------------------------------------------------------------------
        imgui.spacing()
        flags = imgui.TableFlags_.borders | imgui.TableFlags_.sizing_stretch_prop
        if imgui.begin_table("##wind_summary_tbl", 4, flags):
            imgui.table_setup_column("Parametre", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_fixed, 130)
            imgui.table_setup_column("Parametre", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_fixed, 130)
            imgui.table_headers_row()

            summary_rows = [
                ("q_b (kN/m²)", f"{res.q_b:.4f}"),
                ("q_p (kN/m²)", f"{res.q_p:.4f}"),
                ("z_ref (m)", f"{res.z_ref:.3f}"),
                ("e (m)", f"{res.e:.3f}"),
            ]
            for i in range(0, len(summary_rows), 2):
                imgui.table_next_row()
                for j in range(2):
                    if i + j < len(summary_rows):
                        lbl, val = summary_rows[i + j]
                        imgui.table_set_column_index(j * 2)
                        imgui.align_text_to_frame_padding()
                        imgui.text(lbl)
                        imgui.table_set_column_index(j * 2 + 1)
                        imgui.text(val)
                    else:
                        imgui.table_set_column_index(j * 2)
                        imgui.text("")
                        imgui.table_set_column_index(j * 2 + 1)
                        imgui.text("")
            imgui.end_table()

        imgui.spacing()

        # ------------------------------------------------------------------
        # 4. Zone tablosu — CPE + tasarım basıncı
        # ------------------------------------------------------------------
        if not zones:
            imgui.text_disabled(f"'{dir_key}' için zone yok.")
            return

        imgui.text_colored(
            imgui.ImVec4(0.75, 0.88, 1.0, 1.0),
            f"Zone'lar ({len(zones)}) — {dir_key}",
        )

        # Tasarım basıncı için q_p
        q_p = float(res.q_p)

        # Proje biriminden m²'ye çevrim
        proj = self._source_project()
        to_m = 1.0
        if proj is not None:
            try:
                to_m = WindSceneAdapter._length_scale(
                    WindSceneAdapter._project_unit_system(proj),
                    WindSceneAdapter.WIND_UNIT_SYSTEM,
                )
            except Exception:
                to_m = 1.0

        # Zone tablosu — 9 kolon
        t_flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.scroll_y
        )
        if imgui.begin_table("##wind_zones_tbl", 9, t_flags, imgui.ImVec2(0, 260)):
            imgui.table_setup_column("Zone", imgui.TableColumnFlags_.width_fixed, 55)
            imgui.table_setup_column("Yüzey", imgui.TableColumnFlags_.width_fixed, 100)
            imgui.table_setup_column("Tablo", imgui.TableColumnFlags_.width_fixed, 80)
            imgui.table_setup_column("Eğim°", imgui.TableColumnFlags_.width_fixed, 55)
            imgui.table_setup_column("CPE10 min", imgui.TableColumnFlags_.width_fixed, 75)
            imgui.table_setup_column("CPE10 max", imgui.TableColumnFlags_.width_fixed, 75)
            imgui.table_setup_column("w10 min", imgui.TableColumnFlags_.width_fixed, 80)
            imgui.table_setup_column("w10 max", imgui.TableColumnFlags_.width_fixed, 80)
            imgui.table_setup_column("Alan m²", imgui.TableColumnFlags_.width_fixed, 70)
            imgui.table_headers_row()

            for idx, wz in enumerate(zones):
                imgui.table_next_row()

                # Zone label
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text(str(wz.label))

                # Yüzey
                imgui.table_set_column_index(1)
                imgui.align_text_to_frame_padding()
                imgui.text(str(wz.surface))

                # Tablo / yön
                imgui.table_set_column_index(2)
                imgui.align_text_to_frame_padding()
                imgui.text(f"{wz.table_type}/{wz.table_type_dir}")

                # Eğim
                imgui.table_set_column_index(3)
                imgui.align_text_to_frame_padding()
                imgui.text(f"{wz.pitch:.1f}")

                # CPE10 min/max
                cpe_min = float(wz.cpe10[0])
                cpe_max = float(wz.cpe10[1])
                imgui.table_set_column_index(4)
                imgui.align_text_to_frame_padding()
                imgui.text(f"{cpe_min:+.3f}")
                imgui.table_set_column_index(5)
                imgui.align_text_to_frame_padding()
                imgui.text(f"{cpe_max:+.3f}")

                # Tasarım basıncı w = q_p × cpe
                w_min = q_p * cpe_min
                w_max = q_p * cpe_max
                imgui.table_set_column_index(6)
                imgui.align_text_to_frame_padding()
                imgui.text(f"{w_min:+.3f}")
                imgui.table_set_column_index(7)
                imgui.align_text_to_frame_padding()
                imgui.text(f"{w_max:+.3f}")

                # Alan
                area_m2 = self._poly_area_3d(wz.coords) * (to_m ** 2)
                imgui.table_set_column_index(8)
                imgui.align_text_to_frame_padding()
                imgui.text(f"{area_m2:.2f}")

            imgui.end_table()

        imgui.spacing()

        # ------------------------------------------------------------------
        # 5. CPE1 özeti (opsiyonel — ayrı tablo)
        # ------------------------------------------------------------------
        if imgui.collapsing_header("CPE1 Değerleri (1 m²)"):
            if imgui.begin_table("##wind_zones_cpe1_tbl", 6, t_flags, imgui.ImVec2(0, 180)):
                imgui.table_setup_column("Zone", imgui.TableColumnFlags_.width_fixed, 55)
                imgui.table_setup_column("Yüzey", imgui.TableColumnFlags_.width_fixed, 100)
                imgui.table_setup_column("CPE1 min", imgui.TableColumnFlags_.width_fixed, 80)
                imgui.table_setup_column("CPE1 max", imgui.TableColumnFlags_.width_fixed, 80)
                imgui.table_setup_column("w1 min", imgui.TableColumnFlags_.width_fixed, 80)
                imgui.table_setup_column("w1 max", imgui.TableColumnFlags_.width_fixed, 80)
                imgui.table_headers_row()

                for wz in zones:
                    imgui.table_next_row()
                    cpe1_min = float(wz.cpe1[0])
                    cpe1_max = float(wz.cpe1[1])

                    imgui.table_set_column_index(0)
                    imgui.text(str(wz.label))
                    imgui.table_set_column_index(1)
                    imgui.text(str(wz.surface))
                    imgui.table_set_column_index(2)
                    imgui.text(f"{cpe1_min:+.3f}")
                    imgui.table_set_column_index(3)
                    imgui.text(f"{cpe1_max:+.3f}")
                    imgui.table_set_column_index(4)
                    imgui.text(f"{q_p * cpe1_min:+.3f}")
                    imgui.table_set_column_index(5)
                    imgui.text(f"{q_p * cpe1_max:+.3f}")

                imgui.end_table()

        imgui.spacing()
        imgui.separator()

        # ------------------------------------------------------------------
        # 6. Rüzgar spec'leri (wind_specs) — varsa
        # ------------------------------------------------------------------
        if lm.wind_specs:
            if imgui.collapsing_header(f"Rüzgar Tanımları ({len(lm.wind_specs)})"):
                if imgui.begin_table("##wind_specs_tbl", 6, t_flags, imgui.ImVec2(0, 120)):
                    imgui.table_setup_column("Polygon", imgui.TableColumnFlags_.width_fixed, 70)
                    imgui.table_setup_column("Yön", imgui.TableColumnFlags_.width_fixed, 60)
                    imgui.table_setup_column("q_p", imgui.TableColumnFlags_.width_fixed, 80)
                    imgui.table_setup_column("CPE türü", imgui.TableColumnFlags_.width_fixed, 80)
                    imgui.table_setup_column("CPE değerleri", imgui.TableColumnFlags_.width_stretch)
                    imgui.table_setup_column("Zone sayısı", imgui.TableColumnFlags_.width_fixed, 80)
                    imgui.table_headers_row()

                    for spec_key, spec in sorted(lm.wind_specs.items()):
                        imgui.table_next_row()
                        imgui.table_set_column_index(0)
                        imgui.text(f"#{getattr(spec, 'polygon_id', '-')}")
                        imgui.table_set_column_index(1)
                        imgui.text(str(getattr(spec, "direction_key", "-")))
                        imgui.table_set_column_index(2)
                        imgui.text(f"{float(getattr(spec, 'qp', 0.0)):.4f}")
                        imgui.table_set_column_index(3)
                        imgui.text(str(getattr(spec, "cpe_kind", "-")))
                        imgui.table_set_column_index(4)
                        cpe_vals = getattr(spec, "cpi_values", ())
                        imgui.text(", ".join(f"{v:+.2f}" for v in cpe_vals) if cpe_vals else "-")
                        imgui.table_set_column_index(5)
                        imgui.text(str(len(getattr(spec, "zones", []) or [])))
                    imgui.end_table()

        imgui.spacing()
        imgui.separator()

        # ------------------------------------------------------------------
        # 7. Kar yükleri ve aktarımlar (mevcut)
        # ------------------------------------------------------------------
        imgui.text_colored(imgui.ImVec4(0.75, 0.88, 1.0, 1.0), "Diğer Yük Kayıtları")
        imgui.bullet_text(f"Kar Yükü Kayıtları (snow_loads): {len(lm.snow_loads)} poligon")
        imgui.bullet_text(f"Alan Yükü Aktarımları (area_load_transfers): {len(lm.area_load_transfers)} kayıt")
        imgui.bullet_text(f"Çubuk Aktarım Kayıtları (area_frame_transfers): {len(lm.area_frame_transfers)} kayıt")

        if lm.area_load_transfers:
            imgui.spacing()
            if imgui.begin_table("##lm_alt_tbl", 5, t_flags, imgui.ImVec2(0, 150)):
                imgui.table_setup_column("Poligon", imgui.TableColumnFlags_.width_fixed, 75)
                imgui.table_setup_column("Patern", imgui.TableColumnFlags_.width_fixed, 90)
                imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_fixed, 90)
                imgui.table_setup_column("Dağılım", imgui.TableColumnFlags_.width_stretch)
                imgui.table_setup_column("Sil", imgui.TableColumnFlags_.width_fixed, 40)
                imgui.table_headers_row()

                for idx, tr in enumerate(lm.area_load_transfers):
                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    imgui.text(f"#{tr.polygon_id}")
                    imgui.table_set_column_index(1)
                    imgui.text(tr.load.pattern_name)
                    imgui.table_set_column_index(2)
                    imgui.text(f"{tr.load.value:.3f}")
                    imgui.table_set_column_index(3)
                    imgui.text(f"{tr.dist_type.value} -> {tr.transfer_target}")
                    imgui.table_set_column_index(4)
                    if imgui.small_button(f"X##trdel_{idx}"):
                        lm.area_load_transfers.pop(idx)
                        self._mark_changed("Alan yükü aktarım kaydı silindi.")
                        break

                imgui.end_table()

    def _table_float(self, obj: Any, attr: str, widget_id: str) -> None:
        val = float(getattr(obj, attr, 0.0) or 0.0)
        imgui.push_item_width(-1)
        changed, new_val = imgui.input_float(widget_id, val, step=0.0, format="%.3f")
        imgui.pop_item_width()
        if changed and abs(new_val - val) > 1e-9:
            setattr(obj, attr, float(new_val))
            self._mark_changed()

    def _poly_area_3d(self, coords) -> float:
        import numpy as np
        pts = np.asarray(coords, dtype=float)
        if len(pts) > 1 and np.allclose(pts[0], pts[-1]):
            pts = pts[:-1]
        if len(pts) < 3:
            return 0.0
        total = np.zeros(3, dtype=float)
        p0 = pts[0]
        for i in range(1, len(pts) - 1):
            total += np.cross(pts[i] - p0, pts[i + 1] - p0)
        return 0.5 * float(np.linalg.norm(total))

    def _site_class_params(self, site_class: str) -> tuple[float, float, float, float]:
        """
        TSC 2018 zemin sınıfı parametreleri.
        Returns (T_A, T_B, F_S, F_1).
        """
        # TSC 2018 Tablo 2.1, 2.2 (basitleştirilmiş)
        params = {
            "ZA": (0.03, 0.08, 0.8, 0.8),
            "ZB": (0.08, 0.20, 0.9, 0.9),
            "ZC": (0.15, 0.60, 1.0, 1.0),
            "ZD": (0.20, 1.20, 1.2, 1.2),
            "ZE": (0.30, 2.00, 1.4, 1.4),
        }
        return params.get(site_class, (0.15, 0.60, 1.0, 1.0))


    def _design_spectrum(self, T: float, T_A: float, T_B: float,
                        S_DS: float, S_D1: float, T_L: float = 6.0) -> float:
        """
        TSC 2018 tasarım spektrumu S_a(T) (g cinsinden).
        """
        if T <= 0:
            return 0.4 * S_DS
        if T <= T_A:
            return (0.4 + 0.6 * T / T_A) * S_DS
        if T <= T_B:
            return S_DS
        if T <= T_L:
            return S_D1 / T
        return S_D1 * T_L / (T ** 2)

    def _draw_seismic_story_forces(self, eq, V_t, H_m, total_mass_ton, T_A, T_B, S_DS, S_D1):
        """Kat kesme kuvvetlerini göster."""
        proj = self._source_project()
        mm = proj.math_model

        # Kat seviyeleri — z koordinatlarına göre grupla
        try:
            nodes = list(mm.nodes.values())
            z_vals = sorted(set(round(float(getattr(n, "z", 0.0)), 2) for n in nodes))
            # Proje birimi -> m
            to_m = 0.001  # mm varsayımı
            story_heights = [z * to_m for z in z_vals if z > 0]
        except Exception:
            return

        if len(story_heights) < 2:
            return

        # Kat kütleleri — eşit dağıtım (basit)
        n_stories = len(story_heights)
        m_per_story = total_mass_ton / n_stories

        # Kat kuvvetleri
        # F_i = (V_t - 0.1 V_t) * (m_i * H_i) / Σ(m_j * H_j)
        sum_mH = sum(m_per_story * h for h in story_heights)
        if sum_mH <= 0:
            return

        imgui.spacing()
        imgui.text_colored(
            imgui.ImVec4(0.9, 0.8, 0.5, 1.0),
            "Kat Kesme Kuvvetleri (yaklaşık)",
        )

        if imgui.begin_table(f"##story_forces_{eq.load_pattern}", 4, 
                            imgui.TableFlags_.borders | imgui.TableFlags_.sizing_stretch_prop):
            imgui.table_setup_column("Kat", imgui.TableColumnFlags_.width_fixed, 60)
            imgui.table_setup_column("H (m)", imgui.TableColumnFlags_.width_fixed, 80)
            imgui.table_setup_column("F_i (kN)", imgui.TableColumnFlags_.width_fixed, 100)
            imgui.table_setup_column("ΣV (kN)", imgui.TableColumnFlags_.width_fixed, 100)
            imgui.table_headers_row()

            cumulative = 0.0
            for i, h in enumerate(story_heights):
                F_i = (V_t - 0.1 * V_t) * (m_per_story * h) / sum_mH
                if i == len(story_heights) - 1:
                    F_i += 0.1 * V_t  # çatıya ek
                cumulative += F_i

                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.text(f"{i+1}")
                imgui.table_set_column_index(1)
                imgui.text(f"{h:.2f}")
                imgui.table_set_column_index(2)
                imgui.text(f"{F_i:.2f}")
                imgui.table_set_column_index(3)
                imgui.text(f"{cumulative:.2f}")

            imgui.end_table()
    
    def _compute_seismic_mass(self):
        """Deprem kütlesini hesaplar ve cache'ler."""
        proj = self._source_project()
        if proj is None:
            return None
        mm = proj.math_model
        try:
            from analysis.mass_assembly import build_mass
            asm = build_mass(mm, proj, n_live=0.3, validate=False)
            self._seismic_mass_cache = {
                "total_ton": asm.total_ton,
                "total_kg": asm.total_kg,
                "self_kg": asm.total_self_kg,
                "dead_kg": asm.total_dead_kg,
                "live_kg": asm.total_live_kg,
                "n_live": asm.n_live,
                "node_masses": asm.node_masses,
                "warnings": asm.warnings,
            }
            return self._seismic_mass_cache
        except Exception as e:
            self._seismic_mass_cache = {"error": str(e)}
            return self._seismic_mass_cache