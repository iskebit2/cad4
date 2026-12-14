# ui/helpers/schemas/polygon_schema.py
from __future__ import annotations

from typing import Any

import app.commands as cmd
from app.commands.base import BulkPlan
from data.enums import DistType, PolygonType
from domain.plane import Plane
from ui.helpers.schemas.base_schema import (
    Action,
    Field,
    Group,
    Table,
    _common_header,
    _put_cmd,
)


# ---------------------------------------------------------------- helpers
def _resolve_poly_and_area(obj: Any):
    if obj is None:
        return None, None
    tname = type(obj).__name__
    if tname == "Polygon":
        st = getattr(obj, "structural_elem", None)
        return obj, (st if type(st).__name__ == "Area" else None)
    if tname == "Area":
        return getattr(obj, "polygon", None), obj
    return obj, None


def _as_list(target: Any) -> list[Any]:
    return target if isinstance(target, list) else ([target] if target is not None else [])


def _poly_ids(target: Any) -> list[int]:
    ids: list[int] = []
    for it in _as_list(target):
        poly, _ = _resolve_poly_and_area(it)
        if poly is not None:
            ids.append(int(poly.unique_id))
    return ids


def _primary_poly_id(target: Any) -> int:
    ids = _poly_ids(target)
    return ids[0] if ids else 0


def _get_poly(obj, attr: str | None = None, default=None):
    poly, _ = _resolve_poly_and_area(obj)
    if poly is None:
        return default
    return poly if attr is None else getattr(poly, attr, default)


def _get_area(obj, attr: str, default=None):
    _, area = _resolve_poly_and_area(obj)
    return getattr(area, attr, default) if area is not None else default


def _set_area_cmd(target: Any, app: Any, attr: str, val: Any) -> None:
    plans = []
    for it in _as_list(target):
        _, area = _resolve_poly_and_area(it)
        if area is not None:
            plans.append(BulkPlan(element=area, before={attr: getattr(area, attr, None)}, after={attr: val}))
    if plans:
        _put_cmd(app, cmd.BulkUpdate(plans=plans))


def _poly_area_m2(obj) -> str:
    poly, area = _resolve_poly_and_area(obj)
    pts = getattr(poly, "points", None) or (
        [n.point for n in getattr(area, "nodes", None) or ()] if area is not None else []
    )
    n = len(pts)
    if n < 3:
        return "0.000"
    cx = cy = cz = 0.0
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        cx += a.y * b.z - a.z * b.y
        cy += a.z * b.x - a.x * b.z
        cz += a.x * b.y - a.y * b.x
    area_mm2 = 0.5 * (cx * cx + cy * cy + cz * cz) ** 0.5
    return f"{area_mm2 * 1e-6:.3f}"


def _poly_zone_summary(obj) -> str:
    zones = _get_poly(obj, "zone_children_by_direction", None) or {}
    if not zones:
        return "-"
    parts = [f"{d}: {len(items)}" for d, items in zones.items() if items]
    return ", ".join(parts) if parts else "-"


# ---------------------------------------------------------------- tables (salt okunur)
def _zg(z, key: str, default=None):
    return z.get(key, default) if isinstance(z, dict) else getattr(z, key, default)


def _zone_rows(obj) -> list[list[Any]]:
    zones = _get_poly(obj, "zone_children_by_direction", None) or {}
    rows: list[list[Any]] = []
    for direction, items in zones.items():
        for z in items or []:
            kind = _zg(z, "kind")
            kind_name = getattr(kind, "name", str(kind)) if kind else "-"
            cpe10 = _zg(z, "cpe10")
            cpe1 = _zg(z, "cpe1")
            pitch = _zg(z, "pitch")
            rows.append([
                direction,
                _zg(z, "label", "-"),
                kind_name,
                f"{cpe10[0]:.3f}" if cpe10 else "-",
                f"{cpe1[0]:.3f}" if cpe1 else "-",
                f"{pitch:.2f}°" if pitch is not None else "-",
                _zg(z, "table_type", "-"),
                "✓" if _zg(z, "skip_transfer", False) else "",
            ])
    return rows


