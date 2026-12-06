# retaining/retaining_wall_panel.py
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from imgui_bundle import imgui

FONT_HAS_TURKISH = True
FS_OVERTURN_MIN = 1.5     # devrilme icin alt sinir (yonetmelige/sartnameye gore degistir)
FS_SLIDING_MIN = 1.5

_TR2ASCII = str.maketrans("çÇğĞıİöÖşŞüÜ", "cCgGiIoOsSuU")


def T(s: str) -> str:
    return s if FONT_HAS_TURKISH else s.translate(_TR2ASCII)

def num(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def V(x, y):
    return imgui.ImVec2(float(x), float(y))


def C(r, g, b, a=255):
    return imgui.IM_COL32(r, g, b, a)


C_TEXT = C(225, 225, 220)
C_TEXT2 = C(160, 160, 155)
C_BORDER = C(90, 90, 90, 160)
C_WALL = C(136, 135, 128, 120)
C_WALL_EDGE = C(180, 178, 168)
C_KERN = C(29, 158, 117, 95)
C_KERN_TXT = C(93, 202, 165)
C_OK = C(29, 190, 140)
C_BAD = C(226, 75, 74)
C_FE = C(239, 159, 39)
C_SOIL = C(220, 150, 40)
C_SOIL_DIM = C(220, 150, 40, 110)
C_LEADER = C(150, 150, 145, 160)


# ----------------------------------------------------------------------------
# Hesap
# ----------------------------------------------------------------------------
@dataclass
class WallParams:
    length: float = 4000.0       # mm (X, kesite dik)
    height: float = 3000.0       # mm
    b_base: float = 1200.0       # mm
    b_top: float = 600.0         # mm
    gamma_wall: float = 21.575   # kN/m3  (2.2e-9 ton/mm3)
    gamma_soil: float = 18.0     # kN/m3
    ka: float = 1.0 / 3.0
    mu: float = 0.5              # taban surtunme katsayisi (kayma icin varsayim)


@dataclass
class Result:
    z: np.ndarray
    b: np.ndarray
    e: np.ndarray            # bileske eksantrisitesi (+ = on yuze dogru), mm
    kern: np.ndarray         # b/6
    sig_front: np.ndarray    # MPa (-: basinc, +: cekme), lineer elastik
    sig_rear: np.ndarray
    W0: float                # N
    P0: float                # N
    e0: float
    fs_overturn: float
    fs_sliding: float
    q_max: float             # MPa, cekmesiz dagilim
    eff_width: float         # mm
    z_open: float            # mm: bileske kern disinda kalan ust kot (0 = yok)
    outside_section: bool    # bir kotta e > b/2 mi


def analyze(p: WallParams, n: int = 120) -> Result:
    H, b0, b1, L = p.height, p.b_base, p.b_top, p.length
    gw, gs = p.gamma_wall * 1e-6, p.gamma_soil * 1e-6        # N/mm3
    k = (b0 - b1) / H

    z = np.linspace(0.0, 0.985 * H, n)                       # tepede W -> 0 oldugundan ucu kes
    s = H - z
    int_b = b0 * s - k * (H**2 - z**2) / 2.0                 # integral b dz
    int_b2 = 0.5 * (b0**2 * s - b0 * k * (H**2 - z**2) + k**2 * (H**3 - z**3) / 3.0)
    W = gw * L * int_b
    yw = int_b2 / int_b                                      # agirlik merkezi (arka yuzden)
    b = b0 - k * z
    P = 0.5 * p.ka * gs * s**2 * L
    M = P * s / 3.0 + W * (yw - b / 2.0)                     # kesit merkezine gore, + = on yuz basinci
    e = M / W
    kern = b / 6.0

    A = b * L
    Wz = L * b**2 / 6.0
    sig_f = -(W / A) - M / Wz
    sig_r = -(W / A) + M / Wz

    W0, P0, e0, yw0 = W[0], P[0], e[0], yw[0]
    m_st = W0 * (b0 - yw0)
    m_ov = P0 * H / 3.0
    fs_ot = m_st / m_ov if m_ov > 0 else float("inf")
    fs_sl = p.mu * W0 / P0 if P0 > 0 else float("inf")

    if e0 <= b0 / 6.0:
        q_max, eff = -sig_f[0], b0
    elif e0 < b0 / 2.0:
        eff = 3.0 * (b0 / 2.0 - e0)
        q_max = 2.0 * W0 / (eff * L)
    else:
        q_max, eff = float("inf"), 0.0

    out = np.abs(e) > kern
    z_open = 0.0
    if out.any():
        i = int(np.nonzero(out)[0][-1])
        if i >= n - 1:
            z_open = float(z[-1])
        else:
            f0, f1 = abs(e[i]) - kern[i], abs(e[i + 1]) - kern[i + 1]
            z_open = float(z[i] + (z[i + 1] - z[i]) * f0 / (f0 - f1))

    return Result(z, b, e, kern, sig_f / 1.0, sig_r / 1.0, float(W0), float(P0), float(e0),
                  float(fs_ot), float(fs_sl), float(q_max), float(eff), z_open,
                  bool(np.any(np.abs(e) > b / 2.0)))


def _stress_txt(s_mpa: float) -> str:
    return T(f"çekme +{num(s_mpa, 3)} MPa") if s_mpa > 0 else T(f"basınç {num(-s_mpa, 3)} MPa")


# ----------------------------------------------------------------------------
# Panel
# ----------------------------------------------------------------------------
class RetainingWallPanel:

    def __init__(self, params: WallParams | None = None):
        self.p = params or WallParams()
        self.res = analyze(self.p)
        self.h_exag = 1.0
        self.show_fe = True
        self.fe_curve: tuple[np.ndarray, np.ndarray] | None = None
        self._geom = None

    def set_fe_curve(self, z_mm, e_mm):
        """FE'den kesit kuvvetleriyle bulunan e(z) egrisi (mm). None -> kaldir."""
        if z_mm is None:
            self.fe_curve = None
        else:
            self.fe_curve = (np.asarray(z_mm, dtype=float), np.asarray(e_mm, dtype=float))

    def set_params(self, params: WallParams):
        self.p = params
        self.res = analyze(self.p)

    # ---------------------------------------------------------------- pencere
    def show(self, title: str = "Istinat duvari - kesit kontrolu"):
        if imgui.begin(title):
            self.gui()
        imgui.end()

    def gui(self):
        fs = imgui.get_font_size()
        avail = imgui.get_content_region_avail()
        side_w = min(max(avail.x * 0.30, 20 * fs), 28 * fs)
        canvas = V(max(avail.x - side_w - fs, 10 * fs), max(avail.y, 22 * fs))

        # Aktif temanın child/border/padding kurallarını bozmadan yalnızca çizim alanını sıfır padding ile aç
        imgui.push_style_var(imgui.StyleVar_.window_padding, V(0.0, 0.0))
        imgui.push_style_var(imgui.StyleVar_.child_border_size, 0.0)
        imgui.push_style_color(imgui.Col_.child_bg, imgui.get_style_color_vec4(imgui.Col_.window_bg))
        try:
            if imgui.begin_child("##wall_canvas_child", canvas, imgui.ChildFlags_.none, imgui.WindowFlags_.no_scrollbar):
                self._draw_section(imgui.get_content_region_avail())
            imgui.end_child()
        finally:
            imgui.pop_style_color(1)
            imgui.pop_style_var(2)

        imgui.same_line()

        # Yan panel doğrudan çağırıcı pencerenin aktif temasını devralır
        if imgui.begin_child("##wall_side_child", V(side_w, avail.y), imgui.ChildFlags_.none):
            self._side_panel(imgui.get_content_region_avail().x)
        imgui.end_child()

    # ----------------------------------------------------------------- cizim
    @staticmethod
    def _arrow(dl, a, b, col, thick, head):
        dl.add_line(a, b, col, thick)
        dx, dy = b.x - a.x, b.y - a.y
        ln = max((dx * dx + dy * dy) ** 0.5, 1e-6)
        ux, uy = dx / ln, dy / ln
        hl, hw = max(6.0, 0.55 * head), max(3.0, 0.28 * head)
        bx, by = b.x - ux * hl, b.y - uy * hl
        dl.add_triangle_filled(b, V(bx - uy * hw, by + ux * hw), V(bx + uy * hw, by - ux * hw), col)

    def _draw_section(self, canvas):
        p, r = self.p, self.res
        fs = imgui.get_font_size()
        p0 = imgui.get_cursor_screen_pos()
        imgui.invisible_button("##wall_canvas", canvas)
        hovered = imgui.is_item_hovered()
        mouse = imgui.get_mouse_pos()
        dl = imgui.get_window_draw_list()
        p1 = V(p0.x + canvas.x, p0.y + canvas.y)
        dl.push_clip_rect(p0, p1, True)
        dl.add_rect(p0, p1, C_BORDER)

        left, right, top, bottom = 9 * fs, 17.5 * fs, 2.8 * fs, 6 * fs
        H, b0, b1 = p.height, p.b_base, p.b_top
        sy = (canvas.y - top - bottom) / H
        sx = min(sy * self.h_exag, (canvas.x - left - right) / b0)
        if sx <= 0 or sy <= 0:
            dl.pop_clip_rect()
            return
        total_w = left + b0 * sx + right
        x0 = p0.x + left + max(0.0, (canvas.x - total_w) / 2.0)
        yb = p0.y + top + H * sy
        self._geom = (x0, yb, sx, sy)

        def X(y):
            return x0 + y * sx

        def Y(z):
            return yb - z * sy

        # --- arka dolgu: ucgen basinc + bileske P ---
        lmax = 4.5 * fs
        dl.add_line(V(x0, Y(H)), V(x0 - lmax, Y(0)), C_SOIL_DIM, 1.0)
        dl.add_line(V(x0 - lmax, Y(0)), V(x0, Y(0)), C_SOIL_DIM, 1.0)
        for f in (0.08, 0.20, 0.47, 0.62, 0.77):
            self._arrow(dl, V(x0 - lmax * (1 - f), Y(f * H)), V(x0 - 2, Y(f * H)), C_SOIL, 1.5, fs)
        zp = H / 3.0
        self._arrow(dl, V(x0 - 7.5 * fs, Y(zp)), V(x0 - 2, Y(zp)), C_SOIL, 2.8, 1.2 * fs)
        dl.add_text(V(x0 - 7.5 * fs, Y(zp) - 1.6 * fs), C_SOIL, f"P = {r.P0 / 1000:.0f} kN")
        dl.add_text(V(p0.x + 0.8 * fs, p0.y + 0.6 * fs), C_TEXT2, T(f"Arka dolgu (Ka = {num(p.ka)})"))

        # --- duvar + kern ---
        wall = [V(X(0), Y(0)), V(X(0), Y(H)), V(X(b1), Y(H)), V(X(b0), Y(0))]
        dl.add_convex_poly_filled(wall, C_WALL)
        for a, b in zip(wall, wall[1:] + wall[:1]):          # add_polyline imzasi surume gore degisiyor
            dl.add_line(a, b, C_WALL_EDGE, 1.5)
        kern = [V(X(b0 / 3), Y(0)), V(X(b1 / 3), Y(H)), V(X(2 * b1 / 3), Y(H)), V(X(2 * b0 / 3), Y(0))]
        dl.add_convex_poly_filled(kern, C_KERN)

        # --- basinc merkezi egrisi ---
        xs, ys = X(r.b / 2.0 + r.e), Y(r.z)
        th = max(2.5, 0.22 * fs)
        for i in range(len(r.z) - 1):
            outside = abs(r.e[i] + r.e[i + 1]) * 0.5 > (r.kern[i] + r.kern[i + 1]) * 0.5
            dl.add_line(V(xs[i], ys[i]), V(xs[i + 1], ys[i + 1]), C_BAD if outside else C_OK, th)

        if self.fe_curve is not None and self.show_fe:
            fz, fe = self.fe_curve
            fb = b0 + (b1 - b0) * fz / H
            fx, fy = X(fb / 2.0 + fe), Y(fz)
            for i in range(len(fz) - 1):
                dl.add_line(V(fx[i], fy[i]), V(fx[i + 1], fy[i + 1]), C_FE, th)

        # --- taban ---
        dl.add_line(V(X(0) - 3 * fs, yb), V(X(b0) + 3 * fs, yb), C_TEXT, 2.5)
        txt = T("Ankastre taban: ux = uy = uz = 0")
        w = imgui.calc_text_size(txt).x
        dl.add_text(V(X(b0 / 2) - w / 2, yb + 0.5 * fs), C_TEXT2, txt)
        t_rear, t_front = _stress_txt(r.sig_rear[0]), _stress_txt(r.sig_front[0])
        dl.add_text(V(X(0) - imgui.calc_text_size(t_rear).x, yb + 2.3 * fs),
                    C_BAD if r.sig_rear[0] > 0 else C_TEXT, t_rear)
        dl.add_text(V(X(b0), yb + 2.3 * fs), C_TEXT, t_front)

        # --- etiketler (egriye leader ile) ---
        xl = X(b0) + 2.2 * fs

        def label(z, on_kern, l1, l2, c1):
            yy = (2.0 * (b0 + (b1 - b0) * z / H) / 3.0) if on_kern else \
                float(np.interp(z, r.z, r.b / 2.0 + r.e))
            px, py = X(yy), Y(z)
            dl.add_circle_filled(V(px, py), 2.5, C_TEXT)
            dl.add_line(V(px, py), V(xl - 4, py), C_LEADER, 1.0)
            dl.add_text(V(xl, py - 1.15 * fs), c1, l1)
            dl.add_text(V(xl, py + 0.15 * fs), C_TEXT2, l2)

        zo = r.z_open
        if zo > 0:
            label(0.5 * zo, False, T("Bileşke kern dışında"),
                  T(f"z < {num(zo / 1000, 1)} m: arka yüzde çekme"), C_BAD)
            z_b = 0.78 * H if zo > 0.4 * H else 0.55 * H
        else:
            label(0.15 * H, False, T("Bileşke kern içinde"), T("tüm kesit basınçta"), C_OK)
            z_b = 0.55 * H
        label(z_b, False, T("Basınç merkezi eğrisi"), T("her kesitte bileşkenin yeri"), C_TEXT)
        label(0.9 * H, True, T("Kern (orta üçte bir)"), T("eğri içindeyse çekme yok"), C_KERN_TXT)
        if r.outside_section:
            dl.add_text(V(p0.x + 0.8 * fs, p0.y + 1.8 * fs), C_BAD,
                        T("Bileşke kesit dışında: bu kotta devrilme"))

        # --- imlec probu ---
        probe = None
        if hovered:
            z = (yb - mouse.y) / sy
            if 0.0 <= z <= r.z[-1]:
                bz = float(np.interp(z, r.z, r.b))
                ez = float(np.interp(z, r.z, r.e))
                kz = bz / 6.0
                sf = float(np.interp(z, r.z, r.sig_front))
                sr = float(np.interp(z, r.z, r.sig_rear))
                dl.add_line(V(X(0) - 1.5 * fs, Y(z)), V(X(bz) + 1.5 * fs, Y(z)), C(255, 255, 255, 150), 1.0)
                dl.add_circle_filled(V(X(bz / 2.0 + ez), Y(z)), 4.5, C_BAD if abs(ez) > kz else C_OK)
                probe = (z, bz, ez, kz, sf, sr)
        dl.pop_clip_rect()

        if probe is not None:
            z, bz, ez, kz, sf, sr = probe
            imgui.begin_tooltip()
            imgui.text(T(f"Kot z = {num(z / 1000, 2)} m (tabandan)"))
            imgui.text(T(f"Kalınlık b = {bz:.0f} mm"))
            imgui.text(T(f"Eksantrisite e = {ez:+.0f} mm   (kern ±{kz:.0f} mm)"))
            imgui.text(T("Ön yüz:   ") + _stress_txt(sf))
            imgui.text(T("Arka yüz: ") + _stress_txt(sr))
            imgui.end_tooltip()

    # ----------------------------------------------------------- yan panel
    def _side_panel(self, side_w):
        p = self.p
        fs = imgui.get_font_size()
        changed = False

        def slider(label, val, lo, hi, fmt="%.2f"):
            imgui.set_next_item_width(side_w * 0.52)
            ch, v = imgui.slider_float(T(label), float(val), lo, hi, fmt)
            return ch, v

        imgui.text(T("Parametreler"))
        ch, v = slider("Yükseklik H (m)", p.height / 1000, 1.5, 6.0)
        if ch:
            p.height, changed = v * 1000, True
        ch, v = slider("Taban kalınlığı (m)", p.b_base / 1000, 0.4, 2.5)
        if ch:
            p.b_base, changed = v * 1000, True
            p.b_top = min(p.b_top, p.b_base)
        ch, v = slider("Tepe kalınlığı (m)", p.b_top / 1000, 0.2, p.b_base / 1000)
        if ch:
            p.b_top, changed = v * 1000, True
        ch, v = slider("Boy L (m)", p.length / 1000, 1.0, 10.0)
        if ch:
            p.length, changed = v * 1000, True
        ch, v = slider("Ka", p.ka, 0.15, 0.6)
        if ch:
            p.ka, changed = v, True
        ch, v = slider("Dolgu γ (kN/m³)" if FONT_HAS_TURKISH else "Dolgu gamma (kN/m3)", p.gamma_soil, 14.0, 22.0, "%.1f")
        if ch:
            p.gamma_soil, changed = v, True
        ch, v = slider("Duvar γ (kN/m³)" if FONT_HAS_TURKISH else "Duvar gamma (kN/m3)", p.gamma_wall, 16.0, 26.0, "%.1f")
        if ch:
            p.gamma_wall, changed = v, True
        ch, v = slider("Sürtünme μ" if FONT_HAS_TURKISH else "Surtunme mu", p.mu, 0.3, 0.7)
        if ch:
            p.mu, changed = v, True
        if changed:
            self.res = analyze(p)

        imgui.set_next_item_width(side_w * 0.52)
        _, self.h_exag = imgui.slider_float(T("Yatay büyütme"), self.h_exag, 1.0, 4.0, "%.1fx")
        if imgui.button(T("3B HEX8 FE Tahkiki Çalıştır"), V(side_w * 0.92, 0)):
            from retaining.retaining_wall_fe_bridge import update_panel_with_fe
            self.fe_res = update_panel_with_fe(self)
            self.show_fe = True
        if self.fe_curve is not None:
            _, self.show_fe = imgui.checkbox(T("FE eğrisini göster (turuncu)"), self.show_fe)

        imgui.separator()
        imgui.text(T("Taban kesiti"))
        r = self.res
        red, grn = imgui.ImVec4(0.89, 0.29, 0.29, 1), imgui.ImVec4(0.11, 0.75, 0.55, 1)

        def row(name, value, color=None):
            imgui.table_next_row()
            imgui.table_next_column()
            imgui.text(T(name))
            imgui.table_next_column()
            if color is None:
                imgui.text(T(value))
            else:
                imgui.text_colored(color, T(value))

        if imgui.begin_table("##wall_res", 2, imgui.TableFlags_.row_bg | imgui.TableFlags_.borders_inner_h):
            row("Ağırlık W", f"{r.W0 / 1000:.1f} kN")
            row("Toprak itkisi P", f"{r.P0 / 1000:.1f} kN")
            row("Eksantrisite e", f"{r.e0:.0f} mm", red if abs(r.e0) > p.b_base / 6 else grn)
            row("Kern sınırı b/6", f"{p.b_base / 6:.0f} mm")
            row("Etkin basınç genişliği", f"{r.eff_width:.0f} mm" if r.eff_width > 0 else "yok (devrilir)")
            row("Taban gerilmesi (maks)", f"{num(r.q_max, 3)} MPa" if np.isfinite(r.q_max) else "-")
            row("Devrilme emniyeti", num(r.fs_overturn), grn if r.fs_overturn >= FS_OVERTURN_MIN else red)
            row(f"Kayma emniyeti (μ={num(p.mu, 2)})" if FONT_HAS_TURKISH else f"Kayma emniyeti (mu={num(p.mu, 2)})",
                num(r.fs_sliding), grn if r.fs_sliding >= FS_SLIDING_MIN else red)
            row("Çekme bölgesi yüksekliği", f"{r.z_open / 1000:.2f} m" if r.z_open > 0 else "yok",
                red if r.z_open > 0 else grn)
            imgui.end_table()

        if getattr(self, "fe_res", None) is not None and self.show_fe:
            fr = self.fe_res
            imgui.separator()
            imgui.text(T("3B HEX8 FE Sonuçları"))
            if imgui.begin_table("##wall_fe_res", 2, imgui.TableFlags_.row_bg | imgui.TableFlags_.borders_inner_h):
                row("FE Taban Eksantrisitesi", f"{fr.e_mm[0]:.0f} mm")
                row("FE Maks. Tepe Ötelemesi", f"{fr.max_uy_mm:.3f} mm")
                row("FE Ön Topuk Min σ3", f"{fr.s3_min_MPa:.3f} MPa")
                row("FE Arka Topuk Maks σ1", f"{fr.s1_max_MPa:.3f} MPa",
                    red if fr.s1_max_MPa > 0.0 else grn)
                imgui.end_table()
                
        imgui.dummy(V(0, 0.4 * fs))
        imgui.push_text_wrap_pos(imgui.get_cursor_pos_x() + side_w)
        imgui.text_disabled(T("Kesit (elle) hesabıdır, FE sonucu değildir. Duvarın üzerinde gezinince o kotun değerleri görünür."))
        imgui.pop_text_wrap_pos()


if __name__ == "__main__":
    from imgui_bundle import immapp

    panel = RetainingWallPanel()
    immapp.run(gui_function=panel.show, window_title="Istinat duvari", window_size=(1150, 720))
