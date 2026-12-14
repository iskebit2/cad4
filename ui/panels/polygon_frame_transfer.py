# ui/panels/polygon_frame_transfer.py
from __future__ import annotations

from imgui_bundle import imgui

import app.commands as cmd
from tools.area_to_frame import AreaToFrame, TransferBatch
from ui.base.panel_base import PanelBase


def _iter_items(target):
    if target is None:
        return []
    if isinstance(target, (list, tuple, set)):
        return list(target)
    return [target]


def _resolve_poly_and_area(target, polygon_id: int, area_id: int, project):
    poly = None
    area = None
    for it in _iter_items(target):
        tname = type(it).__name__
        if tname == "Polygon":
            poly = it
            st = getattr(it, "structural_elem", None)
            if type(st).__name__ == "Area":
                area = st
        elif tname == "Area":
            area = it
            poly = getattr(it, "polygon", None)

    containers = [getattr(project, "scene", None), getattr(project, "math_model", None)]
    if poly is None and polygon_id:
        pid = int(polygon_id)
        for c in containers:
            polys = getattr(c, "polygons", None)
            if isinstance(polys, dict) and pid in polys:
                poly = polys[pid]
                break
    if area is None and area_id:
        aid = int(area_id)
        for c in containers:
            areas = getattr(c, "areas", None)
            if isinstance(areas, dict) and aid in areas:
                area = areas[aid]
                break
    if poly is None and area is not None:
        poly = getattr(area, "polygon", None)
    if area is None and poly is not None:
        st = getattr(poly, "structural_elem", None)
        if type(st).__name__ == "Area":
            area = st
    return poly, area