def _zone_override_rows(obj) -> list[list[Any]]:
    zones = _get_poly(obj, "zone_children_by_direction", None) or {}
    rows: list[list[Any]] = []
    for direction, items in zones.items():
        for z in items or []:
            lo = _zg(z, "label_override")
            o10 = _zg(z, "cpe10_override")
            o1 = _zg(z, "cpe1_override")
            if lo is None and o10 is None and o1 is None:
                continue
            rows.append([
                direction,
                _zg(z, "label", "-"),
                lo if lo is not None else "-",
                f"{o10[0]:.3f}" if o10 else "-",
                f"{o1[0]:.3f}" if o1 else "-",
            ])
    return rows


def _assoc_rows(obj) -> list[list[Any]]:
    poly, _ = _resolve_poly_and_area(obj)
    if poly is None:
        return []
    rows = [[str(eid), "Bağlı", "", ""] for eid in sorted(poly.associated, key=str)]
    rows.extend([str(eid), "Hariç", "", ""] for eid in sorted(poly.excluded, key=str))
    return rows


def _area_load_rows(obj) -> list[list[Any]]:
    _, area = _resolve_poly_and_area(obj)
    if area is None:
        return []
    rows: list[list[Any]] = []
    for ul in area.uniform_loads:
        rows.append([ul.pattern_name, "Uniform", getattr(ul.direction, "name", "-"), f"{ul.value:.3f}"])
    for ufl in area.uniform_to_frame_loads:
        dt = getattr(getattr(ufl, "dist_type", None), "name", "")
        rows.append([ufl.pattern_name, f"ToFrame ({dt})", getattr(ufl.direction, "name", "-"), f"{ufl.value:.3f}"])
    for sp in area.surface_pressures:
        rows.append([sp.pattern_name, "Surface Pressure", f"Face {getattr(sp, 'face', '-')}", f"{sp.pressure:.3f}"])
    for wp in area.wind_pressures:
        rows.append([wp.pattern_name, "Wind Pressure", f"Cp={getattr(wp, 'cp', 0.0):.2f}", "-"])
    for gl in area.gravity_loads:
        rows.append([gl.pattern_name, "Gravity", "Z", f"{gl.z:.2f}"])
    for tl in area.temp_loads:
        rows.append([tl.pattern_name, "Temperature", getattr(tl, "temp_type", "-"), f"{tl.value:.2f}"])
    return rows


# ---------------------------------------------------------------- komut tetikleyiciler
def _open_poly_panel(panel_name: str, target: Any, app: Any) -> None:
    items = _as_list(target)
    poly, area = _resolve_poly_and_area(items[0] if items else None)
    _put_cmd(app, cmd.OpenPanel(
        name=panel_name,
        kwargs={
            "polygon_id": int(poly.unique_id) if poly is not None else 0,
            "area_id": int(area.unique_id) if area is not None else 0,
            "target": items,
        },
    ))


def _clear_area_loads(target: Any, app: Any) -> None:
    load_attrs = (
        "uniform_loads", "uniform_to_frame_loads", "surface_pressures",
        "wind_pressures", "gravity_loads", "temp_loads", "strain_loads",
    )
    plans = []
    for it in _as_list(target):
        _, area = _resolve_poly_and_area(it)
        if area is None:
            continue
        before = {k: list(getattr(area, k, None) or ()) for k in load_attrs}
        if any(before.values()):
            plans.append(BulkPlan(element=area, before=before, after={k: [] for k in load_attrs}))
    if plans:
        _put_cmd(app, cmd.BulkUpdate(plans=plans))

def _assoc_frame_ids(o) -> list[int]:
        objs = o if isinstance(o, (list, tuple, set)) else [o]
        ids: set[int] = set()
        for item in objs:
            if item is None:
                continue
            assoc = getattr(item, "associated", None)
            if assoc:
                ids.update(int(x) for x in assoc)
        return sorted(ids)

