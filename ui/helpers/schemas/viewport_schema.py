# ui/helpers/schemas/base_schema.py
from __future__ import annotations

import numpy as np
import app.commands as cmd
from ui.helpers.schemas.base_schema import Action, Field, Group, _common_header
from viewport.viewport import ViewportRenderKind, VolumeClipMode, ViewUCS

def viewport_schema(_vp=None) -> list[Group]:
    def _set_ucs_axis(target, axis_name: str, val) -> None:
        arr = np.asarray(val, dtype=float)
        if arr.shape != (3,) or np.linalg.norm(arr) < 1e-9:
            return
        o = arr if axis_name == "origin" else np.asarray(target.ucs.origin, dtype=float)
        u = arr if axis_name == "u" else np.asarray(target.ucs.u, dtype=float)
        v = arr if axis_name == "v" else np.asarray(target.ucs.v, dtype=float)
        if np.linalg.norm(np.cross(u, v)) < 1e-9:
            return
        target.set_ucs(ViewUCS.from_axes(o, u, v), refocus=False)

    def _set_vol(target, attr: str, val, *, non_neg: bool = False) -> None:
        v = abs(float(val)) if non_neg else float(val)
        setattr(target.volume, attr, v)
        target.invalidate()

    return [
        Group(
            "Görünüm",
            [
                Field("is_2d", "bool", "2D Plan Modu", setter=lambda t, val: t.set_2d_mode(bool(val), refocus=False)),
                Field(
                    "render_kind",
                    "enum",
                    "İçerik Türü",
                    choices=[k.value for k in ViewportRenderKind],
                    getter=lambda t: t.render_kind.value,
                    setter=lambda t, val: t.set_render_kind(val),
                ),
            ],
            default_open=True,
            actions=[
                Action("Hacme Odakla", callback=lambda t, _app: t.focus_on_volume(), icon="⌖"),
                Action("Hacmi Temizle", callback=lambda t, _app: t.clear_volume(), icon="✕"),
            ],
        ),
        Group(
            "UCS / Düzlem",
            [
                Field("ucs.origin", "float3", "Orijin", getter=lambda t: [float(x) for x in t.ucs.origin], setter=lambda t, val: _set_ucs_axis(t, "origin", val)),
                Field("ucs.u", "float3", "U Ekseni", getter=lambda t: [float(x) for x in t.ucs.u], setter=lambda t, val: _set_ucs_axis(t, "u", val)),
                Field("ucs.v", "float3", "V Ekseni", getter=lambda t: [float(x) for x in t.ucs.v], setter=lambda t, val: _set_ucs_axis(t, "v", val)),
                Field("ucs.normal", "float3", "Normal", editable=False, getter=lambda t: [float(x) for x in t.ucs.normal]),
            ],
        ),
        Group(
            "Kesim Hacmi (Clip)",
            [
                Field(
                    "volume.mode",
                    "enum",
                    "Clip Modu",
                    choices=[m.value for m in VolumeClipMode],
                    getter=lambda t: t.volume.mode.value,
                    setter=lambda t, val: t.set_clip_mode(VolumeClipMode(val)),
                ),
                Field("volume.depth_minus", "float", "Alt (-N)", step=10.0, unit="mm", getter=lambda t: float(t.volume.depth_minus or 0.0), setter=lambda t, val: _set_vol(t, "depth_minus", val, non_neg=True)),
                Field("volume.depth_plus", "float", "Üst (+N)", step=10.0, unit="mm", getter=lambda t: float(t.volume.depth_plus or 0.0), setter=lambda t, val: _set_vol(t, "depth_plus", val, non_neg=True)),
                Field("volume.u_min", "float", "U Min", step=10.0, unit="mm", getter=lambda t: float(t.volume.u_min or 0.0), setter=lambda t, val: _set_vol(t, "u_min", val)),
                Field("volume.u_max", "float", "U Max", step=10.0, unit="mm", getter=lambda t: float(t.volume.u_max or 0.0), setter=lambda t, val: _set_vol(t, "u_max", val)),
                Field("volume.v_min", "float", "V Min", step=10.0, unit="mm", getter=lambda t: float(t.volume.v_min or 0.0), setter=lambda t, val: _set_vol(t, "v_min", val)),
                Field("volume.v_max", "float", "V Max", step=10.0, unit="mm", getter=lambda t: float(t.volume.v_max or 0.0), setter=lambda t, val: _set_vol(t, "v_max", val)),
            ],
            default_open=True,
        ),
    ]

def filter_proxy_schema(proxy) -> list[Group]:
    return [
        Group("Görünürlük", [
            Field("show_nodes", "bool", "Düğümler"),
            Field("show_areas", "bool", "Alanlar"),
            Field("show_links", "bool", "Linkler"),
        ], default_open=True),
        Group("Yapısal", [
            Field("only_beams", "bool", "Sadece Kirişler"),
            Field("only_columns", "bool", "Sadece Kolonlar"),
            Field("only_braces", "bool", "Sadece Diagonaller"),
        ]),
        Group("Metin", [
            Field("name_pattern", "str", "İsim Deseni"),
            Field("sections", "str", "Kesitler (virgülle)"),
            Field("materials", "str", "Malzemeler (virgülle)"),
        ]),
    ]