# ui/panels/polygon_frame_assoc.py
from __future__ import annotations

from typing import Any

from app.services.polygon_service import PolygonAssocService
from ui.base.panel_base import PanelBase
from ui.panels.polygon_frame_transfer import _resolve_poly_and_area


class PolygonFrameAssocPanel(PanelBase):
    panel_name = "polygon_frame_assoc"
    title = "Polygon Frame Assoc"
    context = ()
    desc = "Polygon <-> çubuk ilişkilendirme: assoc ayarları + bağlı/hariç liste."
    width = 520
    height = 720

    def __init__(self, app=None, polygon_id: int = 0, area_id: int = 0, target=None, **kw):
        super().__init__(app=app, **kw)
        self.polygon_id = polygon_id
        self.area_id = area_id
        self.target = target or []
        self._cache_key: tuple | None = None
        self._assoc_rows: list[list[str]] = []
        self._excl_rows: list[list[str]] = []

    def open(self, polygon_id: int = 0, area_id: int = 0, target=None, **kw) -> None:
        self.polygon_id = polygon_id
        self.area_id = area_id
        self.target = target or []
        self._cache_key = None
        super().open(**kw)

    def _poly(self):
        poly, _ = _resolve_poly_and_area(
            self.target, self.polygon_id, self.area_id, self._resolve_project()
        )
        return poly

    def _sync_analysis_data(self, poly) -> None:
        project = self._resolve_project()
        if project is not None and hasattr(project, "polygon_analysis_data"):
            ad = project.polygon_analysis_data(poly)
            ad.associated_frame_ids = sorted(int(x) for x in poly.associated)

    def _rebuild_rows_if_needed(self, poly) -> None:
        assoc_set = getattr(poly, "associated", None) or set()
        excl_set = getattr(poly, "excluded", None) or set()
        rev = getattr(poly, "association_revision", 0)
        key = (id(poly), rev, len(assoc_set), len(excl_set), frozenset(excl_set))
        if key == self._cache_key:
            return

        project = self._resolve_project()
        mm = getattr(project, "math_model", None)
        frames = getattr(mm, "frames", {}) if mm is not None else {}

        def _label(eid: int) -> str:
            fr = frames.get(eid)
            return (getattr(fr, "label", None) or f"Frame #{eid}") if fr is not None else str(eid)

        assoc_sorted = sorted(int(x) for x in assoc_set)
        excl_sorted = sorted(int(x) for x in excl_set)

        self._assoc_rows = [[str(eid), _label(eid), "✕"] for eid in assoc_sorted]
        self._excl_rows = [[str(eid), _label(eid), "＋"] for eid in excl_sorted]
        self._cache_key = key

    def draw_content(self) -> None:
        poly = self._poly()
        if poly is None:
            self._text("Polygon bulunamadı.")
            return

        self._rebuild_rows_if_needed(poly)

        self.section_label("Assoc Ayarları")
        self._checkbox(
            "Otomatik Assoc",
            getattr(poly, "assoc_auto", True),
            on_change=lambda v: self._set(poly, "assoc_auto", bool(v)),
        )
        self._checkbox(
            "Strict Mod (İki uç içeride)",
            getattr(poly, "assoc_strict", True),
            on_change=lambda v: self._set(poly, "assoc_strict", bool(v)),
        )
        self._checkbox(
            "Sınırları Yoksay",
            getattr(poly, "assoc_ignore_bounds", False),
            on_change=lambda v: self._set(poly, "assoc_ignore_bounds", bool(v)),
        )
        self._checkbox(
            "Yön Filtresi",
            getattr(poly, "assoc_direction_filter", True),
            on_change=lambda v: self._set(poly, "assoc_direction_filter", bool(v)),
        )
        self._float(
            "Arama Derinliği",
            getattr(poly, "assoc_depth", 500.0),
            step=50.0,
            fmt="%.1f",
            on_change=lambda v: self._set(poly, "assoc_depth", float(v)),
        )
        self._float(
            "Açı Toleransı (°)",
            getattr(poly, "assoc_angle_tol_deg", 10.0),
            step=1.0,
            fmt="%.1f",
            on_change=lambda v: self._set(poly, "assoc_angle_tol_deg", float(v)),
        )
        self._info("Revizyon", str(getattr(poly, "association_revision", 0)))

        self._button_row([
            ("↻ Yenile", self._on_refresh),
            ("✕ Hariçleri Temizle", self._on_clear_excluded),
        ])

        self._header(f"Bağlı Çubuklar ({len(self._assoc_rows)})")
        if self._assoc_rows:
            self._table(
                columns=["ID", "Etiket", "İşlem"],
                rows=self._assoc_rows,
                on_cell_click=self._on_unassoc_click,
                height=210.0,
                action_col=2,
            )
        else:
            self._text("Bağlı çubuk yok.")

        self._header(f"Hariç Tutulanlar ({len(self._excl_rows)})")
        if self._excl_rows:
            self._table(
                columns=["ID", "Etiket", "İşlem"],
                rows=self._excl_rows,
                on_cell_click=self._on_reassoc_click,
                height=150.0,
                action_col=2,
            )
        else:
            self._text("Hariç tutulan yok.")

    def _set(self, poly, attr: str, val: Any) -> None:
        setattr(poly, attr, val)
        if hasattr(poly, "mark_dirty"):
            poly.mark_dirty()

    def _on_refresh(self) -> None:
        poly = self._poly()
        project = self._resolve_project()
        if poly is None or project is None:
            return
        PolygonAssocService(project).refresh(poly, force=True, write=True)
        self._sync_analysis_data(poly)
        self._cache_key = None

    def _on_clear_excluded(self) -> None:
        poly = self._poly()
        if poly is not None:
            poly.excluded = set()
            poly.association_revision += 1
            if hasattr(poly, "mark_dirty"):
                poly.mark_dirty()
            self._cache_key = None

    def _on_unassoc_click(self, row, col) -> None:
        if col != 2:
            return
        poly = self._poly()
        eid = self._coerce_id(row[0])
        if poly is not None and eid is not None:
            poly.associated.discard(eid)
            poly.excluded.add(eid)
            poly.association_revision += 1
            self._sync_analysis_data(poly)
            if hasattr(poly, "mark_dirty"):
                poly.mark_dirty()
            self._cache_key = None

    def _on_reassoc_click(self, row, col) -> None:
        if col != 2:
            return
        poly = self._poly()
        eid = self._coerce_id(row[0])
        if poly is not None and eid is not None:
            poly.excluded.discard(eid)
            poly.associated.add(eid)
            poly.association_revision += 1
            self._sync_analysis_data(poly)
            if hasattr(poly, "mark_dirty"):
                poly.mark_dirty()
            self._cache_key = None

    @staticmethod
    def _coerce_id(s):
        try:
            return int(s)
        except (TypeError, ValueError):
            return None