# ---------------------------------------------------------------- ana şema
def polygon_schema(obj=None) -> list[Group | Table]:
    _, area = _resolve_poly_and_area(obj)

    # 1) Poligon özet aksiyonları (paneller + köşe düzenleme + assoc yenile)
    summary_actions: list[Action] = [
        Action("⚙", tooltip="Çubuk İlişkilendirme Paneli",
               callback=lambda o, a: _open_poly_panel("polygon_frame_assoc", o, a)),
        Action("⚡", tooltip="Alan Yükü Ata Paneli",
               callback=lambda o, a: _open_poly_panel("polygon_assign_load", o, a)),
        Action("☰", tooltip="Yük Yönetimi Paneli",
               callback=lambda o, a: _open_poly_panel("polygon_load_manager", o, a)),
        Action("🌬", tooltip="Rüzgar & Zone Editörü",
               callback=lambda o, a: _open_poly_panel("polygon_wind_zones", o, a)),
        Action("⇄", tooltip="Frame Yük Aktarımı Paneli",
               callback=lambda o, a: _open_poly_panel("polygon_frame_transfer", o, a)),
        Action("▭", tooltip="Plane Oluştur",
               callback=lambda o, a: _put_cmd(a, cmd.ElementToPlane(
                                  element_id=_primary_poly_id(o), kind="poly"))),
        Action("+", tooltip="Sahneden Köşe Ekle (InsertPolygonVertex)",
               callback=lambda o, a: _put_cmd(a, cmd.BeginPolygonVertexPick(
                   polygon_id=_primary_poly_id(o), mode="insert", after_index=-1
               ))),
        Action("✎", tooltip="Sahneden İlk Köşeyi Değiştir (ReplacePolygonVertex)",
               callback=lambda o, a: _put_cmd(a, cmd.BeginPolygonVertexPick(
                   polygon_id=_primary_poly_id(o), mode="replace", after_index=0
               ))),
        Action("↻", tooltip="Assoc Yenile (RefreshPolygonAssoc)",
               callback=lambda o, a: _put_cmd(a, cmd.RefreshPolygonAssoc(
                   polygon_ids=_poly_ids(o), force=True
               ))),
    ]
    # 2) Association grup aksiyonları (tüm assoc komutları)
    assoc_actions: list[Action] = [
        Action("↻", tooltip="Otomatik Assoc Yenile",
               callback=lambda o, a: _put_cmd(a, cmd.RefreshPolygonAssoc(
                   polygon_ids=_poly_ids(o), force=False
               ))),
        Action("↻!", tooltip="Zorla Assoc Yenile (assoc_auto=False olsa bile)",
               callback=lambda o, a: _put_cmd(a, cmd.RefreshPolygonAssoc(
                   polygon_ids=_poly_ids(o), force=True
               ))),
        Action("⌖", tooltip="Bağlı Çubukları Seçime Ekle",
               callback=lambda o, a: _put_cmd(a, cmd.SelectElements(
                   uids=_assoc_frame_ids(o), mode="add"
               ))),
        Action("⊘", tooltip="Hariç Tutulan Çubukları Sıfırla",
               callback=lambda o, a: _put_cmd(a, cmd.SetPolygonExcludedFrames(
                   polygon_id=_primary_poly_id(o), frame_ids=set()
               ))),
        Action("⌫", tooltip="Tüm Çubuk İlişkilerini Temizle",
               callback=lambda o, a: _put_cmd(a, cmd.ApplyPolygonAssoc(
                   polygon_id=_primary_poly_id(o), mode="clear"
               ))),
    ]

    groups: list[Group | Table] = [
        _common_header(),

        # 1) Poligon Özeti
        Group(
            title="Poligon Özeti",
            fields=[
                Field("poly_type", "enum", "Tip",
                      choices=[pt.name for pt in PolygonType],
                      getter=lambda o: getattr(_get_poly(o, "poly_type", PolygonType.GENERIC), "name", "GENERIC"),
                      setter=lambda o, v, a=None: _put_cmd(a, cmd.SetPolygonType(
                          polygon_ids=_poly_ids(o),
                          poly_type=PolygonType[v] if isinstance(v, str) else v,
                      ))),
                Field("dist_type", "enum", "Yön",
                      choices=[dt.name for dt in DistType],
                      getter=lambda o: getattr(_get_poly(o, "dist_type", DistType.TWO_WAY), "name", "TWO_WAY"),
                      setter=lambda o, v, a=None: _put_cmd(a, cmd.SetPolygonDistType(
                          polygon_ids=_poly_ids(o),
                          dist_type=DistType[v] if isinstance(v, str) else v,
                      ))),
                Field("vertex_count", "info", "Köşe",
                      getter=lambda o: len(_get_poly(o, "points", None) or ())),
                Field("area_m2", "info", "Alan (m²)", getter=_poly_area_m2),
                Field("assoc_count", "info", "Bağlı/Hariç",
                      getter=lambda o: f"{len(_get_poly(o, 'associated', None) or ())}/{len(_get_poly(o, 'excluded', None) or ())}"),
                Field("zone_dirs", "info", "Zone", getter=_poly_zone_summary),
                Field("show_zones_direction", "enum", "Zone Göster",
                      choices=["", "01", "02"],
                      getter=lambda o: _get_poly(o, "show_zones_direction", None) or "",
                      setter=lambda o, v, a=None: _put_cmd(a, cmd.BulkUpdate(plans=[
                          BulkPlan(
                              element=_get_poly(it),
                              before={"show_zones_direction": _get_poly(it, "show_zones_direction", None)},
                              after={"show_zones_direction": v or None},
                          )
                          for it in _as_list(o) if _get_poly(it) is not None
                      ]))),
            ],
            default_open=True,
            actions=summary_actions,
        ),
    ]

    # 2) Association Ayarları + Tablosu
    assoc_rows = _assoc_rows(obj)
    groups.append(Group(
        title="Association",
        fields=[
            Field("assoc_auto", "bool", "Otomatik",
                  getter=lambda o: _get_poly(o, "assoc_auto", True),
                  setter=lambda o, v, a=None: _put_cmd(a, cmd.SetPolygonAssocSettings(
                      polygon_ids=_poly_ids(o), assoc_auto=bool(v)
                  ))),
            Field("assoc_strict", "bool", "Tam İçeride (Strict)",
                  getter=lambda o: _get_poly(o, "assoc_strict", True),
                  setter=lambda o, v, a=None: _put_cmd(a, cmd.SetPolygonAssocSettings(
                      polygon_ids=_poly_ids(o), assoc_strict=bool(v)
                  ))),
            Field("assoc_depth", "float", "Derinlik", step=50.0, format="%.1f",
                  getter=lambda o: _get_poly(o, "assoc_depth", 500.0),
                  setter=lambda o, v, a=None: _put_cmd(a, cmd.SetPolygonAssocSettings(
                      polygon_ids=_poly_ids(o), assoc_depth=float(v)
                  ))),
            Field("assoc_ignore_bounds", "bool", "Sınır Yoksay",
                  getter=lambda o: _get_poly(o, "assoc_ignore_bounds", False),
                  setter=lambda o, v, a=None: _put_cmd(a, cmd.SetPolygonAssocSettings(
                      polygon_ids=_poly_ids(o), assoc_ignore_bounds=bool(v)
                  ))),
            Field("assoc_direction_filter", "bool", "Yön Filtresi",
                  getter=lambda o: _get_poly(o, "assoc_direction_filter", True),
                  setter=lambda o, v, a=None: _put_cmd(a, cmd.SetPolygonAssocSettings(
                      polygon_ids=_poly_ids(o), assoc_direction_filter=bool(v)
                  ))),
            Field("assoc_angle_tol_deg", "float", "Açı Tol.", step=1.0, unit="°",
                  getter=lambda o: _get_poly(o, "assoc_angle_tol_deg", 10.0),
                  setter=lambda o, v, a=None: _put_cmd(a, cmd.SetPolygonAssocSettings(
                      polygon_ids=_poly_ids(o), assoc_angle_tol_deg=float(v)
                  ))),
        ],
        actions=assoc_actions,
        items=([Table(
            title=f"Çubuk İlişkileri ({len(assoc_rows)})",
            columns=["Çubuk ID", "Durum", "", ""],
            rows=assoc_rows,
            default_open=False,
        )] if assoc_rows else []),
        default_open=False,
    ))

    # 3) Zone tablosu
    zone_rows = _zone_rows(obj)
    if zone_rows:
        groups.append(Table(
            title=f"Zone'lar ({len(zone_rows)})",
            columns=["Yön", "Etiket", "Kind", "cpe10", "cpe1", "Pitch", "Tablo", "Skip"],
            rows=zone_rows,
            default_open=True,
        ))

    # 4) Override tablosu (varsa sıfırlama butonuyla)
    override_rows = _zone_override_rows(obj)
    if override_rows:
        first_dir = str(override_rows[0][0])
        groups.append(Table(
            title=f"Zone Override ({len(override_rows)})",
            columns=["Yön", "Etiket", "Label Override", "cpe10 Override", "cpe1 Override"],
            rows=override_rows,
            default_open=False,
            actions=[
                Action("↺", tooltip="İlk Zone Override Değerini Sıfırla (ResetWindZoneOverride)",
                       callback=lambda o, a, dk=first_dir: _put_cmd(a, cmd.ResetWindZoneOverride(
                           polygon_id=_primary_poly_id(o), direction_key=dk, zone_index=0
                       ))),
            ],
        ))

    # 5) Area katmanı
    if area is not None:
        load_rows = _area_load_rows(obj)
        groups.append(Group(
            title="Area — Kesit & Kalınlık",
            fields=[
                Field("section_name", "str", "Kesit",
                      getter=lambda o: (getattr(_get_area(o, "area_section"), "name", None)
                                        or _get_area(o, "section_name", "")),
                      setter=lambda o, v, a=None: _set_area_cmd(o, a, "section_name", str(v))),
                Field("area_type", "info", "Tip",
                      getter=lambda o: getattr(_get_area(o, "area_section"), "area_type", "-") or "-"),
                Field("material", "info", "Malzeme",
                      getter=lambda o: (getattr(getattr(_get_area(o, "area_section"), "material", None), "name", None)
                                        or getattr(_get_area(o, "material"), "name", None) or "-")),
                Field("thickness", "float", "Kalınlık", step=10.0, format="%.2f",
                      getter=lambda o: _get_area(o, "thickness", 0.0),
                      setter=lambda o, v, a=None: _set_area_cmd(o, a, "thickness", float(v))),
                Field("thick_over", "float", "Kalınlık Ov.", step=10.0, format="%.2f",
                      getter=lambda o: _get_area(o, "thick_over", None),
                      setter=lambda o, v, a=None: _set_area_cmd(o, a, "thick_over", float(v) if v else None)),
                Field("offset_over", "float", "Ofset Ov.", step=10.0, format="%.2f",
                      getter=lambda o: _get_area(o, "offset_over", None),
                      setter=lambda o, v, a=None: _set_area_cmd(o, a, "offset_over", float(v) if v else None)),
                Field("ref_temp", "float", "Ref. Sıcaklık", step=1.0, unit="°C",
                      getter=lambda o: _get_area(o, "ref_temp", None),
                      setter=lambda o, v, a=None: _set_area_cmd(o, a, "ref_temp", float(v))),
            ],
            default_open=False,
            actions=[
                Action("⚡", tooltip="Yük Ata Paneli",
                       callback=lambda o, a: _open_poly_panel("load_assign", o, a)),
                Action("⊞", tooltip="Varsayılan Transfer Grid Ayarlarını Uygula (200mm / 12 bin)",
                       callback=lambda o, a: _put_cmd(a, cmd.SetTransferGridSettings(step=200.0, n_bins=12))),
                Action("✕", tooltip="Tüm Alan Yüklerini Temizle", enabled=bool(load_rows),
                       callback=_clear_area_loads),
            ],
        ))

        if load_rows:
            groups.append(Table(
                title=f"Alan Yükleri ({len(load_rows)})",
                columns=["Pattern", "Tip", "Yön / Detay", "Değer"],
                rows=load_rows,
                default_open=True,
            ))

    return groups