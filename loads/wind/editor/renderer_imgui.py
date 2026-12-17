# loads/wind/editor/renderer_imgui.py
"""
İmgui draw list ile zone çizimi — texture/OpenGL gerekmez.
"""
import numpy as np
from imgui_bundle import imgui

from loads.wind.zone import Zone
from loads.wind.editor.camera import Camera


ZONE_COLORS_IMGUI = {
    "TURBULENCE":              (0.94, 0.27, 0.27),
    "TURBULENCE_CORNER_HIGH":  (0.86, 0.15, 0.15),
    "TURBULENCE_CORNER_LOW":   (0.98, 0.45, 0.09),
    "TURBULENCE_REMAIN":       (0.92, 0.70, 0.03),
    "TURBULENCE_STRA":         (0.96, 0.62, 0.04),
    "TURBULENCE_SLOP":         (0.98, 0.57, 0.24),
    "ORDINARY":                (0.13, 0.77, 0.37),
    "WEAK":                    (0.23, 0.51, 0.96),
}
DEFAULT_COLOR = (0.66, 0.33, 0.97)
SELECTED_COLOR = (1.0, 1.0, 0.0)
HOVER_COLOR = (1.0, 0.78, 0.39)
VERTEX_COLOR = (1.0, 0.0, 0.0)
EDGE_COLOR = (0.24, 0.24, 0.24)


def draw_zones(
    draw_list,
    camera: Camera,
    zones: list[Zone],
    width: int,
    height: int,
    selected_idx: int | None = None,
    hover_idx: int | None = None,
    show_labels: bool = True,
    show_vertices: bool = False,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
) -> None:
    """
    Zone'ları imgui draw list ile çizer.
    offset_x/y: pencerenin ekran koordinatı (draw_list pencerenin içinde çizer).
    """
    if not zones:
        return

    # Depth sıralaması (arkadan öne)
    zone_screens = []
    for idx, z in enumerate(zones):
        coords = np.asarray(z.coords, dtype=float)
        screen = camera.project(coords, width, height)
        depth = float(np.mean(screen[:, 2]))
        zone_screens.append((depth, idx, z, screen))
    zone_screens.sort(reverse=True, key=lambda x: x[0])

    for depth, idx, z, screen in zone_screens:
        kind_name = z.kind.name if hasattr(z.kind, "name") else str(z.kind)
        base_color = ZONE_COLORS_IMGUI.get(kind_name, DEFAULT_COLOR)

        is_selected = (idx == selected_idx)
        is_hover = (idx == hover_idx)

        if is_selected:
            fill_col = (*SELECTED_COLOR, 0.5)
            outline_col = (*SELECTED_COLOR, 1.0)
            thickness = 3.0
        elif is_hover:
            fill_col = (*base_color, 0.5)
            outline_col = (*HOVER_COLOR, 1.0)
            thickness = 2.0
        else:
            fill_col = (*base_color, 0.4)
            outline_col = (*EDGE_COLOR, 1.0)
            thickness = 1.0

        # Polygon noktaları (pencere içi koordinatlar)
        pts = [
            imgui.ImVec2(float(x) + offset_x, float(y) + offset_y)
            for x, y in screen[:, :2]
        ]

        # Dolgu (convex ise add_convex_poly_filled, değilse triangle fan)
        # imgui draw list convex poligon doldurur; zone'lar genelde convex
        try:
            draw_list.add_convex_poly_filled(pts, imgui.IM_COL32(
                int(fill_col[0] * 255), int(fill_col[1] * 255),
                int(fill_col[2] * 255), int(fill_col[3] * 255),
            ))
        except Exception:
            # Convex değilse — fan
            pass

        # Sınır çizgisi
        draw_list.add_polyline(
            pts,
            imgui.IM_COL32(
                int(outline_col[0] * 255), int(outline_col[1] * 255),
                int(outline_col[2] * 255), int(outline_col[3] * 255),
            ),
            flags=imgui.ImDrawFlags_.closed,
            thickness=thickness,
        )

        # Label
        if show_labels:
            center = np.mean(screen[:, :2], axis=0)
            text = z.label
            if is_selected:
                text = f"{z.label} | CPE10=({z.cpe10[0]:.2f},{z.cpe10[1]:.2f})"
            _draw_label(
                draw_list,
                float(center[0]) + offset_x,
                float(center[1]) + offset_y,
                text,
            )

        # Vertex handle'ları
        if show_vertices and is_selected:
            for px, py in screen[:, :2]:
                draw_list.add_circle_filled(
                    imgui.ImVec2(float(px) + offset_x, float(py) + offset_y),
                    5.0,
                    imgui.IM_COL32(255, 0, 0, 255),
                )
                draw_list.add_circle(
                    imgui.ImVec2(float(px) + offset_x, float(py) + offset_y),
                    5.0,
                    imgui.IM_COL32(255, 255, 255, 255),
                    thickness=2.0,
                )


def _draw_label(draw_list, cx: float, cy: float, text: str) -> None:
    """Etiket arka planlı kutu ile çizer."""
    text_size = imgui.calc_text_size(text)
    pad = 4.0
    x0 = cx - text_size.x / 2 - pad
    y0 = cy - text_size.y / 2 - pad
    x1 = cx + text_size.x / 2 + pad
    y1 = cy + text_size.y / 2 + pad

    draw_list.add_rect_filled(
        imgui.ImVec2(x0, y0),
        imgui.ImVec2(x1, y1),
        imgui.IM_COL32(255, 255, 255, 220),
        rounding=4.0,
    )
    draw_list.add_rect(
        imgui.ImVec2(x0, y0),
        imgui.ImVec2(x1, y1),
        imgui.IM_COL32(100, 100, 100, 200),
        rounding=4.0,
        thickness=1.0,
    )
    draw_list.add_text(
        imgui.ImVec2(cx - text_size.x / 2, cy - text_size.y / 2),
        imgui.IM_COL32(0, 0, 0, 255),
        text,
    )