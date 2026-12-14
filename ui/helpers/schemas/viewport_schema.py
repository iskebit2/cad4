# ui/helpers/schemas/viewport_schema.py
from __future__ import annotations

import numpy as np
import app.commands as cmd
from app.services.viewport_services import ViewportRenderKind, VolumeClipMode
from tools.filter_query import ElementFilterQuery
from ui.helpers.schemas.base_schema import Action, Field, Group, _common_header
from domain.ucs import UCS as ViewUCS

def _parse_csv(text: str) -> set[str]:
    return {s.strip() for s in str(text or "").split(",") if s.strip()}


def _update_filter(vp, **changes) -> None:
    q = vp.element_filter or ElementFilterQuery()
    etypes = set(q.element_types or ())
    subtypes = set(q.structural_subtypes or ())
    sections = set(q.sections or ())
    materials = set(q.materials or ())
    pattern = q.name_pattern

    if "subtype_toggle" in changes:
        sub, enabled = changes["subtype_toggle"]
        subtypes.add(sub) if enabled else subtypes.discard(sub)

    if "etype_toggle" in changes:
        et, enabled = changes["etype_toggle"]
        if not etypes:
            etypes = {"Node", "Frame", "Area", "Link", "Polygon", "Line"}
        etypes.add(et) if enabled else etypes.discard(et)

    if "name_pattern" in changes:
        pattern = str(changes["name_pattern"]).strip() or None
    if "sections" in changes:
        sections = _parse_csv(changes["sections"])
    if "materials" in changes:
        materials = _parse_csv(changes["materials"])

    if subtypes and not etypes:
        etypes = {"Frame", "Node", "Area", "Link", "Polygon", "Line"}
    elif subtypes:
        etypes.add("Frame")

    new_q = ElementFilterQuery(
        name_pattern=pattern,
        element_types=etypes,
        sections=sections,
        materials=materials,
        structural_subtypes=subtypes,
    )
    vp.set_element_filter(None if new_q.is_empty() else new_q)


