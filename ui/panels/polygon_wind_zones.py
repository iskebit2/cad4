# ui/panels/polygon_wind_zones.py
from __future__ import annotations
from utils.assoc_utils import refresh_polygon_assoc

from ui.base.panel_base import PanelBase
from ui.panels.polygon_frame_transfer import _resolve_poly_and_area


def _zget(z, key: str, default=None):
    return z.get(key, default) if isinstance(z, dict) else getattr(z, key, default)


def _zset(z, key: str, val) -> None:
    if isinstance(z, dict):
        z[key] = val
    else:
        setattr(z, key, val)


class PolygonWindZonesPanel(PanelBase):
    panel_name = "polygon_wind_zones"
    title = "Polygon Wind Zones"
    context = ()
    desc = "Zone tablosu: cpe10/cpe1/label/skip düzenlenebilir."
    width = 620
    height = 820

    def __init__(self, app=None, polygon_id: int = 0, area_id: int = 0, target=None, **kw):
        super().__init__(app=app, **kw)
        self.polygon_id = polygon_id
        self.area_id = area_id
        self.target = target or []
        self._active_dir: str | None = None
        self._selected_idx: int | None = None

    def open(self, polygon_id: int = 0, area_id: int = 0, target=None, **kw) -> None:
        self.polygon_id = polygon_id
        self.area_id = area_id
        self.target = target or []
        self._selected_idx = None
        super().open(**kw)

    def _poly(self):
        poly, _ = _resolve_poly_and_area(
            self.target, self.polygon_id, self.area_id, self._resolve_project()
        )
        return poly

    def _zones(self) -> dict:
        poly = self._poly()
        if poly is None:
            return {}
        return getattr(poly, "zone_children_by_direction", None) or {}

    def draw_content(self) -> None:
        poly = self._poly()
        if poly is None:
            self._text("Polygon yok.")
            return

        zones = self._zones()
        dirs = [d for d, items in zones.items() if items]
        if not dirs:
            self._text("Zone verisi yok. Önce rüzgar/zone hesaplaması yapın.")
            return
        if self._active_dir not in dirs:
            self._active_dir = dirs[0]
            self._selected_idx = None

        self._combo("Zone Yönü", dirs, self._active_dir, on_change=self._set_dir)
        self._button_row([
            ("↻ Yeniden Hesapla", self._on_recalc),
            ("✕ Override'ları Temizle", self._on_clear_overrides),
        ])

        items = zones.get(self._active_dir, []) or []
        rows = []
        for idx, z in enumerate(items):
            c10 = _zget(z, "cpe10_override") or _zget(z, "cpe10")
            c1 = _zget(z, "cpe1_override") or _zget(z, "cpe1")
            k = _zget(z, "kind", "-")
            lbl = _zget(z, "label_override") or _zget(z, "label", "-")
            rows.append([
                str(idx),
                lbl,
                getattr(k, "name", str(k)),
                f"{c10[0]:.3f}" if c10 else "-",
                f"{c1[0]:.3f}" if c1 else "-",
                f"{_zget(z, 'pitch', 0.0):.2f}°" if _zget(z, "pitch") is not None else "-",
                "✓" if _zget(z, "skip_transfer", False) else "",
                "✎" if any(_zget(z, k2) is not None for k2 in ("label_override", "cpe10_override", "cpe1_override")) else "",
            ])
        self._header(f"Zone'lar — Yön {self._active_dir} ({len(items)})")
        self._table(
            columns=["#", "Etiket", "Kind", "cpe10", "cpe1", "Pitch", "Skip", "Ov"],
            rows=rows,
            on_cell_click=self._on_zone_cell,
        )

        if self._selected_idx is not None and 0 <= self._selected_idx < len(items):
            z = items[self._selected_idx]
            self._header(f"Zone Düzenle — {_zget(z, 'label', '-')}")
            self._text_input(
                "Etiket Override",
                _zget(z, "label_override", "") or "",
                on_change=lambda v, _z=z: self._set_override(_z, "label_override", v or None),
            )
            cur10 = _zget(z, "cpe10_override") or _zget(z, "cpe10") or (0.0, 0.0)
            self._float(
                "cpe10 Override",
                float(cur10[0]),
                step=0.01,
                fmt="%.3f",
                on_change=lambda v, _z=z, _c=cur10: self._set_override(
                    _z, "cpe10_override", (float(v), float(_c[1]) if len(_c) > 1 else float(v))
                ),
            )
            cur1 = _zget(z, "cpe1_override") or _zget(z, "cpe1") or (0.0, 0.0)
            self._float(
                "cpe1 Override",
                float(cur1[0]),
                step=0.01,
                fmt="%.3f",
                on_change=lambda v, _z=z, _c=cur1: self._set_override(
                    _z, "cpe1_override", (float(v), float(_c[1]) if len(_c) > 1 else float(v))
                ),
            )
            self._checkbox(
                "Yük Aktarımını Atla",
                bool(_zget(z, "skip_transfer", False)),
                on_change=lambda v, _z=z: self._set_skip(_z, bool(v)),
            )
            self._button_row([("↺ Override Sıfırla", lambda _z=z: self._clear_zone_overrides(_z))])

    def _set_dir(self, d: str) -> None:
        self._active_dir = d
        self._selected_idx = None

    def _on_zone_cell(self, row, col) -> None:
        try:
            self._selected_idx = int(row[0])
        except (TypeError, ValueError):
            self._selected_idx = None

    def _set_override(self, zone, attr: str, val) -> None:
        _zset(zone, attr, val)
        poly = self._poly()
        if poly is not None and hasattr(poly, "mark_dirty"):
            poly.mark_dirty()

    def _set_skip(self, zone, val: bool) -> None:
        _zset(zone, "skip_transfer", bool(val))
        poly = self._poly()
        if poly is not None and hasattr(poly, "mark_dirty"):
            poly.mark_dirty()

    def _clear_zone_overrides(self, zone) -> None:
        _zset(zone, "label_override", None)
        _zset(zone, "cpe10_override", None)
        _zset(zone, "cpe1_override", None)
        poly = self._poly()
        if poly is not None and hasattr(poly, "mark_dirty"):
            poly.mark_dirty()

    def _on_clear_overrides(self) -> None:
        for items in self._zones().values():
            for z in items or []:
                _zset(z, "label_override", None)
                _zset(z, "cpe10_override", None)
                _zset(z, "cpe1_override", None)
        poly = self._poly()
        if poly is not None and hasattr(poly, "mark_dirty"):
            poly.mark_dirty()

    def _on_recalc(self) -> None:
        poly = self._poly()
        project = self._resolve_project()
        mm = getattr(project, "math_model", None)
        if poly is None:
            return
        if hasattr(poly, "recalculate_wind_zones"):
            poly.recalculate_wind_zones(mm)
        elif hasattr(poly, "refresh_assoc"):
            refresh_polygon_assoc(poly, mm, force=True)
        if hasattr(poly, "mark_dirty"):
            poly.mark_dirty()
