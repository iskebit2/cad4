# loads/wind/editor/renderer.py
"""
CPU tabanlı 3D zone renderer — PIL ile.
OpenGL gerekmez; 100 zone için yeterli hız.
"""
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from loads.wind.zone import Zone
from loads.wind.editor.camera import Camera


ZONE_COLORS = {
    "TURBULENCE":              (239, 68, 68),
    "TURBULENCE_CORNER_HIGH":  (220, 38, 38),
    "TURBULENCE_CORNER_LOW":   (249, 115, 22),
    "TURBULENCE_REMAIN":       (234, 179, 8),
    "TURBULENCE_STRA":         (245, 158, 11),
    "TURBULENCE_SLOP":         (251, 146, 60),
    "ORDINARY":                (34, 197, 94),
    "WEAK":                    (59, 130, 246),
}
DEFAULT_COLOR = (168, 85, 247)

SELECTED_COLOR = (255, 255, 0)
HOVER_COLOR = (255, 200, 100)
VERTEX_COLOR = (255, 0, 0)
EDGE_COLOR = (60, 60, 60)


def render_scene(
    camera: Camera,
    zones: list[Zone],
    width: int = 800,
    height: int = 600,
    selected_idx: int | None = None,
    hover_idx: int | None = None,
    show_labels: bool = True,
    show_vertices: bool = False,
) -> Image.Image:
    """
    Zone'ları CPU ile çizer. PIL Image döner.
    """
    img = Image.new("RGBA", (width, height), (245, 245, 245, 255))
    draw = ImageDraw.Draw(img, "RGBA")

    # Font
    try:
        font = ImageFont.truetype("arial.ttf", 14)
        small_font = ImageFont.truetype("arial.ttf", 11)
    except OSError:
        font = ImageFont.load_default()
        small_font = font

    # Depth sıralaması (arkadan öne)
    zone_depths = []
    for idx, z in enumerate(zones):
        coords = np.asarray(z.coords, dtype=float)
        screen = camera.project(coords, width, height)
        depth = float(np.mean(screen[:, 2]))
        zone_depths.append((depth, idx, z, screen))
    zone_depths.sort(reverse=True, key=lambda x: x[0])

    # Çizim
    for depth, idx, z, screen in zone_depths:
        kind_name = z.kind.name if hasattr(z.kind, "name") else str(z.kind)
        base_color = ZONE_COLORS.get(kind_name, DEFAULT_COLOR)

        is_selected = (idx == selected_idx)
        is_hover = (idx == hover_idx)

        if is_selected:
            fill = (*SELECTED_COLOR, 120)
            outline = (*SELECTED_COLOR, 255)
            outline_width = 3
        elif is_hover:
            fill = (*base_color, 120)
            outline = (*HOVER_COLOR, 255)
            outline_width = 2
        else:
            fill = (*base_color, 100)
            outline = (*EDGE_COLOR, 255)
            outline_width = 1

        # Polygon çiz
        poly_screen = [(float(x), float(y)) for x, y in screen[:, :2]]
        draw.polygon(poly_screen, fill=fill)
        draw.line(poly_screen + [poly_screen[0]], fill=outline, width=outline_width)

        # Label
        if show_labels:
            center = np.mean(screen[:, :2], axis=0)
            text = z.label
            if is_selected:
                text = f"{z.label} | CPE10=({z.cpe10[0]:.2f},{z.cpe10[1]:.2f})"
            _draw_label(draw, text, float(center[0]), float(center[1]), font)

        # Vertex handle'ları
        if show_vertices and is_selected:
            for vidx, (px, py) in enumerate(screen[:, :2]):
                r = 5
                draw.ellipse(
                    (px - r, py - r, px + r, py + r),
                    fill=(*VERTEX_COLOR, 255),
                    outline=(255, 255, 255, 255),
                    width=2,
                )

    return img


def _draw_label(draw: ImageDraw.ImageDraw, text: str, cx: float, cy: float, font):
    """Etiket arka planlı kutu ile çizer."""
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = 4

    x0 = cx - tw / 2 - pad
    y0 = cy - th / 2 - pad
    x1 = cx + tw / 2 + pad
    y1 = cy + th / 2 + pad

    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=4,
        fill=(255, 255, 255, 220),
        outline=(100, 100, 100, 200),
        width=1,
    )
    draw.text((cx - tw / 2, cy - th / 2), text, fill=(0, 0, 0, 255), font=font)


def render_to_buffer(camera, zones, **kwargs) -> BytesIO:
    """PIL Image'i PNG buffer'a çevirir (rapor için)."""
    img = render_scene(camera, zones, **kwargs)
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf