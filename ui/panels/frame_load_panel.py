# ui/panels/frame_load_panel.py

from copy import deepcopy
import json
import math
from collections.abc import Callable
from pathlib import Path

from imgui_bundle import imgui

from data.enums import SAP_DIR_LABELS
from domain.definition import FrameDistributedLoad, LoadSegment
from domain.element import Frame
from loads.wall_load_engine import WallLoadEngine
from ui.base.panel_base import PanelBase
from app.settings.categories import Category
import app.commands as cmd


class _DrawListAdapter:
    def __init__(self, draw_list):
        self._draw_list = draw_list

    def add_rect_filled(self, x1, y1, x2, y2, color):
        self._draw_list.add_rect_filled(
            imgui.ImVec2(x1, y1), imgui.ImVec2(x2, y2), color
        )

    def add_rect(self, x1, y1, x2, y2, color, rounding=0.0, flags=0, thickness=1.0):
        self._draw_list.add_rect(
            imgui.ImVec2(x1, y1), imgui.ImVec2(x2, y2), color,
            rounding, thickness, flags,
        )

    def add_line(self, x1, y1, x2, y2, color, thickness=1.0):
        self._draw_list.add_line(
            imgui.ImVec2(x1, y1), imgui.ImVec2(x2, y2), color, thickness
        )

    def add_quad_filled(self, x1, y1, x2, y2, x3, y3, x4, y4, color):
        self._draw_list.add_quad_filled(
            imgui.ImVec2(x1, y1), imgui.ImVec2(x2, y2),
            imgui.ImVec2(x3, y3), imgui.ImVec2(x4, y4), color,
        )

    def add_circle_filled(self, x, y, radius, color):
        self._draw_list.add_circle_filled(imgui.ImVec2(x, y), radius, color)

    def add_circle(self, x, y, radius, color, num_segments=0, thickness=1.0):
        self._draw_list.add_circle(
            imgui.ImVec2(x, y), radius, color, num_segments, thickness
        )

    def add_text(self, x, y, color, text):
        self._draw_list.add_text(imgui.ImVec2(x, y), color, text)


def _color_u32(r, g, b, a=1.0):
    return imgui.get_color_u32(imgui.ImVec4(r, g, b, a))