class PolygonFrameTransferPanel(PanelBase):
    panel_name = "polygon_frame_transfer"
    title = "Polygon Frame Transfer"
    context = ("project", "selection_polygons")
    desc = "Alan / Zone -> çubuk yük aktarımı önizlemesi ve uygulaması."
    width = 620
    height = 740

    def __init__(self, app=None, polygon_id: int = 0, area_id: int = 0, target=None, **kw):
        super().__init__(app=app, **kw)
        self.project = None
        self.selection_polygons = []
        self.polygon_id = int(polygon_id or 0)
        self.area_id = int(area_id or 0)
        self.target = _iter_items(target)
        self.batch: TransferBatch | None = None
        self._mode: str = "replace"
        self._error: str = ""
        self._status: str = ""

    def open(
        self,
        polygon_id: int = 0,
        area_id: int = 0,
        target=None,
        batch: TransferBatch | None = None,
        **kw,
    ) -> None:
        self.polygon_id = int(polygon_id or 0)
        self.area_id = int(area_id or 0)
        self.target = _iter_items(target)
        self._error = ""
        self._status = ""
        super().open(**kw)
        if isinstance(batch, TransferBatch):
            self.batch = batch
            m = str(getattr(batch, "mode", "replace") or "replace").lower()
            self._mode = m if m in ("add", "replace", "delete") else "replace"
        else:
            self.batch = None
            self._stage_from_area_loads()

    def _on_context_ready(self) -> None:
        if self.visible and self.batch is None:
            self._stage_from_area_loads()

    def _poly(self):
        project = self._resolve_project()
        effective_target = self.target or self.selection_polygons
        if not effective_target and not self.polygon_id and not self.area_id and self.app is not None:
            engine = getattr(self.app, "engine", None)
            sel_mgr = getattr(engine, "sel_mgr", None)
            if sel_mgr is not None and hasattr(sel_mgr, "get_selected"):
                effective_target = list(sel_mgr.get_selected())
        poly, area = _resolve_poly_and_area(
            effective_target, self.polygon_id, self.area_id, project
        )
        if poly is not None and not self.polygon_id:
            self.polygon_id = int(getattr(poly, "unique_id", 0))
        if area is not None and not self.area_id:
            self.area_id = int(getattr(area, "unique_id", 0))
        return poly

    def _stage_from_area_loads(self) -> None:
        project = self._resolve_project()
        poly = self._poly()
        if project is None or poly is None:
            self.batch = None
            return
        try:
            svc = AreaToFrame(project)
            ad = svc.analysis_data(poly)
            if not ad.associated_frame_ids and getattr(poly, "associated", None):
                ad.associated_frame_ids = sorted(int(x) for x in poly.associated)

            # Normal yönü tersse (Z < 0) 2D projeksiyon eksenlerinin tutarlı kalmasını sağla
            if hasattr(poly, "normal"):
                nrm = getattr(poly, "normal", None)
                if nrm is not None and len(nrm) >= 3 and float(nrm[2]) < -1e-6:
                    if hasattr(poly, "flip_normal"):
                        poly.flip_normal()

            self.batch = svc.stage_area_loads(poly)
            m = str(getattr(self.batch, "mode", "replace") or "replace").lower()
            self._mode = m if m in ("add", "replace", "delete") else "replace"
            self._error = ""
            if self.batch is None or self.batch.frame_count == 0:
                loads_cnt = len(getattr(ad, "assigned_loads", None) or ())
                assoc_cnt = len(getattr(ad, "associated_frame_ids", None) or ())
                self._status = (
                    f"Aktarım paketi boş (Atanmış yük: {loads_cnt}, Bağlı çubuk: {assoc_cnt}). "
                    "Dağıtım yönünü (ONE_WAY_U1 / U2 / TWO_WAY) ve bağlı çubukları kontrol edin."
                )
            else:
                self._status = ""
        except Exception as exc:
            self.batch = None
            self._error = f"Yük aktarım hesabı hatası: {exc}"

    def draw_content(self) -> None:
        project = self._resolve_project()
        poly = self._poly()
        if poly is None:
            self._text("Sahnede bir Polygon veya Area seçin.")
            return

        assoc = sorted(int(x) for x in (getattr(poly, "associated", None) or ()))
        zones = getattr(poly, "zone_children_by_direction", None) or {}
        dist = getattr(getattr(poly, "dist_type", None), "name", "-")

        self.section_label("Aktarım Özeti")
        self._info("Poligon", f"#{poly.unique_id} ({getattr(poly, 'label', '') or 'Poligon'})")
        self._info("Dağıtım Yönü", dist)
        self._info("Bağlı Çubuk", str(len(assoc)))
        self._info(
            "Zone Grupları",
            ", ".join(f"{d}:{len(v)}" for d, v in zones.items() if v) or "-",
        )

        self._button_row([
            ("↻ Alan Yüklerini Hesapla", self._stage_from_area_loads),
            ("⛓ Bağlı Çubuklar", lambda: self._put(cmd.OpenPanel(
                name="polygon_frame_assoc",
                kwargs={"polygon_id": int(poly.unique_id), "target": [poly]},
            ))),
            ("⚡ Yük Ata", lambda: self._put(cmd.OpenPanel(
                name="polygon_assign_load",
                kwargs={"polygon_id": int(poly.unique_id), "target": [poly]},
            ))),
        ])

        if zones:
            self._header("Zone Durumu")
            rows = []
            for d, items in zones.items():
                for z in items or []:
                    is_dict = isinstance(z, dict)
                    lbl = z.get("label", "-") if is_dict else getattr(z, "label", "-")
                    kind = z.get("kind", "-") if is_dict else getattr(z, "kind", "-")
                    skip = z.get("skip_transfer", False) if is_dict else getattr(z, "skip_transfer", False)
                    rows.append([
                        d,
                        lbl,
                        getattr(kind, "name", str(kind)),
                        "ATLANDI" if skip else "Aktarılır",
                    ])
            self._table(
                columns=["Yön", "Zone", "Kind", "Durum"],
                rows=rows,
                height=130.0,
            )

        self.draw_content_extra(project)

    def draw_content_extra(self, project=None) -> None:
        if project is None:
            project = self._resolve_project()
        if self._error:
            self.status_line(self._error, "error")
        if self._status:
            self.status_line(self._status, "warn")

        if not isinstance(self.batch, TransferBatch) or project is None:
            imgui.text_disabled("Aktarılacak hazırlanmış yük paketi yok.")
            return

        imgui.spacing()
        imgui.text_colored(imgui.ImVec4(0.5, 0.85, 1.0, 1.0), self.batch.source_label)
        imgui.text(
            f"Hedef Frame: {self.batch.frame_count} | "
            f"Toplam Segment: {self.batch.segment_count} | "
            f"Pattern: {', '.join(self.batch.pattern_names)}"
        )
        imgui.separator()

        if imgui.radio_button("Add (Mevcut yüklerin üstüne ekle)##ft_add", self._mode == "add"):
            self._mode = "add"
        if imgui.radio_button("Replace (Mevcut yükleri değiştir)##ft_rep", self._mode == "replace"):
            self._mode = "replace"
        if imgui.radio_button("Delete (İlgili pattern yüklerini sil)##ft_del", self._mode == "delete"):
            self._mode = "delete"

        imgui.spacing()
        loads_visible = bool(self.app and getattr(self.app, "get_loads_visible", lambda: False)())
        btn_label = "Yük Render Gizle##ft_rnd" if loads_visible else "Yükleri Render Et##ft_rnd"
        if imgui.button(btn_label, imgui.ImVec2(-1, 28)):
            self._put(cmd.ToggleLoadsVisible(not loads_visible))

        imgui.separator()
        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.scroll_y
        )
        if imgui.begin_table("##ft_preview_tbl", 4, flags, imgui.ImVec2(0, 220)):
            imgui.table_setup_column("Frame", imgui.TableColumnFlags_.width_fixed, 90)
            imgui.table_setup_column("Pattern", imgui.TableColumnFlags_.width_fixed, 110)
            imgui.table_setup_column("Eksen", imgui.TableColumnFlags_.width_fixed, 85)
            imgui.table_setup_column("Segment & Yük (q1 -> q2)", imgui.TableColumnFlags_.width_stretch)
            imgui.table_headers_row()

            mm = getattr(project, "math_model", None)
            frames = getattr(mm, "frames", {}) if mm is not None else {}
            for fid, pats in sorted(self.batch.staged_loads.items(), key=lambda kv: int(kv[0])):
                fr = frames.get(int(fid))
                fname = fr.label if fr and getattr(fr, "label", None) else f"#{fid}"
                iter_loads = (
                    pats.items()
                    if isinstance(pats, dict)
                    else [(getattr(dl, "pattern_name", "-"), dl) for dl in (pats or ())]
                )
                for key, dload in iter_loads:
                    pname = getattr(dload, "pattern_name", None) or (
                        key[0] if isinstance(key, tuple) else str(key)
                    )
                    segs = getattr(dload, "segments", None) or []
                    if segs:
                        s0 = segs[0]
                        q_summary = (
                            f"{len(segs)} seg ({s0.q1:.2f} -> {s0.q2:.2f})"
                            if len(segs) == 1
                            else f"{len(segs)} seg"
                        )
                    else:
                        q_summary = "0 seg"

                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    imgui.text(str(fname))
                    imgui.table_set_column_index(1)
                    imgui.text(str(pname))
                    imgui.table_set_column_index(2)
                    imgui.text(f"{dload.coord_sys} {dload.load_dir}")
                    imgui.table_set_column_index(3)
                    imgui.text(q_summary)
            imgui.end_table()

        imgui.spacing()
        if imgui.button("Apply##ft_apply", imgui.ImVec2(140, 32)):
            self.batch.mode = self._mode
            self._put(cmd.CommitFrameTransferBatch(self.batch))
            self._put(cmd.ToggleLoadsVisible(True))
            self._status = f"✓ {self.batch.frame_count} çubuğa ({self._mode}) yük aktarımı uygulandı."
        imgui.same_line()
        if imgui.button("Kapat##ft_cancel", imgui.ImVec2(140, 32)):
            self.close()