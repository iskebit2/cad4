# ui/panels/analysis/tabs/forces_tab.py
from __future__ import annotations

import numpy as np
from imgui_bundle import imgui

from analysis.state import AnalysisState


class ForcesTab:
    title = "İç Kuvvetler"
    default_open = False

    def __init__(self, state: AnalysisState) -> None:
        self.state = state

    def is_available(self) -> bool:
        return bool(self.state.frame_forces)

    def draw(self) -> None:
        state = self.state
        if not state.frame_forces:
            imgui.text("İç kuvvet verisi yok")
            return

        cases = state.force_cases
        if state.selected_force_case not in cases:
            state.selected_force_case = cases[0]
            state.selected_frame_idx = 0

        imgui.push_item_width(260)
        cur = cases.index(state.selected_force_case)
        ch, idx = imgui.combo("Yük Durumu##force_case", cur, cases)
        if ch:
            state.selected_force_case = cases[idx]
            state.selected_frame_idx = 0
        imgui.pop_item_width()

        case_map = state.frame_forces[state.selected_force_case]
        if not case_map:
            imgui.text("Bu yük durumu için eleman kuvveti bulunamadı")
            return

        frame_items = list(case_map.values())
        frame_labels = [
            f"{ff.label} (id={ff.frame_id}, L={ff.length:.0f} mm)"
            for ff in frame_items
        ]
        if state.selected_frame_idx >= len(frame_items):
            state.selected_frame_idx = 0

        imgui.push_item_width(340)
        ch, idx = imgui.combo("Çubuk Eleman", state.selected_frame_idx, frame_labels)
        if ch:
            state.selected_frame_idx = idx
        imgui.pop_item_width()

        ff = frame_items[state.selected_frame_idx]

        imgui.spacing()
        imgui.text_colored(imgui.ImVec4(0.85, 0.85, 0.55, 1.0), f"L={ff.length:.2f} mm")
        for label, arr in (("end_i", getattr(ff, "end_i", [])),
                           ("end_j", getattr(ff, "end_j", []))):
            a = np.asarray(arr, dtype=float)
            if a.size >= 6:
                imgui.text(
                    f"{label} (lokal): "
                    f"N={a[0]:+.2f} V2={a[1]:+.2f} V3={a[2]:+.2f} | "
                    f"T={a[3]:+.1f} M2={a[4]:+.1f} M3={a[5]:+.1f}"
                )

        if not ff.stations:
            imgui.text("İstasyon verisi yok")
            return

        xs = np.array([s.x for s in ff.stations], dtype=float)
        m3s = np.array([s.M3 for s in ff.stations], dtype=float)
        v2s = np.array([s.V2 for s in ff.stations], dtype=float)

        imgui.spacing()
        imgui.text_colored(
            imgui.ImVec4(0.85, 0.85, 0.55, 1.0),
            f"M3 min/max: {float(np.min(m3s)):.1f} / {float(np.max(m3s)):.1f} N·mm | "
            f"V2 min/max: {float(np.min(v2s)):.2f} / {float(np.max(v2s)):.2f} N",
        )

        self._draw_moment_diagram(xs, m3s, ff.length)
        self._draw_stations_table(ff)

    def _draw_moment_diagram(self, xs, values, length):
        if xs.size < 2 or length <= 0.0 or xs.size != values.size:
            return
        avail_w = max(240.0, imgui.get_content_region_avail().x)
        canvas_h = 130.0
        p0 = imgui.get_cursor_screen_pos()
        p1 = imgui.ImVec2(p0.x + avail_w, p0.y + canvas_h)
        draw_list = imgui.get_window_draw_list()
        draw_list.add_rect_filled(p0, p1, imgui.get_color_u32(imgui.ImVec4(0.10, 0.12, 0.16, 1.0)))
        draw_list.add_rect(p0, p1, imgui.get_color_u32(imgui.ImVec4(0.30, 0.35, 0.42, 1.0)))

        pad_x = 18.0; pad_y = 18.0
        mid_y = p0.y + canvas_h * 0.5
        plot_w = avail_w - 2.0 * pad_x
        max_abs = float(np.max(np.abs(values)))

        axis_col = imgui.get_color_u32(imgui.ImVec4(0.65, 0.65, 0.70, 0.9))
        line_col = imgui.get_color_u32(imgui.ImVec4(0.25, 0.85, 0.55, 1.0))
        fill_col = imgui.get_color_u32(imgui.ImVec4(0.25, 0.85, 0.55, 0.22))

        draw_list.add_line(
            imgui.ImVec2(p0.x + pad_x, mid_y),
            imgui.ImVec2(p0.x + pad_x + plot_w, mid_y),
            axis_col, 1.5,
        )

        if max_abs > 1e-12:
            scale_y = (canvas_h * 0.5 - pad_y) / max_abs
            pts = []
            for x_val, m_val in zip(xs, values):
                sx = p0.x + pad_x + (float(x_val) / length) * plot_w
                sy = mid_y + float(m_val) * scale_y
                pts.append(imgui.ImVec2(sx, sy))
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                a0 = imgui.ImVec2(a.x, mid_y)
                b0 = imgui.ImVec2(b.x, mid_y)
                draw_list.add_quad_filled(a0, a, b, b0, fill_col)
                draw_list.add_line(a, b, line_col, 2.0)

        imgui.dummy(imgui.ImVec2(avail_w, canvas_h + 4.0))

    @staticmethod
    def _draw_stations_table(ff):
        cols = ["x/L", "x (mm)", "N (N)", "V2 (N)", "V3 (N)", "T (N·mm)", "M2 (N·mm)", "M3 (N·mm)"]
        if not imgui.begin_table(
            "##station_forces", len(cols),
            imgui.TableFlags_.borders | imgui.TableFlags_.row_bg,
        ):
            return
        for h in cols:
            imgui.table_setup_column(h)
        imgui.table_headers_row()
        for st in ff.stations:
            imgui.table_next_row()
            vals = [
                f"{st.ratio:.3f}", f"{st.x:.1f}",
                f"{st.N:+.2f}", f"{st.V2:+.2f}", f"{st.V3:+.2f}",
                f"{st.T:+.1f}", f"{st.M2:+.1f}", f"{st.M3:+.1f}",
            ]
            for j, v in enumerate(vals):
                imgui.table_set_column_index(j)
                imgui.text(v)
        imgui.end_table()