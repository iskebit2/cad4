# ui/panels/sap2000_compare_panel.py
from __future__ import annotations

from pathlib import Path
from typing import Any

from imgui_bundle import imgui

from app.analysis.sap2000_exchange import (
    Sap2000ComparisonBundle,
    apply_sap2000_to_project,
    build_sap2000_comparison,
    restore_cad4_analysis_backup,
)
from app.settings.categories import Category
from tools.s2k.s2resultparser import S2ResultParser
from ui.base.panel_base import PanelBase


class Sap2000ComparePanel(PanelBase):
    panel_name = "sap2000_compare"
    title = "SAP2000 Sonuç Karşılaştırma & Exchange"
    category = Category.TOOLS
    menu_label = "SAP2000 Karşılaştırma"
    icon = "compare"
    uses_draft = False
    show_apply_bar = False
    width = 980
    height = 680
    pos_first_use = (240, 120)
    context = ("app",)

    def __init__(self, app=None, **overrides):
        self._parser: S2ResultParser | None = None
        self._source_path: str = ""
        self._bundle: Any | None = None
        self._frame_forces: dict[str, dict[int, Any]] | None = None
        self._comp: Sap2000ComparisonBundle | None = None
        self._selected_case: str = ""
        self._filter_text: str = ""
        self._only_mismatch: bool = False
        self._tol_pct: float = 1.0

        self._ex_modal: bool = True
        self._ex_static: bool = True
        self._ex_frames: bool = True
        self._status_msg: str = ""

        super().__init__(app=app, **overrides)

    def load_sap2000_file(
        self,
        file_path: str | Path,
        *,
        bundle: Any | None = None,
        frame_forces: dict[str, dict[int, Any]] | None = None,
    ) -> None:
        self._source_path = str(file_path)
        self._bundle = bundle
        self._frame_forces = frame_forces
        self._parser = S2ResultParser(self._source_path)
        self._selected_case = ""
        self._rebuild_comparison()
        self.visible = True

    def _project(self):
        return getattr(self.app, "current_project", None) if self.app else None

    def _rebuild_comparison(self) -> None:
        if self._parser is None:
            return
        self._comp = build_sap2000_comparison(
            self._parser,
            self._project(),
            self._bundle,
            self._frame_forces,
            selected_case=self._selected_case or None,
        )
        self._selected_case = self._comp.selected_case

    def draw_content(self) -> None:
        if self._parser is None or self._comp is None:
            imgui.text_colored(
                imgui.ImVec4(0.9, 0.75, 0.4, 1.0),
                "Henüz SAP2000 sonuç dosyası yüklenmedi. Analiz Yöneticisi üzerinden 'SAP2000 Import Result...' butonunu kullanın.",
            )
            return

        # Üst Bilgi & Yük Durumu Seçimi
        imgui.text_colored(
            imgui.ImVec4(0.75, 0.90, 1.0, 1.0),
            f"Dosya: {Path(self._source_path).name}  |  SAP2000 Birim: {self._parser.curr_units or 'Bilinmiyor'} -> CAD4 (N, mm, C)",
        )

        if self._comp.available_cases:
            imgui.push_item_width(240)
            cur_idx = (
                self._comp.available_cases.index(self._selected_case)
                if self._selected_case in self._comp.available_cases
                else 0
            )
            ch, idx = imgui.combo("OutputCase", cur_idx, self._comp.available_cases)
            if ch:
                self._selected_case = self._comp.available_cases[idx]
                self._rebuild_comparison()
            imgui.pop_item_width()
            imgui.same_line()

        imgui.push_item_width(180)
        _, self._filter_text = imgui.input_text("Ara (Etiket/Bileşen)", self._filter_text)
        imgui.pop_item_width()
        imgui.same_line()
        _, self._only_mismatch = imgui.checkbox("Sadece Fark > Tolerans", self._only_mismatch)
        imgui.same_line()
        imgui.push_item_width(80)
        _, self._tol_pct = imgui.input_float("Tol %", self._tol_pct, step=0.5, format="%.2f")
        self._tol_pct = max(0.0, self._tol_pct)
        imgui.pop_item_width()

        imgui.separator()

        # Exchange Bar (Veri Değiş-Tokuş)
        imgui.text_colored(imgui.ImVec4(0.95, 0.85, 0.50, 1.0), "Veri Değiş-Tokuşu (Exchange):")
        imgui.same_line()
        _, self._ex_modal = imgui.checkbox("Modal", self._ex_modal)
        imgui.same_line()
        _, self._ex_static = imgui.checkbox("Statik / Mesnet", self._ex_static)
        imgui.same_line()
        _, self._ex_frames = imgui.checkbox("Çubuk İç Kuvvetleri", self._ex_frames)
        imgui.same_line()
        if imgui.button("SAP2000 -> CAD4 Aktar (Exchange)"):
            self._run_exchange()
        imgui.same_line()
        if imgui.button("CAD4 Orijinale Dön"):
            self._restore_backup()

        if self._status_msg:
            imgui.text_colored(imgui.ImVec4(0.45, 1.0, 0.55, 1.0), self._status_msg)

        for w in self._comp.warnings:
            imgui.text_colored(imgui.ImVec4(1.0, 0.65, 0.35, 1.0), f"! {w}")

        imgui.separator()

        if imgui.begin_tab_bar("##sap_cmp_tabs"):
            if imgui.begin_tab_item("Özet Karşılaştırma")[0]:
                self._draw_summary_table(self._comp.summary_rows, "##sum_tbl")
                imgui.end_tab_item()
            if imgui.begin_tab_item(f"Modal ({len(self._comp.modal_rows)})")[0]:
                self._draw_summary_table(self._comp.modal_rows, "##mod_tbl")
                imgui.end_tab_item()
            if imgui.begin_tab_item(f"Düğüm Deplasmanları ({len(self._comp.joint_rows)})")[0]:
                self._draw_element_table(self._comp.joint_rows, "##jt_tbl", "Düğüm", "UID")
                imgui.end_tab_item()
            if imgui.begin_tab_item(f"Çubuk İç Kuvvetleri ({len(self._comp.frame_rows)})")[0]:
                self._draw_element_table(self._comp.frame_rows, "##fr_tbl", "Çubuk", "İstasyon")
                imgui.end_tab_item()
            imgui.end_tab_bar()

    def _run_exchange(self) -> None:
        proj = self._project()
        if proj is None or self._parser is None:
            self._status_msg = "Aktif proje bulunamadı."
            return
        stats = apply_sap2000_to_project(
            self._parser,
            proj,
            self._bundle,
            self._frame_forces,
            exchange_modal=self._ex_modal,
            exchange_static=self._ex_static,
            exchange_frames=self._ex_frames,
        )
        self._rebuild_comparison()
        self._status_msg = (
            f"✓ Exchange tamamlandı: {stats['modal_modes']} mod, "
            f"{stats['static_cases']} yük durumu, {stats['frame_records']} çubuk kaydı CAD4'e yazıldı."
        )

    def _restore_backup(self) -> None:
        ok = restore_cad4_analysis_backup(self._project(), self._bundle, self._frame_forces)
        if ok:
            self._rebuild_comparison()
            self._status_msg = "✓ CAD4 orijinal analiz sonuçları geri yüklendi."
        else:
            self._status_msg = "Geri yüklenecek CAD4 yedeği bulunamadı."

    def _passes_filter(self, text_a: str, text_b: str, rel_pct: float | None) -> bool:
        if self._only_mismatch and (rel_pct is None or rel_pct <= self._tol_pct):
            return False
        q = self._filter_text.strip().lower()
        if q and (q not in text_a.lower() and q not in text_b.lower()):
            return False
        return True

    def _diff_color(self, rel_pct: float | None) -> imgui.ImVec4:
        if rel_pct is None:
            return imgui.ImVec4(0.75, 0.75, 0.75, 1.0)
        if rel_pct <= self._tol_pct:
            return imgui.ImVec4(0.40, 1.00, 0.45, 1.0)
        if rel_pct <= self._tol_pct * 5.0:
            return imgui.ImVec4(1.00, 0.82, 0.35, 1.0)
        return imgui.ImVec4(1.00, 0.40, 0.40, 1.0)

    def _draw_summary_table(self, rows, table_id: str) -> None:
        cols = ["Kategori", "Metrik", "CAD4", "SAP2000", "Fark (Δ)", "Fark %", "Birim"]
        flags = imgui.TableFlags_.borders | imgui.TableFlags_.row_bg | imgui.TableFlags_.scroll_y
        if not imgui.begin_table(table_id, len(cols), flags):
            return
        for c in cols:
            imgui.table_setup_column(c)
        imgui.table_headers_row()
        for r in rows:
            if not self._passes_filter(r.category, r.metric, r.rel_pct):
                continue
            imgui.table_next_row()
            pct_str = f"{r.rel_pct:.2f}%" if r.rel_pct is not None else "-"
            vals = [
                r.category,
                r.metric,
                f"{r.cad4_val:+.4f}",
                f"{r.sap2000_val:+.4f}",
                f"{r.diff:+.4f}",
                pct_str,
                r.unit,
            ]
            for j, v in enumerate(vals):
                imgui.table_set_column_index(j)
                if j in (4, 5):
                    imgui.text_colored(self._diff_color(r.rel_pct), v)
                else:
                    imgui.text(v)
        imgui.end_table()

    def _draw_element_table(self, rows, table_id: str, id_header: str, sub_header: str) -> None:
        cols = [id_header, sub_header, "Bileşen", "CAD4", "SAP2000", "Fark (Δ)", "Fark %", "Birim"]
        flags = imgui.TableFlags_.borders | imgui.TableFlags_.row_bg | imgui.TableFlags_.scroll_y
        if not imgui.begin_table(table_id, len(cols), flags):
            return
        for c in cols:
            imgui.table_setup_column(c)
        imgui.table_headers_row()
        for r in rows[:2000]:
            if not self._passes_filter(r.label, r.component, r.rel_pct):
                continue
            imgui.table_next_row()
            pct_str = f"{r.rel_pct:.2f}%" if r.rel_pct is not None else "-"
            vals = [
                r.label,
                r.sub_id,
                r.component,
                f"{r.cad4_val:+.4f}",
                f"{r.sap2000_val:+.4f}",
                f"{r.diff:+.4f}",
                pct_str,
                r.unit,
            ]
            for j, v in enumerate(vals):
                imgui.table_set_column_index(j)
                if j in (5, 6):
                    imgui.text_colored(self._diff_color(r.rel_pct), v)
                else:
                    imgui.text(v)
        imgui.end_table()