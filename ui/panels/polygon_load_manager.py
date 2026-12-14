# ui/panels/polygon_load_manager.py
from __future__ import annotations

import app.commands as cmd
from app.commands.base import BulkPlan
from tools.area_to_frame import AreaToFrame
from ui.base.panel_base import PanelBase
from ui.panels.polygon_frame_transfer import _resolve_poly_and_area

_AREA_ATTRS = (
    ("Uniform", "uniform_loads"),
    ("ToFrame", "uniform_to_frame_loads"),
    ("Surface", "surface_pressures"),
    ("Wind", "wind_pressures"),
    ("Gravity", "gravity_loads"),
    ("Temp", "temp_loads"),
)


def _normalize_target(target) -> list:
    if target is None:
        return []
    if isinstance(target, (list, tuple, set)):
        return list(target)
    return [target]


class PolygonLoadManagerPanel(PanelBase):
    panel_name = "polygon_load_manager"
    title = "Polygon / Area Yük Yönetimi"
    context = ("project", "selection_polygons")
    desc = "Seçili poligon veya alana atanmış yükleri ve çubuk aktarımlarını yönetir."
    width = 620
    height = 560

    def __init__(self, app=None, polygon_id: int = 0, area_id: int = 0, target=None, **kw):
        super().__init__(app=app, **kw)
        self.project = None
        self.selection_polygons = []
        self.polygon_id = int(polygon_id or 0)
        self.area_id = int(area_id or 0)
        self.target = _normalize_target(target)
        self._status = ""

    def open(self, polygon_id: int = 0, area_id: int = 0, target=None, **kw) -> None:
        self.polygon_id = int(polygon_id or 0)
        self.area_id = int(area_id or 0)
        self.target = _normalize_target(target)
        self._status = ""
        super().open(**kw)

    def _active_targets(self, project):
        effective_target = self.target or self.selection_polygons
        if not effective_target and not self.polygon_id and not self.area_id:
            engine = getattr(self.app, "engine", None) if self.app is not None else None
            sel_mgr = getattr(engine, "sel_mgr", None)
            if sel_mgr is not None and hasattr(sel_mgr, "get_selected"):
                effective_target = list(sel_mgr.get_selected())
        return _resolve_poly_and_area(effective_target, self.polygon_id, self.area_id, project)

    def draw_content(self) -> None:
        project = self._resolve_project()
        if project is None:
            self._text("Aktif proje bulunamadı.")
            return

        poly, area = self._active_targets(project)
        if poly is None and area is None:
            self._text("Sahnede bir Polygon veya Area seçin.")
            return

        if poly is not None:
            self.polygon_id = int(getattr(poly, "unique_id", 0))
        if area is not None:
            self.area_id = int(getattr(area, "unique_id", 0))

        target_label = (
            f"Area #{area.unique_id}"
            if area is not None
            else f"Polygon #{poly.unique_id} ({getattr(poly, 'label', '') or 'Poligon'})"
        )
        self._info("Hedef", target_label)
        if poly is not None:
            dist_name = getattr(getattr(poly, "dist_type", None), "name", "-")
            self._info("Dağılım Tipi", dist_name)

        self._button_row([
            ("＋ Yeni Yük Ata", self._open_assign),
            ("⇄ Yük Aktarımı", self._open_transfer),
            ("✕ Tüm Yükleri Temizle", lambda: self._clear_all(project, poly, area)),
        ])

        # 1. Tanımlı Alan / Poligon Yükleri
        self._header("Atanmış Alan / Poligon Yükleri")
        load_rows = self._collect_load_rows(project, poly, area)
        if load_rows:
            self._table(
                columns=["Kaynak", "Pattern", "Tip", "Yön", "Değer", "#", "Sil"],
                rows=load_rows,
                on_cell_click=lambda r, c: self._on_delete_load(project, poly, area, r, c),
                height=190.0,
                action_col=6,
            )
        else:
            self._text("Bu elemana atanmış yük kaydı yok.")

        # 2. Çubuklara Dağıtılacak Yük Önizlemesi (AreaToFrame)
        if poly is not None:
            self._header("Çubuklara Dağıtılacak Yük Özeti (Önizleme)")
            transfer_rows = self._collect_staged_frame_rows(project, poly)
            if transfer_rows:
                self._table(
                    columns=["Çubuk ID", "Etiket", "Pattern", "Aralık", "q1 -> q2"],
                    rows=transfer_rows,
                    height=180.0,
                )
            else:
                self._text("Dağıtılacak çubuk yükü oluşmadı (bağlı çubuk veya yük kontrol edin).")

        if self._status:
            self._separator()
            self.status_line(self._status, "info")

    # ------------------------------------------------------------------
    # Veri Toplama
    # ------------------------------------------------------------------
    def _collect_load_rows(self, project, poly, area) -> list[list]:
        rows: list[list] = []
        if poly is not None and hasattr(project, "polygon_analysis_data"):
            ad = project.polygon_analysis_data(poly)
            for idx, ul in enumerate(getattr(ad, "assigned_loads", None) or []):
                rows.append([
                    "Polygon",
                    getattr(ul, "pattern_name", "-"),
                    "Uniform",
                    getattr(getattr(ul, "direction", None), "name", str(getattr(ul, "direction", "-"))),
                    f"{float(getattr(ul, 'value', 0.0)):.3f}",
                    str(idx),
                    "✕",
                ])

        if area is not None:
            for label, attr in _AREA_ATTRS:
                for idx, item in enumerate(getattr(area, attr, None) or []):
                    val = getattr(item, "value", getattr(item, "pressure", getattr(item, "cp", 0.0)))
                    d_obj = getattr(item, "direction", None)
                    d_txt = getattr(d_obj, "name", f"Face {getattr(item, 'face', '-')}")
                    rows.append([
                        "Area",
                        getattr(item, "pattern_name", "-"),
                        label,
                        d_txt,
                        f"{float(val or 0.0):.3f}",
                        str(idx),
                        "✕",
                    ])
        return rows

    def _collect_staged_frame_rows(self, project, poly) -> list[list]:
        mm = getattr(project, "math_model", None)
        frames = getattr(mm, "frames", {}) or {}
        try:
            batch = AreaToFrame(project).stage_area_loads(poly)
        except Exception as exc:
            self._status = f"Önizleme hesaplanamadı: {exc}"
            return []

        staged = getattr(batch, "staged_loads", batch) if batch is not None else {}
        if not isinstance(staged, dict):
            return []

        rows: list[list] = []
        for fid, load_list in sorted(staged.items(), key=lambda kv: int(kv[0])):
            fr = frames.get(int(fid))
            flabel = getattr(fr, "label", "") or f"F_{fid}"
            items = load_list if isinstance(load_list, (list, tuple)) else [load_list]
            for dload in items:
                pat = getattr(dload, "pattern_name", "-")
                for seg in getattr(dload, "segments", None) or []:
                    q_txt = (
                        f"{seg.q1:.3f}"
                        if abs(seg.q1 - seg.q2) < 1e-6
                        else f"{seg.q1:.3f} -> {seg.q2:.3f}"
                    )
                    rows.append([
                        str(fid),
                        flabel,
                        pat,
                        f"{seg.x1:.2f}..{seg.x2:.2f}",
                        q_txt,
                    ])
        return rows

    # ------------------------------------------------------------------
    # Silme & Navigasyon
    # ------------------------------------------------------------------
    def _on_delete_load(self, project, poly, area, row: list, col: int) -> None:
        if col != 6:
            return
        src, _, kind, _, _, idx_str, _ = row
        idx = int(idx_str)

        if src == "Polygon" and poly is not None:
            self._put(cmd.RemovePolygonAreaLoad(polygon_id=int(poly.unique_id), index=idx))
            self._status = f"Poligon yükü #{idx} silindi."
            return

        if src == "Area" and area is not None:
            attr_map = dict(_AREA_ATTRS)
            attr = attr_map.get(kind)
            if attr is None:
                return
            current = list(getattr(area, attr, None) or [])
            if not (0 <= idx < len(current)):
                return
            removed = current.pop(idx)
            setattr(area, attr, current)
            if hasattr(area, "mark_dirty"):
                area.mark_dirty()
            self._put(cmd.BulkUpdate(plans=[BulkPlan(
                element=area,
                before={attr: current + [removed]},
                after={attr: current},
            )]))
            self._status = f"Area {kind} yükü #{idx} silindi."

    def _clear_all(self, project, poly, area) -> None:
        if poly is not None and hasattr(project, "polygon_analysis_data"):
            ad = project.polygon_analysis_data(poly)
            count = len(getattr(ad, "assigned_loads", None) or [])
            for i in range(count - 1, -1, -1):
                self._put(cmd.RemovePolygonAreaLoad(polygon_id=int(poly.unique_id), index=i))

        if area is not None:
            before = {}
            after = {}
            for _, attr in _AREA_ATTRS:
                cur = list(getattr(area, attr, None) or [])
                if cur:
                    before[attr] = cur
                    after[attr] = []
                    setattr(area, attr, [])
            if before:
                if hasattr(area, "mark_dirty"):
                    area.mark_dirty()
                self._put(cmd.BulkUpdate(plans=[BulkPlan(element=area, before=before, after=after)]))

        self._status = "Tüm poligon/alan yükleri temizlendi."

    def _open_assign(self) -> None:
        self._put(cmd.OpenPanel(
            name="polygon_assign_load",
            kwargs={
                "polygon_id": self.polygon_id,
                "area_id": self.area_id,
                "target": self.target,
            },
        ))

    def _open_transfer(self) -> None:
        self._put(cmd.OpenPanel(
            name="polygon_frame_transfer",
            kwargs={
                "polygon_id": self.polygon_id,
                "area_id": self.area_id,
                "target": self.target,
            },
        ))