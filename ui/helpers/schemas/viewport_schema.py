# ui/helpers/schemas/viewport_schema.py
from __future__ import annotations

import app.commands as cmd
from app.services.viewport_services import VolumeClipMode, ViewportRenderKind
from domain.ucs import UCS as ViewUCS
from tools.filter_query import ElementFilterQuery
from ui.helpers.schemas.base_schema import Action, Field, Group


def viewport_schema(vp=None, app=None) -> list[Group]:
    # ---- özel setter'lar (yan etkili olanlar) -------------------------
    def _set_ucs(target, _val, *_a):
        # Şema UCS'in tamamını tek seferde değiştirmiyor; axis alanları
        # ayrı ayrı path ile yazılır. Bu setter sadece "UCS'i değiştir"
        # action'ı için kullanılır.
        pass

    def _ucs_from_selection(target, _app, count: int) -> None:
        eng = getattr(_app, "engine", None)
        sel = [
            e for e in (eng.sel_mgr.get_selected() if (eng and eng.sel_mgr) else ())
            if hasattr(e, "x") and hasattr(e, "y") and hasattr(e, "z")
        ]
        if len(sel) < count:
            return
        if count == 2:
            ucs = ViewUCS.from_2_points_z_up(
                (sel[0].x, sel[0].y, sel[0].z), (sel[1].x, sel[1].y, sel[1].z))
        else:
            ucs = ViewUCS.from_3_points(
                (sel[0].x, sel[0].y, sel[0].z),
                (sel[1].x, sel[1].y, sel[1].z),
                (sel[2].x, sel[2].y, sel[2].z))
        target.set_ucs(ucs, refocus=True)
    def _make_layer_setter(eng_show, k):
        def setter(t, val):
            eng_show[k] = bool(val)
            t.invalidate()
        return setter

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
            sections = {s.strip() for s in str(changes["sections"] or "").split(",") if s.strip()}
        if "materials" in changes:
            materials = {s.strip() for s in str(changes["materials"] or "").split(",") if s.strip()}
        if subtypes and not etypes:
            etypes = {"Frame", "Node", "Area", "Link", "Polygon", "Line"}
        elif subtypes:
            etypes.add("Frame")

        new_q = ElementFilterQuery(
            name_pattern=pattern, element_types=etypes,
            sections=sections, materials=materials,
            structural_subtypes=subtypes,
        )
        vp.set_element_filter(None if new_q.is_empty() else new_q)

    # ---- gruplar ------------------------------------------------------
    groups = [
        Group(
            "Görünüm & Mod",
            [
                Field("is_2d", "bool", "2D Plan Modu",
                      setter=lambda t, v: t.set_2d_mode(bool(v), refocus=True)),
                Field("render_kind", "enum", "İçerik Türü",
                      choices=[k.value for k in ViewportRenderKind],
                      getter=lambda t: t.render_kind.value,
                      setter=lambda t, v: t.set_render_kind(v)),
            ],
            default_open=False,
            actions=[
                Action("Hacme Odakla", icon="⌖", callback=lambda t, _a: t.focus_on_volume()),
                Action("Sınırları Sıfırla", icon="↺",
                       callback=lambda t, _a: (t.clear_volume(), t.set_element_filter(None))),
            ],
        ),
        Group(
            "UCS / Çalışma Düzlemi",
            [
                # Path tabanlı — getter/setter YOK
                Field("ucs.origin", "float3", "Orijin"),
                Field("ucs.u", "float3", "U Ekseni"),
                Field("ucs.v", "float3", "V Ekseni"),
                Field("ucs.normal", "float3", "Normal", editable=False),
            ],
            default_open=False,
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
                # mode: enum değer dönüşümü gerekiyor → setter kalır
                Field("volume.mode", "enum", "Clip Modu",
                      choices=[m.value for m in VolumeClipMode],
                      getter=lambda t: t.volume.mode.value,
                      setter=lambda t, v: t.set_clip_mode(VolumeClipMode(v))),
                # bool'lar: path tabanlı
                Field("volume.is_visible", "bool", "Hacim Çerçevesini Göster"),
                Field("volume.is_editable", "bool", "Köşeleri Düzenlenebilir"),
                # float'lar: path tabanlı. Alt/Üst için negatif koruması
                # setter gerektiriyor mu? Hayır — değeri mutlak değere çevirmek
                # yerine kullanıcıya negatif girilmesin diye widget sınırı
                # koymak daha doğru (aşağıda not).
                Field("volume.depth_minus", "float", "Alt (-N)", step=50.0, unit="mm"),
                Field("volume.depth_plus", "float", "Üst (+N)", step=50.0, unit="mm"),
                Field("volume.u_min", "float", "U Min", step=100.0, unit="mm"),
                Field("volume.u_max", "float", "U Max", step=100.0, unit="mm"),
                Field("volume.v_min", "float", "V Min", step=100.0, unit="mm"),
                Field("volume.v_max", "float", "V Max", step=100.0, unit="mm"),
            ],
            default_open=False,
        ),
        Group(
            "Eleman Filtresi",
            [
                # Hepsi _update_filter üzerinden → setter kalır
                Field("only_beams", "bool", "Sadece Kiriş",
                      getter=lambda t: "beam" in ((t.element_filter.structural_subtypes if t.element_filter else None) or ()),
                      setter=lambda t, v: _update_filter(t, subtype_toggle=("beam", bool(v)))),
                Field("only_columns", "bool", "Sadece Kolon",
                      getter=lambda t: "column" in ((t.element_filter.structural_subtypes if t.element_filter else None) or ()),
                      setter=lambda t, v: _update_filter(t, subtype_toggle=("column", bool(v)))),
                Field("only_braces", "bool", "Sadece Çapraz",
                      getter=lambda t: "brace" in ((t.element_filter.structural_subtypes if t.element_filter else None) or ()),
                      setter=lambda t, v: _update_filter(t, subtype_toggle=("brace", bool(v)))),
                Field("show_nodes", "bool", "Node",
                      getter=lambda t: (not t.element_filter or not t.element_filter.element_types or "Node" in t.element_filter.element_types),
                      setter=lambda t, v: _update_filter(t, etype_toggle=("Node", bool(v)))),
                Field("show_frames", "bool", "Frame",
                        getter=lambda t: (not t.element_filter or not t.element_filter.element_types or "Frame" in t.element_filter.element_types),
                        setter=lambda t, v: _update_filter(t, etype_toggle=("Frame", bool(v)))),
                Field("show_areas", "bool", "Area",
                      getter=lambda t: (not t.element_filter or not t.element_filter.element_types or "Area" in t.element_filter.element_types),
                      setter=lambda t, v: _update_filter(t, etype_toggle=("Area", bool(v)))),
                Field("show_links", "bool", "Link",
                      getter=lambda t: (not t.element_filter or not t.element_filter.element_types or "Link" in t.element_filter.element_types),
                      setter=lambda t, v: _update_filter(t, etype_toggle=("Link", bool(v)))),
                Field("show_polygons", "bool", "Polygon",
                        getter=lambda t: (not t.element_filter or not t.element_filter.element_types or "Polygon" in t.element_filter.element_types),
                        setter=lambda t, v: _update_filter(t, etype_toggle=("Polygon", bool(v)))),
                Field("name_pattern", "str", "Etiket Deseni",
                      getter=lambda t: (t.element_filter.name_pattern if t.element_filter else "") or "",
                      setter=lambda t, v: _update_filter(t, name_pattern=v)),
                Field("sections", "str", "Kesitler (virgülle)",
                      getter=lambda t: ", ".join(sorted(t.element_filter.sections)) if (t.element_filter and t.element_filter.sections) else "",
                      setter=lambda t, v: _update_filter(t, sections=v)),
                Field("materials", "str", "Malzemeler (virgülle)",
                      getter=lambda t: ", ".join(sorted(t.element_filter.materials)) if (t.element_filter and t.element_filter.materials) else "",
                      setter=lambda t, v: _update_filter(t, materials=v)),
            ],
            default_open=True,
        ),
    ]

    # Katman bayrakları — path tabanlı
    eng = getattr(app, "engine", None) if app is not None else None
    eng_show = getattr(eng, "show", None)
    if isinstance(eng_show, dict) and eng_show:
        # eng.show bir dict; path "show.layer_x" → eng.show["layer_x"]
        # write_path dict'i attribute gibi yazamaz. Bu yüzden setter kullan.
        layer_fields = [
            Field(f"show.{key}", "bool", key.replace("_", " ").title(),
                  getter=lambda _t, k=key: bool(eng_show.get(k, False)),
                  setter=_make_layer_setter(eng_show, key))
            for key in eng_show
        ]
        groups.append(Group(
            "Katmanlar", layer_fields,
            actions=[
                Action("Tümünü Aç", callback=lambda t, _a: (eng_show.update({k: True for k in eng_show}), t.invalidate())),
                Action("Tümünü Kapat", callback=lambda t, _a: (eng_show.update({k: False for k in eng_show}), t.invalidate())),
            ],
        ))

    return groups