def viewport_schema(vp=None, app=None) -> list[Group]:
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
        if hasattr(target.volume, "clear_absolute_planes"):
            target.volume.clear_absolute_planes()
        target.invalidate()

    def _ucs_from_selection(target, _app, count: int) -> None:
        eng = getattr(_app, "engine", None)
        sel = [
            e for e in (eng.sel_mgr.get_selected() if (eng and eng.sel_mgr) else ())
            if hasattr(e, "x") and hasattr(e, "y") and hasattr(e, "z")
        ]
        if len(sel) < count:
            return
        if count == 2:
            ucs = ViewUCS.from_2_points_z_up((sel[0].x, sel[0].y, sel[0].z), (sel[1].x, sel[1].y, sel[1].z))
        else:
            ucs = ViewUCS.from_3_points((sel[0].x, sel[0].y, sel[0].z), (sel[1].x, sel[1].y, sel[1].z), (sel[2].x, sel[2].y, sel[2].z))
        target.set_ucs(ucs, refocus=True)

    groups = [
        Group(
            "Görünüm & Mod",
            [
                Field("is_2d", "bool", "2D Plan Modu", setter=lambda t, val: t.set_2d_mode(bool(val), refocus=True)),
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
                Action("Hacme Odakla", icon="⌖", callback=lambda t, _a: t.focus_on_volume()),
                Action("Sınırları Sıfırla", icon="↺", callback=lambda t, _a: (t.clear_volume(), t.set_element_filter(None))),
            ],
        ),
        Group(
            "UCS / Çalışma Düzlemi",
            [
                Field("ucs.origin", "float3", "Orijin", getter=lambda t: [float(x) for x in t.ucs.origin], setter=lambda t, v: _set_ucs_axis(t, "origin", v)),
                Field("ucs.u", "float3", "U Ekseni", getter=lambda t: [float(x) for x in t.ucs.u], setter=lambda t, v: _set_ucs_axis(t, "u", v)),
                Field("ucs.v", "float3", "V Ekseni", getter=lambda t: [float(x) for x in t.ucs.v], setter=lambda t, v: _set_ucs_axis(t, "v", v)),
                Field("ucs.normal", "float3", "Normal", editable=False, getter=lambda t: [float(x) for x in t.ucs.normal]),
            ],
            default_open=True,
            actions=[
                Action("XY", callback=lambda t, _a: t.set_ucs(ViewUCS.global_xy(0.0), refocus=True)),
                Action("XZ", callback=lambda t, _a: t.set_ucs(ViewUCS.global_xz(0.0), refocus=True)),
                Action("YZ", callback=lambda t, _a: t.set_ucs(ViewUCS.global_yz(0.0), refocus=True)),
                Action("2 Nokta+Z", callback=lambda t, a: _ucs_from_selection(t, a, 2)),
                Action("3 Nokta", callback=lambda t, a: _ucs_from_selection(t, a, 3)),
            ],
        ),
        Group(
            "Kesim Hacmi (ViewVolume)",
            [
                Field(
                    "volume.mode",
                    "enum",
                    "Clip Modu",
                    choices=[m.value for m in VolumeClipMode],
                    getter=lambda t: t.volume.mode.value,
                    setter=lambda t, val: t.set_clip_mode(VolumeClipMode(val)),
                ),
                Field("volume.is_visible", "bool", "Hacim Çerçevesini Göster", getter=lambda t: bool(getattr(t.volume, "is_visible", False)), setter=lambda t, v: setattr(t.volume, "is_visible", bool(v))),
                Field("volume.is_editable", "bool", "Köşeleri Düzenlenebilir", getter=lambda t: bool(getattr(t.volume, "is_editable", False)), setter=lambda t, v: setattr(t.volume, "is_editable", bool(v))),
                Field("volume.depth_minus", "float", "Alt (-N)", step=50.0, unit="mm", getter=lambda t: float(t.volume.depth_minus or 0.0), setter=lambda t, v: _set_vol(t, "depth_minus", v, non_neg=True)),
                Field("volume.depth_plus", "float", "Üst (+N)", step=50.0, unit="mm", getter=lambda t: float(t.volume.depth_plus or 0.0), setter=lambda t, v: _set_vol(t, "depth_plus", v, non_neg=True)),
                Field("volume.u_min", "float", "U Min", step=100.0, unit="mm", getter=lambda t: float(t.volume.u_min or 0.0), setter=lambda t, v: _set_vol(t, "u_min", v)),
                Field("volume.u_max", "float", "U Max", step=100.0, unit="mm", getter=lambda t: float(t.volume.u_max or 0.0), setter=lambda t, v: _set_vol(t, "u_max", v)),
                Field("volume.v_min", "float", "V Min", step=100.0, unit="mm", getter=lambda t: float(t.volume.v_min or 0.0), setter=lambda t, v: _set_vol(t, "v_min", v)),
                Field("volume.v_max", "float", "V Max", step=100.0, unit="mm", getter=lambda t: float(t.volume.v_max or 0.0), setter=lambda t, v: _set_vol(t, "v_max", v)),
            ],
            default_open=True,
        ),
        Group(
            "Eleman Filtresi",
            [
                Field("only_beams", "bool", "Sadece Kiriş", getter=lambda t: "beam" in ((t.element_filter.structural_subtypes if t.element_filter else None) or ()), setter=lambda t, v: _update_filter(t, subtype_toggle=("beam", bool(v)))),
                Field("only_columns", "bool", "Sadece Kolon", getter=lambda t: "column" in ((t.element_filter.structural_subtypes if t.element_filter else None) or ()), setter=lambda t, v: _update_filter(t, subtype_toggle=("column", bool(v)))),
                Field("only_braces", "bool", "Sadece Çapraz", getter=lambda t: "brace" in ((t.element_filter.structural_subtypes if t.element_filter else None) or ()), setter=lambda t, v: _update_filter(t, subtype_toggle=("brace", bool(v)))),
                Field("show_nodes", "bool", "Node", getter=lambda t: (not t.element_filter or not t.element_filter.element_types or "Node" in t.element_filter.element_types), setter=lambda t, v: _update_filter(t, etype_toggle=("Node", bool(v)))),
                Field("show_areas", "bool", "Area", getter=lambda t: (not t.element_filter or not t.element_filter.element_types or "Area" in t.element_filter.element_types), setter=lambda t, v: _update_filter(t, etype_toggle=("Area", bool(v)))),
                Field("show_links", "bool", "Link", getter=lambda t: (not t.element_filter or not t.element_filter.element_types or "Link" in t.element_filter.element_types), setter=lambda t, v: _update_filter(t, etype_toggle=("Link", bool(v)))),
                Field("name_pattern", "str", "Etiket Deseni", getter=lambda t: (t.element_filter.name_pattern if t.element_filter else "") or "", setter=lambda t, v: _update_filter(t, name_pattern=v)),
                Field("sections", "str", "Kesitler (virgülle)", getter=lambda t: ", ".join(sorted(t.element_filter.sections)) if (t.element_filter and t.element_filter.sections) else "", setter=lambda t, v: _update_filter(t, sections=v)),
                Field("materials", "str", "Malzemeler (virgülle)", getter=lambda t: ", ".join(sorted(t.element_filter.materials)) if (t.element_filter and t.element_filter.materials) else "", setter=lambda t, v: _update_filter(t, materials=v)),
            ],
        ),
    ]

    # Engine katman bayrakları (varsa şemaya dinamik grup olarak eklenir)
    eng = getattr(app, "engine", None) if app is not None else None
    eng_show = getattr(eng, "show", None)
    if isinstance(eng_show, dict) and eng_show:
        layer_fields = [
            Field(
                f"show.{key}",
                "bool",
                key.replace("_", " ").title(),
                getter=lambda _t, k=key: bool(eng_show.get(k, False)),
                setter=lambda t, val, k=key: (eng_show.__setitem__(k, bool(val)), t.invalidate()),
            )
            for key in eng_show
        ]
        groups.append(
            Group(
                "Katmanlar",
                layer_fields,
                actions=[
                    Action("Tümünü Aç", callback=lambda t, _a: (eng_show.update({k: True for k in eng_show}), t.invalidate())),
                    Action("Tümünü Kapat", callback=lambda t, _a: (eng_show.update({k: False for k in eng_show}), t.invalidate())),
                ],
            )
        )

    return groups