class FrameLoadPanel(PanelBase):
    __abstract__ = False
    panel_name = "frame_load"
    title = "Frame Load"
    category = Category.LOADS
    quick = False
    context = ("selection_frames", "patterns", "math_model")

    width = 900
    height = 780
    pos_first_use = (80.0, 60.0)
    CANVAS_WIDTH = 620
    CANVAS_HEIGHT = 300
    CANVAS_PADDING = 55
    POINT_RADIUS = 5.0
    HIT_RADIUS = 11.0
    SEGMENT_COLORS = [
        (1.00, 0.45, 0.20),
        (0.30, 0.80, 0.45),
        (0.40, 0.65, 1.00),
        (1.00, 0.80, 0.20),
        (0.85, 0.40, 0.85),
        (0.30, 0.85, 0.85),
        (0.95, 0.55, 0.65),
    ]

    def __init__(self, app=None, **overrides):
        super().__init__(app=app, **overrides)
        self.pattern_name = "DEAD"
        self.coord_sys = "Local"
        self.load_dir = "7"
        self.mode = "REPLACE"
        self.is_relative = True
        self.active_set: FrameDistributedLoad = FrameDistributedLoad()
        self.target_frames: list[Frame] = []
        self.selected_segment_idx: int | None = None
        self.hovered_segment_idx: int | None = None
        self.dragging: tuple | None = None
        self.max_q = 10.0
        self.min_q = 0.0
        self.available_patterns = ["DEAD", "LIVE", "WIND", "SNOW", "EQ"]
        self._canvas_origin = (0.0, 0.0)
        self._canvas_size = (0.0, 0.0)

        # Hazır Kiriş / Duvar Senaryoları durumu
        self._beam_presets: list[dict] = self._load_beam_presets()
        self._selected_preset_idx: int = 0
        self._preset_wall_h: float = 2.80
        self._preset_beam_d: float = 0.40
        self._preset_layers: list[dict] = []
        self._preset_apply_mode: str = "REPLACE"  # "REPLACE" | "ADD_TO_CURRENT"
        self._preset_error: str = ""
        if self._beam_presets:
            self._select_preset(0)

    def open(self, target=None, **kw) -> None:
        super().open(**kw)
        if target is not None:
            raw = target if isinstance(target, (list, tuple, set)) else [target]
            frames: list[Frame] = []
            for item in raw:
                if isinstance(item, Frame):
                    frames.append(item)
                elif isinstance(getattr(item, "structural_elem", None), Frame):
                    frames.append(item.structural_elem)
            if frames:
                self.set_target_frames(frames)

    # ------------------------------------------------------------------
    # PUBLIC
    # ------------------------------------------------------------------
    def _on_context_ready(self) -> None:
        frames = getattr(self, "selection_frames", None) or []
        patterns = getattr(self, "patterns", None) or []
        if patterns:
            self.available_patterns = patterns
            if self.pattern_name not in patterns:
                self.pattern_name = patterns[0]
        self.set_target_frames(list(frames))
            
    def close(self) -> None:
        self.dragging = None
        super().close()

    def set_target_frames(self, frames: list[Frame]):
        self.target_frames = frames
        self._load_from_target()

    def _load_from_target(self):
        """Hedef frame'lerin ilkinden mevcut yükü yükle."""
        if not self.target_frames:
            self.active_set = self._new_empty_set()
            self._ensure_default_segments()
            return

        first = self.target_frames[0]
        sets = getattr(first, "dist_load_sets", {}) or {}

        candidate_keys = [k for k in sets.keys()
                  if isinstance(k, tuple) and len(k) >= 4 and k[0] == self.pattern_name]
        target_key = None
        for k in candidate_keys:
            if k[1] == self.load_dir and k[2] == self.coord_sys and k[3] == "Force":
                target_key = k
                break
        if target_key is None and candidate_keys:
            target_key = candidate_keys[0]

        if target_key is not None:
            raw = sets[target_key]
            self.active_set = self._ensure_set_type(raw)
            self.coord_sys = self.active_set.coord_sys
            self.load_dir = self.active_set.load_dir
            self.mode = self.active_set.mode
        else:
            # Fallback: SAP satırlarından grupla
            existing = [dl for dl in getattr(first, "dist_loads", [])
                        if dl.pattern_name == self.pattern_name]
            if existing:
                # Aynı key grubunu al (load_dir'a göre filtre)
                same = [dl for dl in existing if str(dl.load_dir) == str(self.load_dir)]
                pool = same or existing
                groups = FrameDistributedLoad.group_sap_loads(pool)
                target_key2 = next(iter(groups)) if groups else None
                if target_key2 is not None:
                    self.active_set = groups[target_key2]
                    self.coord_sys = self.active_set.coord_sys
                    self.load_dir = self.active_set.load_dir
                    self.mode = self.active_set.mode
                else:
                    self.active_set = self._new_empty_set()
                    self._ensure_default_segments()
            else:
                self.active_set = self._new_empty_set()
                self._ensure_default_segments()

        self._update_q_range()

    def _ensure_set_type(self, raw):
        if isinstance(raw, FrameDistributedLoad):
            s = raw
        elif isinstance(raw, dict):
            s = FrameDistributedLoad(
                pattern_name=raw.get("pattern_name", self.pattern_name),
                coord_sys=raw.get("coord_sys", "Local"),
                load_dir=raw.get("load_dir", "2"),
                mode=raw.get("mode", "REPLACE"),
                is_relative=raw.get("is_relative", True),
            )
            raw_segs = raw.get("segments", [])
            s.segments = [self._coerce_segment(seg) for seg in raw_segs]
            return s
        else:
            return self._new_empty_set()

        # FrameDistributedLoad için de normalize et
        if s.segments:
            s.segments = [self._coerce_segment(seg) for seg in s.segments]
        return s

    @staticmethod
    def _coerce_segment(seg):
        if isinstance(seg, LoadSegment):
            return seg
        if isinstance(seg, dict):
            return LoadSegment(
                x1=float(seg.get("x1", 0.0)),
                x2=float(seg.get("x2", 1.0)),
                q1=float(seg.get("q1", 0.0)),
                q2=float(seg.get("q2", 0.0)),
            )
        return LoadSegment(0.0, 1.0, 0.0, 0.0)

    def _new_empty_set(self):
        return FrameDistributedLoad(
            pattern_name=self.pattern_name,
            coord_sys=self.coord_sys,
            load_dir=self.load_dir,
            mode=self.mode,
            force_or_moment="Force",
            is_relative=self.is_relative,
        )

    def _ensure_default_segments(self):
        if not self.active_set.segments:
            self.active_set.add_segment(0.0, 1.0, 0.0, 0.0)

    # ------------------------------------------------------------------
    # DRAW
    # ------------------------------------------------------------------
    def draw_content(self) -> None:
        self._draw_header()
        imgui.separator()
        self._draw_load_settings()
        imgui.separator()
        self._draw_canvas()
        imgui.separator()
        self._draw_segment_table()
        imgui.separator()
        self._draw_actions()

    # ------------------------------------------------------------------
    def _draw_header(self):
        
        imgui.text_colored(imgui.ImVec4(0.7, 0.8, 0.9, 1.0), "Hedef Frame'ler:")
        if not self.target_frames:
            imgui.same_line()
            imgui.text_colored(imgui.ImVec4(1.0, 0.5, 0.3, 1.0), '(Seçili frame yok — sahne üzerinden seçin)')

        else:
            labels = [getattr(f, "label", None) or f"F_{f.unique_id}"
                      for f in self.target_frames[:6]]
            text = ", ".join(labels)
            if len(self.target_frames) > 6:
                text += f" ... (+{len(self.target_frames) - 6})"
            imgui.same_line()
            imgui.text_colored(imgui.ImVec4(0.5, 0.9, 0.5, 1.0), f'{len(self.target_frames)} adet: {text}')


    # ------------------------------------------------------------------
    def _draw_load_settings(self):
        """2 satır halinde kompakt ayarlar."""
        # --- Satır 1: Pattern | CoordSys ---
        imgui.text("Pattern:")
        imgui.same_line(80)
        imgui.push_item_width(140)
        if imgui.begin_combo("##pattern", self.pattern_name):
            for pat in self.available_patterns:
                sel = (pat == self.pattern_name)
                if imgui.selectable(pat, sel)[0]:
                    # Kullanıcı değişiklikleri varsa uyar
                    self.pattern_name = pat
                    self.active_set.pattern_name = pat
                    self._load_from_target()
                if sel:
                    imgui.set_item_default_focus()
            imgui.end_combo()
        imgui.pop_item_width()

        imgui.same_line(240)
        imgui.text("CoordSys:")
        imgui.same_line(310)
        imgui.push_item_width(110)
        coord_opts = ["Local", "Global"]
        cidx = coord_opts.index(self.coord_sys) if self.coord_sys in coord_opts else 0
        ch, nidx = imgui.combo("##coord", cidx, coord_opts)
        if ch:
            self.coord_sys = coord_opts[nidx]
            self.active_set.coord_sys = self.coord_sys
        imgui.pop_item_width()

        imgui.same_line(440)
        imgui.text("Mode:")
        imgui.same_line(490)
        imgui.push_item_width(120)
        mode_opts = ["REPLACE", "ADD"]
        midx = mode_opts.index(self.mode) if self.mode in mode_opts else 0
        ch, nidx = imgui.combo("##mode", midx, mode_opts)
        if ch:
            self.mode = mode_opts[nidx]
            self.active_set.mode = self.mode
        imgui.pop_item_width()

        # --- Satır 2: Direction | DistType ---
        imgui.text("Dir:")
        imgui.same_line(80)
        imgui.push_item_width(240)
        dir_keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]
        dir_labels = [SAP_DIR_LABELS[k] for k in dir_keys]
        didx = dir_keys.index(self.load_dir) if self.load_dir in dir_keys else 6
        ch, nidx = imgui.combo("##dir", didx, dir_labels)
        if ch:
            self.load_dir = dir_keys[nidx]
            self.active_set.load_dir = self.load_dir
            if self.coord_sys == "Local" and self.load_dir in ("4", "5", "6", "7"):
                imgui.open_popup("coord_warn")
        imgui.pop_item_width()

        imgui.same_line(340)
        imgui.text("DistType:")
        imgui.same_line(415)
        imgui.push_item_width(150)
        rel_opts = ["Relative", "Absolute"]
        ridx = 0 if self.is_relative else 1
        ch, nidx = imgui.combo("##disttype", ridx, rel_opts)
        if ch:
            self.is_relative = (nidx == 0)

        imgui.same_line(585)
        imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(0.20, 0.48, 0.34, 1.0))
        if imgui.button("Hazır Kiriş Yükleri...##btn_beam_presets", imgui.ImVec2(175, 0)):
            if not self._beam_presets:
                self._beam_presets = self._load_beam_presets()
                if self._beam_presets:
                    self._select_preset(0)
            imgui.open_popup("modal_beam_presets")
        imgui.pop_style_color()

        self._draw_beam_preset_popup()
        imgui.pop_item_width()

    # ------------------------------------------------------------------
    # CANVAS
    # ------------------------------------------------------------------
    def _draw_canvas(self):
        imgui.text_colored(imgui.ImVec4(0.8, 0.8, 0.6, 1.0), 'Segment Diyagramı:')
        imgui.same_line()
        imgui.text_colored(imgui.ImVec4(0.55, 0.55, 0.6, 1.0), '(sol tık sürükle: tutamaç | Ctrl+tık: böl | sağ tık: sil)')


        avail = imgui.get_content_region_avail().x
        canvas_w = max(self.CANVAS_WIDTH, avail - 10)

        cpos = imgui.get_cursor_screen_pos()
        imgui.invisible_button(
            "##canvas", imgui.ImVec2(canvas_w, self.CANVAS_HEIGHT)
        )
        cend = imgui.get_item_rect_max()

        dl = _DrawListAdapter(imgui.get_window_draw_list())
        dl.add_rect_filled(
            cpos.x, cpos.y, cend.x, cend.y,
            _color_u32(0.09, 0.11, 0.15),
        )
        dl.add_rect(
            cpos.x, cpos.y, cend.x, cend.y,
            _color_u32(0.28, 0.32, 0.38), thickness=1.5,
        )

        ox = cpos.x + self.CANVAS_PADDING
        oy = cpos.y + self.CANVAS_PADDING
        cw = canvas_w - 2 * self.CANVAS_PADDING
        ch = self.CANVAS_HEIGHT - 2 * self.CANVAS_PADDING
        beam_y = oy + ch

        self._canvas_origin = (ox, oy)
        self._canvas_size = (cw, ch)

        self._draw_grid(dl, ox, oy, cw, ch)
        dl.add_line(
            ox, beam_y, ox + cw, beam_y,
            _color_u32(0.95, 0.95, 0.95), 3.0,
        )

        self._draw_segments(dl, ox, oy, cw, ch, beam_y)
        self._draw_axis_labels(dl, ox, oy, cw, ch)
        self._handle_canvas_input(ox, oy, cw, ch, beam_y, cpos, cend)

    def _draw_grid(self, dl, ox, oy, cw, ch):
        gc = _color_u32(0.20, 0.22, 0.28)
        for i in range(5):
            x = ox + cw * (i / 4.0)
            dl.add_line(x, oy, x, oy + ch, gc, 1.0)
        for i in range(5):
            y = oy + ch * (i / 4.0)
            dl.add_line(ox, y, ox + cw, y, gc, 1.0)

    def _q_to_y(self, q, oy, ch, beam_y):
        q_range = max(self.max_q - self.min_q, 1e-6)
        norm = (q - self.min_q) / q_range
        norm = max(0.0, min(1.0, norm))
        return beam_y - ch * norm

    def _draw_segments(self, dl, ox, oy, cw, ch, beam_y):
        for i, seg in enumerate(self.active_set.segments):
            base = self.SEGMENT_COLORS[i % len(self.SEGMENT_COLORS)]
            is_hov = (i == self.hovered_segment_idx)
            is_sel = (i == self.selected_segment_idx)
            alpha = 0.35 if (is_hov or is_sel) else 0.20

            x1 = ox + cw * seg.x1
            x2 = ox + cw * seg.x2
            y1 = self._q_to_y(seg.q1, oy, ch, beam_y)
            y2 = self._q_to_y(seg.q2, oy, ch, beam_y)

            fill = _color_u32(base[0], base[1], base[2], alpha)
            dl.add_quad_filled(x1, y1, x2, y2, x2, beam_y, x1, beam_y, fill)

            lc = _color_u32(*base)
            thick = 3.0 if is_sel else (2.5 if is_hov else 2.0)
            dl.add_line(x1, y1, x2, y2, lc, thick)

            edge = _color_u32(*base, 0.6)
            dl.add_line(x1, y1, x1, beam_y, edge, 1.2)
            dl.add_line(x2, y2, x2, beam_y, edge, 1.2)

            for (hx, hy) in [(x1, y1), (x2, y2)]:
                dl.add_circle_filled(hx, hy, self.POINT_RADIUS,
                                     _color_u32(1, 1, 1))
                dl.add_circle(hx, hy, self.POINT_RADIUS,
                              _color_u32(*base), 0, 2.0)

            # Etiketler
            mid_x = (x1 + x2) * 0.5
            top_y = min(y1, y2)
            dl.add_text(mid_x - 35, top_y - 18,
                        _color_u32(1, 0.95, 0.7),
                        f"q={seg.q1:.2f}→{seg.q2:.2f}")
            dl.add_text(mid_x - 35, beam_y + 22,
                        _color_u32(0.7, 0.7, 0.75),
                        f"x={seg.x1:.2f}→{seg.x2:.2f}")

    def _draw_axis_labels(self, dl, ox, oy, cw, ch):
        beam_y = oy + ch
        for i in range(5):
            x = ox + cw * (i / 4.0)
            dl.add_text(x - 14, beam_y + 5,
                        _color_u32(0.6, 0.6, 0.6),
                        f"{i*0.25:.2f}")
        q_range = max(self.max_q - self.min_q, 1e-6)
        for i in range(5):
            y = oy + ch * (i / 4.0)
            q_val = self.max_q - q_range * (i / 4.0)
            dl.add_text(ox - 45, y - 8,
                        _color_u32(0.6, 0.6, 0.6),
                        f"{q_val:.2f}")

    # ------------------------------------------------------------------
    # INPUT
    # ------------------------------------------------------------------
    def _handle_canvas_input(self, ox, oy, cw, ch, beam_y, cpos, cend):
        io = imgui.get_io()
        mouse = io.mouse_pos
        in_canvas = (
            cpos.x <= mouse.x <= cend.x
            and cpos.y <= mouse.y <= cend.y
        )

        if not in_canvas:
            self.hovered_segment_idx = None
            if not imgui.is_mouse_down(0):
                self.dragging = None
            return

        hit = self._find_nearest_handle(mouse, ox, oy, cw, ch, beam_y)
        self.hovered_segment_idx = hit[0] if hit else None

        if imgui.is_mouse_clicked(0) and hit:
            if io.key_ctrl:
                self._split_segment(hit[0], mouse, ox, cw)
            else:
                self.selected_segment_idx = hit[0]
                self.dragging = hit

        if imgui.is_mouse_down(0) and self.dragging:
            self._drag_handle(self.dragging[0], self.dragging[1],
                              mouse, ox, cw, oy, ch, beam_y)

        if imgui.is_mouse_released(0):
            self.dragging = None

        if imgui.is_mouse_clicked(1) and hit:
            if len(self.active_set.segments) > 1:
                del self.active_set.segments[hit[0]]
                self.selected_segment_idx = None
                self.hovered_segment_idx = None
                self._update_q_range()

    def _find_nearest_handle(self, mouse, ox, oy, cw, ch, beam_y):
        best = None
        best_d = self.HIT_RADIUS
        for i, seg in enumerate(self.active_set.segments):
            for side, (xr, q) in [("left", (seg.x1, seg.q1)),
                                  ("right", (seg.x2, seg.q2))]:
                sx = ox + cw * xr
                sy = self._q_to_y(q, oy, ch, beam_y)
                d = math.hypot(mouse[0] - sx, mouse[1] - sy)
                if d < best_d:
                    best_d = d
                    best = (i, side)
        return best

    def _drag_handle(self, seg_idx, side, mouse, ox, cw, oy, ch, beam_y):
        seg = self.active_set.segments[seg_idx]
        q_range = max(self.max_q - self.min_q, 1e-6)

        new_xr = (mouse[0] - ox) / cw
        new_xr = max(0.0, min(1.0, new_xr))

        norm_q = (beam_y - mouse[1]) / ch
        norm_q = max(0.0, min(1.0, norm_q))
        new_q = self.min_q + norm_q * q_range

        if side == "left":
            left_lim = self.active_set.segments[seg_idx - 1].x2 if seg_idx > 0 else 0.0
            new_xr = max(left_lim, min(seg.x2, new_xr))
            seg.x1, seg.q1 = new_xr, new_q
        else:
            right_lim = (self.active_set.segments[seg_idx + 1].x1
                         if seg_idx < len(self.active_set.segments) - 1 else 1.0)
            new_xr = min(right_lim, max(seg.x1, new_xr))
            seg.x2, seg.q2 = new_xr, new_q

        self._update_q_range()

    def _split_segment(self, idx, mouse, ox, cw):
        seg = self.active_set.segments[idx]
        mid_x = (mouse[0] - ox) / cw
        mid_x = max(seg.x1 + 0.01, min(seg.x2 - 0.01, mid_x))
        t = (mid_x - seg.x1) / max(seg.x2 - seg.x1, 1e-6)
        mid_q = seg.q1 + (seg.q2 - seg.q1) * t
        right_seg = LoadSegment(mid_x, seg.x2, mid_q, seg.q2)
        seg.x2 = mid_x
        seg.q2 = mid_q
        self.active_set.segments.insert(idx + 1, right_seg)
        self.selected_segment_idx = idx + 1

    def _update_q_range(self):
        segs = self.active_set.segments or []
        if not segs:
            self.max_q, self.min_q = 10.0, 0.0
            return
        qs = []
        for s in segs:
            q1 = getattr(s, "q1", None)
            q2 = getattr(s, "q2", None)
            if q1 is None and isinstance(s, dict):
                q1 = s.get("q1", 0.0)
            if q2 is None and isinstance(s, dict):
                q2 = s.get("q2", 0.0)
            qs.append(float(q1 or 0.0))
            qs.append(float(q2 or 0.0))

        self.max_q = max(max(qs) * 1.2, 1.0)
        self.min_q = min(0.0, min(qs))

    # ------------------------------------------------------------------
    # SEGMENT TABLOSU
    # ------------------------------------------------------------------
    def _draw_segment_table(self):
        imgui.text_colored(imgui.ImVec4(0.8, 0.8, 0.6, 1.0), 'Segment Listesi:')
        imgui.same_line()

        if imgui.small_button("+##add"):
            self._add_segment_after_selected()
        if imgui.is_item_hovered():
            imgui.set_tooltip("Seçili segmenti ikiye böl")
        imgui.same_line()
        if imgui.small_button("=##uniform"):
            self._make_uniform()
        if imgui.is_item_hovered():
            imgui.set_tooltip("Seçili segmenti uniform yap (q1=q2)")
        imgui.same_line()
        if imgui.small_button("-##del"):
            if (self.selected_segment_idx is not None
                    and len(self.active_set.segments) > 1):
                del self.active_set.segments[self.selected_segment_idx]
                self.selected_segment_idx = None
                self._update_q_range()
        if imgui.is_item_hovered():
            imgui.set_tooltip("Seçili segmenti sil")

        imgui.same_line()
        if imgui.small_button("|##uniform_all"):
            if self.active_set.segments:
                # Ağırlıklı ortalama (alan / uzunluk)
                total_area = 0.0
                total_len = 0.0
                for seg in self.active_set.segments:
                    length = max(seg.x2 - seg.x1, 1e-9)
                    total_area += length * (seg.q1 + seg.q2) * 0.5
                    total_len += length
                avg_q = total_area / total_len if total_len > 1e-9 else 0.0
                self.active_set.segments = [
                    LoadSegment(0.0, 1.0, avg_q, avg_q)
                ]
                self.selected_segment_idx = 0
                self.hovered_segment_idx = None
                self._update_q_range()
                
        imgui.same_line()
        imgui.text_colored(imgui.ImVec4(0.6, 0.6, 0.7, 1.0), f'({len(self.active_set.segments)} segment)')


        # --- Tablo başlangıcı ---
        table_flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
        )

        if not imgui.begin_table("seg_table", 5, table_flags):
            return

        imgui.table_setup_column("#",        imgui.TableColumnFlags_.width_fixed, 36)
        imgui.table_setup_column("x1 (rel)", imgui.TableColumnFlags_.width_stretch)
        imgui.table_setup_column("x2 (rel)", imgui.TableColumnFlags_.width_stretch)
        imgui.table_setup_column("q1",       imgui.TableColumnFlags_.width_stretch)
        imgui.table_setup_column("q2",       imgui.TableColumnFlags_.width_stretch)

        imgui.table_headers_row()

        for i, seg in enumerate(self.active_set.segments):
            imgui.push_id(f"seg_{i}")
            imgui.table_next_row()

            # --- Kolon 0: seçim butonu ---
            imgui.table_set_column_index(0)
            if imgui.selectable(
                f"{i + 1}",
                i == self.selected_segment_idx,
                imgui.SelectableFlags_.span_all_columns if False else 0,
            )[0]:
                self.selected_segment_idx = i

            # --- Kolon 1: x1 ---
            imgui.table_set_column_index(1)
            imgui.push_item_width(-1)
            ch1, v1 = imgui.input_float("##x1", seg.x1, 0.00, 0.00, "%.3f")
            if ch1:
                seg.x1 = max(0.0, min(seg.x2 - 0.001, v1))
            imgui.pop_item_width()

            # --- Kolon 2: x2 ---
            imgui.table_set_column_index(2)
            imgui.push_item_width(-1)
            ch2, v2 = imgui.input_float("##x2", seg.x2, 0.00, 0.00, "%.3f")
            if ch2:
                seg.x2 = max(seg.x1 + 0.001, min(1.0, v2))
            imgui.pop_item_width()

            # --- Kolon 3: q1 ---
            imgui.table_set_column_index(3)
            imgui.push_item_width(-1)
            cq1, w1 = imgui.input_float("##q1", seg.q1, 0.00, 0.00, "%.3f")
            if cq1:
                seg.q1 = w1
                self._update_q_range()
            imgui.pop_item_width()

            # --- Kolon 4: q2 ---
            imgui.table_set_column_index(4)
            imgui.push_item_width(-1)
            cq2, w2 = imgui.input_float("##q2", seg.q2, 0.00, 0.00, "%.3f")
            if cq2:
                seg.q2 = w2
                self._update_q_range()
            imgui.pop_item_width()

            imgui.pop_id()

        imgui.end_table()

    def _add_segment_after_selected(self):
        segs = self.active_set.segments
        if not segs:
            self.active_set.add_segment(0.0, 1.0, 0.0, 0.0)
            return
        idx = (self.selected_segment_idx
               if self.selected_segment_idx is not None
               else len(segs) - 1)
        seg = segs[idx]
        mid_x = (seg.x1 + seg.x2) * 0.5
        mid_q = (seg.q1 + seg.q2) * 0.5
        right = LoadSegment(mid_x, seg.x2, mid_q, seg.q2)
        seg.x2, seg.q2 = mid_x, mid_q
        segs.insert(idx + 1, right)
        self.selected_segment_idx = idx + 1

    def _make_uniform(self):
        if self.selected_segment_idx is None:
            return
        seg = self.active_set.segments[self.selected_segment_idx]
        avg = (seg.q1 + seg.q2) * 0.5
        seg.q1 = seg.q2 = avg

    # ------------------------------------------------------------------
    # ACTIONS
    # ------------------------------------------------------------------
    def _draw_actions(self):
        can_apply = bool(self.target_frames) and len(self.active_set.segments) > 0

        if not can_apply:
            imgui.push_style_color(
                imgui.Col_.button, imgui.ImVec4(0.3, 0.3, 0.3, 1.0)
            )

        if imgui.button("Apply", imgui.ImVec2(180, 34)) and can_apply:
            self._apply_to_frames()

        if not can_apply:
            imgui.pop_style_color(1)

        imgui.same_line()
        if imgui.button("Clear", imgui.ImVec2(90, 34)):
            self.active_set.clear()
            self.active_set.add_segment(0.0, 1.0, 0.0, 0.0)
            self._update_q_range()

        imgui.same_line()
        if imgui.button("Get", imgui.ImVec2(130, 34)):
            self.refresh_targets()

        imgui.spacing()
        if not self.target_frames:
            imgui.text_colored(imgui.ImVec4(1.0, 0.6, 0.3, 1.0), '⚠ Seçili frame yok — sahne üzerinden seçin')

        else:
            dir_label = SAP_DIR_LABELS.get(self.load_dir, self.load_dir)
            imgui.text_colored(imgui.ImVec4(0.6, 0.8, 0.6, 1.0), f"✓ {len(self.target_frames)} frame | {len(self.active_set.segments)} segment | Pat={self.pattern_name} | {self.coord_sys}/{dir_label.split(' - ')[1]} | {self.mode}")

    def _apply_to_frames(self) -> None:
        if not self.target_frames:
            return
        self.active_set.pattern_name = self.pattern_name
        self.active_set.coord_sys = self.coord_sys
        self.active_set.load_dir = self.load_dir
        self.active_set.mode = self.mode

        from app.commands.base import BulkPlan
        plans: list[BulkPlan] = []

        for frame in self.target_frames:
            before_sets = dict(getattr(frame, "dist_load_sets", {}) or {})

            new_set = FrameDistributedLoad(
                pattern_name=self.pattern_name,
                coord_sys=self.coord_sys,
                load_dir=self.load_dir,
                mode=self.mode,
                force_or_moment="Force",
                is_relative=self.is_relative,
                segments=[
                    LoadSegment(s.x1, s.x2, s.q1, s.q2)
                    for s in self.active_set.segments
                ],
            )

            # 1. Doğrudan canlı Frame nesnesine yaz (kesin güncellenir)
            if getattr(frame, "dist_load_sets", None) is None:
                frame.dist_load_sets = {}
            frame.dist_load_sets[new_set.key] = new_set
            if hasattr(frame, "mark_dirty"):
                frame.mark_dirty()

            plans.append(
                BulkPlan(
                    element=frame,
                    before={"dist_load_sets": before_sets},
                    after={"dist_load_sets": dict(frame.dist_load_sets)},
                )
            )

        # 2. Undo/Redo geçmişi için komutu da kuyruğa ekle
        if plans and self.app is not None and hasattr(self.app, "put_command"):
            self.app.put_command(cmd.BulkUpdate(plans=plans))
    
    def refresh_targets(self):
        """Aktif seçimi sahne üzerinden yeniden oku."""
        app = getattr(self, "app", None)
        if not app or not getattr(app, "engine", None):
            return
        scn = app.engine.math_model
        if scn is None:
            return
        sel = scn.get_selected()
        self.set_target_frames([e for e in sel if isinstance(e, Frame)])

    def on_scene_selection_changed(self, selected):
        """CadApp seçim değiştiğinde bunu çağırır (opsiyonel hook)."""
        frames = [e for e in selected if isinstance(e, Frame)]
        if not frames:
            return
        # Hedef listesini güncelle, ama mevcut düzenlemeyi KORU
        self.target_frames = frames
        # _load_from_target ÇAĞIRMA — kullanıcı çalışması kaybolmasın
    
    @staticmethod
    def _load_beam_presets() -> list[dict]:
        candidates = [
            Path(__file__).resolve().parents[2] / "loads" / "load_maps.json",
            Path(__file__).resolve().parents[2] / "data" / "load_maps.json",
            Path("load_maps.json"),
        ]
        for p in candidates:
            if p.is_file():
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    cats = data.get("categories", {})
                    return list(cats.get("hazir_kiris_senaryolari", {}).get("items", []))
                except Exception:
                    return []
        return []

    def _select_preset(self, idx: int) -> None:
        if not (0 <= idx < len(self._beam_presets)):
            return
        self._selected_preset_idx = idx
        item = self._beam_presets[idx]
        self._preset_wall_h = float(item.get("wall_height_m", 2.80))
        self._preset_beam_d = float(item.get("beam_depth_m", 0.40))
        self._preset_layers = deepcopy(item.get("layers", []))
        self._preset_error = ""

    def _compute_preset_line_load(self) -> tuple[float, float, float]:
        """(yüzey_yükü_kN_m2, net_yükseklik_m, çizgisel_yük_kN_m) döner."""
        if not self._beam_presets:
            return 0.0, 0.0, 0.0
        item = self._beam_presets[self._selected_preset_idx]
        try:
            eng = WallLoadEngine(
                wall_name=item.get("name", "Duvar"),
                wall_height_m=self._preset_wall_h,
                beam_depth_m=self._preset_beam_d,
            )
            for lyr in self._preset_layers:
                eng.add_layer(
                    mat_key=lyr["mat"],
                    thickness_m=float(lyr.get("thickness_m", 0.0) or 0.0),
                    custom_label=lyr.get("label"),
                )
            self._preset_error = ""
            return eng.total_area_load(), eng.net_height, eng.line_load_kn_m()
        except Exception as exc:
            self._preset_error = str(exc)
            return 0.0, max(0.0, self._preset_wall_h - self._preset_beam_d), 0.0

    def _draw_beam_preset_popup(self) -> None:
        imgui.set_next_window_size(imgui.ImVec2(640, 440), imgui.Cond_.appearing)
        if not imgui.begin_popup_modal("modal_beam_presets", None, 0)[0]:
            return

        if not self._beam_presets:
            imgui.text_colored(imgui.ImVec4(1.0, 0.5, 0.3, 1.0), "load_maps.json içinde hazır kiriş senaryosu bulunamadı.")
            if imgui.button("Kapat", imgui.ImVec2(100, 0)):
                imgui.close_current_popup()
            imgui.end_popup()
            return

        names = [it.get("name", f"Senaryo {i+1}") for i, it in enumerate(self._beam_presets)]
        imgui.text("Senaryo:")
        imgui.same_line(90)
        imgui.push_item_width(-1)
        ch, nidx = imgui.combo("##preset_combo", self._selected_preset_idx, names)
        imgui.pop_item_width()
        if ch:
            self._select_preset(nidx)

        imgui.spacing()
        imgui.text("Kat Yük. H (m):")
        imgui.same_line(120)
        imgui.push_item_width(90)
        _, self._preset_wall_h = imgui.input_float("##p_wh", self._preset_wall_h, 0.1, 0.5, "%.2f")
        self._preset_wall_h = max(0.0, self._preset_wall_h)
        imgui.pop_item_width()

        imgui.same_line(230)
        imgui.text("Kiriş Derinliği h (m):")
        imgui.same_line(375)
        imgui.push_item_width(90)
        _, self._preset_beam_d = imgui.input_float("##p_bd", self._preset_beam_d, 0.05, 0.1, "%.2f")
        self._preset_beam_d = max(0.0, self._preset_beam_d)
        imgui.pop_item_width()

        area_q, net_h, q_beam = self._compute_preset_line_load()
        imgui.same_line(485)
        imgui.text_disabled(f"Net H = {net_h:.2f} m")

        imgui.separator()
        imgui.text_colored(imgui.ImVec4(0.8, 0.85, 0.95, 1.0), "Duvar Katmanları (Düzenlenebilir):")

        tflags = imgui.TableFlags_.borders | imgui.TableFlags_.row_bg | imgui.TableFlags_.sizing_stretch_prop
        if imgui.begin_table("##preset_layers_tbl", 4, tflags, imgui.ImVec2(0, 195)):
            imgui.table_setup_column("Katman", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("Malzeme Key", imgui.TableColumnFlags_.width_fixed, 150)
            imgui.table_setup_column("Kalınlık (cm)", imgui.TableColumnFlags_.width_fixed, 105)
            imgui.table_setup_column("Sil", imgui.TableColumnFlags_.width_fixed, 38)
            imgui.table_headers_row()

            for li, lyr in enumerate(self._preset_layers):
                imgui.push_id(f"plyr_{li}")
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.text(lyr.get("label") or lyr.get("mat", "-"))

                imgui.table_set_column_index(1)
                imgui.text_disabled(lyr.get("mat", "-"))

                imgui.table_set_column_index(2)
                if "thickness_m" in lyr and lyr["thickness_m"] is not None:
                    cm_val = float(lyr["thickness_m"]) * 100.0
                    imgui.push_item_width(-1)
                    ch_t, new_cm = imgui.input_float("##th_cm", cm_val, 0.5, 2.0, "%.1f")
                    imgui.pop_item_width()
                    if ch_t:
                        lyr["thickness_m"] = max(0.001, new_cm / 100.0)
                else:
                    imgui.text_disabled("Alan yükü")

                imgui.table_set_column_index(3)
                if imgui.small_button("X##del_lyr"):
                    self._preset_layers.pop(li)
                    imgui.pop_id()
                    break
                imgui.pop_id()
            imgui.end_table()

        imgui.spacing()
        if self._preset_error:
            imgui.text_colored(imgui.ImVec4(1.0, 0.4, 0.4, 1.0), self._preset_error)
        else:
            imgui.text_colored(
                imgui.ImVec4(0.45, 0.92, 0.55, 1.0),
                f"Hesaplanan Yüzey Yükü: {area_q:.3f} kN/m²  |  Kiriş Çizgisel Yükü: {q_beam:.3f} kN/m",
            )

        imgui.separator()
        if imgui.button("Diyagrama Aktar (Üzerine Yaz)##apply_rep", imgui.ImVec2(230, 32)):
            self.active_set.segments = [LoadSegment(0.0, 1.0, round(q_beam, 4), round(q_beam, 4))]
            self.selected_segment_idx = 0
            self._update_q_range()
            imgui.close_current_popup()

        imgui.same_line()
        if imgui.button("Mevcut Yüke Ekle (+q)##apply_add", imgui.ImVec2(190, 32)):
            if not self.active_set.segments:
                self.active_set.segments = [LoadSegment(0.0, 1.0, round(q_beam, 4), round(q_beam, 4))]
            else:
                for seg in self.active_set.segments:
                    seg.q1 = round(seg.q1 + q_beam, 4)
                    seg.q2 = round(seg.q2 + q_beam, 4)
            self._update_q_range()
            imgui.close_current_popup()

        imgui.same_line()
        if imgui.button("İptal", imgui.ImVec2(100, 32)):
            imgui.close_current_popup()

        imgui.end_popup()
