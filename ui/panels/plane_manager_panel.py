# ui/panels/plane_manager_panel.py
from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

import app.commands as cmd
from app.services.viewport_services import VolumeClipMode
from app.settings.categories import Category
from domain.plane import Plane
from ui.base.panel_base import PanelBase

_FILTER_MODES = ["intersect", "strict", "clip"]


class PlaneManagerPanel(PanelBase):
    panel_name = "plane_manager"
    title = "Çalışma Düzlemleri (Plane Manager)"
    category = Category.VIEW
    quick = True
    icon = "⊡"
    context = ("project",)
    uses_draft = False
    show_apply_bar = False
    width = 760
    height = 500
    pos_first_use = (320.0, 90.0)

    def __init__(self, app=None, **overrides):
        self._selected_id: str | None = None
        self._target_vp_idx: int = 0
        self._apply_as_2d: bool = True
        self._status_text: str = ""
        super().__init__(app=app, **overrides)

    # ------------------------------------------------------------------
    # Servis & Veri Erişimi
    # ------------------------------------------------------------------
    def _plane_service(self):
        return getattr(self.app, "plane_service", None)

    def _planes(self) -> list[Plane]:
        svc = self._plane_service()
        if svc is not None:
            return list(svc.all())
        proj = getattr(self.app, "current_project", None)
        planes = getattr(proj, "planes", None) if proj is not None else None
        return list(planes.values()) if isinstance(planes, dict) else []

    def _selected_plane(self, planes: list[Plane]) -> Plane | None:
        if not planes:
            self._selected_id = None
            return None
        if self._selected_id:
            for pl in planes:
                if pl.plane_id == self._selected_id:
                    return pl
        svc = self._plane_service()
        active = svc.active if svc is not None else None
        if active is not None and any(p.plane_id == active.plane_id for p in planes):
            self._selected_id = active.plane_id
            return active
        self._selected_id = planes[0].plane_id
        return planes[0]

    def _viewport_names(self) -> list[str]:
        vm = getattr(self.app, "viewport_manager", None)
        if vm is None or not getattr(vm, "viewports", None):
            return ["(Aktif Viewport)"]
        return list(vm.viewports.keys())

    # ------------------------------------------------------------------
    # Ana Çizim
    # ------------------------------------------------------------------
    def draw_content(self) -> None:
        svc = self._plane_service()
        if svc is None:
            imgui.text_colored(imgui.ImVec4(0.95, 0.55, 0.4, 1.0), "PlaneService bağlı değil.")
            return

        planes = self._planes()
        selected = self._selected_plane(planes)

        # Üst Hızlı Oluşturma Çubuğu
        self._draw_creation_toolbar(svc)
        imgui.separator()

        avail = imgui.get_content_region_avail()
        footer_h = 26.0 if self._status_text else 4.0
        body_h = max(180.0, avail.y - footer_h)

        # SOL SÜTUN: Plane Listesi
        imgui.begin_child("##pm_left", imgui.ImVec2(240, body_h), True)
        self._draw_plane_list(svc, planes, selected)
        imgui.end_child()

        imgui.same_line()

        # SAĞ SÜTUN: Seçili Plane Özellikleri (plane_schema uyumlu)
        imgui.begin_child("##pm_right", imgui.ImVec2(0, body_h), True)
        if selected is None:
            imgui.text_disabled("Listede düzlem yok. Yukarıdan yeni bir düzlem oluşturun.")
        else:
            self._draw_plane_inspector(svc, selected)
        imgui.end_child()

        if self._status_text:
            self.status_line(self._status_text, "info")

    # ------------------------------------------------------------------
    # Üst Araç Çubuğu
    # ------------------------------------------------------------------
    def _draw_creation_toolbar(self, svc) -> None:
        if imgui.button("+ XY"):
            pl = svc.create_plane(name=f"XY_{len(self._planes()) + 1}", origin=(0.0, 0.0, 0.0), normal=(0.0, 0.0, 1.0))
            self._selected_id = pl.plane_id
            self._status_text = f"Düzlem oluşturuldu: {pl.name}"

        imgui.same_line()
        if imgui.button("+ XZ"):
            pl = svc.create_plane(name=f"XZ_{len(self._planes()) + 1}", origin=(0.0, 0.0, 0.0), normal=(0.0, 1.0, 0.0))
            self._selected_id = pl.plane_id
            self._status_text = f"Düzlem oluşturuldu: {pl.name}"

        imgui.same_line()
        if imgui.button("+ YZ"):
            pl = svc.create_plane(name=f"YZ_{len(self._planes()) + 1}", origin=(0.0, 0.0, 0.0), normal=(1.0, 0.0, 0.0))
            self._selected_id = pl.plane_id
            self._status_text = f"Düzlem oluşturuldu: {pl.name}"

        imgui.same_line()
        if imgui.button("3 Nokta (3pt)") and self.app is not None:
            self.app.put_command(cmd.StartPlane3pt())
            self._status_text = "Sahneden 3 nokta seçin..."

        imgui.same_line()
        if imgui.button("2 Nokta + Z") and self.app is not None:
            self.app.put_command(cmd.StartPlane2ptZ())
            self._status_text = "Sahneden 2 nokta seçin..."

        imgui.same_line()
        if imgui.button("Elemandan Düzlem") and self.app is not None:
            self.app.put_command(cmd.ElementToPlane(activate=False))
            self._status_text = "Düzlem için Polygon, Area veya Frame seçin..."

    # ------------------------------------------------------------------
    # Sol Liste
    # ------------------------------------------------------------------
    def _draw_plane_list(self, svc, planes: list[Plane], selected: Plane | None) -> None:
        imgui.text_disabled(f"Düzlemler ({len(planes)})")
        imgui.separator()

        active_id = svc.active.plane_id if svc.active is not None else None
        list_h = max(100.0, imgui.get_content_region_avail().y - 34.0)

        imgui.begin_child("##pm_list_scroll", imgui.ImVec2(0, list_h), False)
        for pl in planes:
            is_sel = selected is not None and pl.plane_id == selected.plane_id
            is_act = pl.plane_id == active_id
            prefix = "★ " if is_act else "   "
            label = f"{prefix}{pl.name or pl.plane_id}##pl_{pl.plane_id}"
            clicked, _ = imgui.selectable(label, is_sel)
            if clicked:
                self._selected_id = pl.plane_id
        imgui.end_child()

        imgui.separator()
        can_del = selected is not None
        if not can_del:
            imgui.begin_disabled()
        if imgui.button("Seçili Düzlemi Sil", imgui.ImVec2(-1, 0)) and selected is not None:
            removed_name = selected.name
            svc.remove(selected.plane_id)
            self._selected_id = None
            self._status_text = f"Düzlem silindi: {removed_name}"
        if not can_del:
            imgui.end_disabled()

    # ------------------------------------------------------------------
    # Sağ Düzenleyici (plane_schema Alanları & Aksiyonları)
    # ------------------------------------------------------------------
    def _draw_plane_inspector(self, svc, pl: Plane) -> None:
        # 1) Üst Viewport Aksiyonları
        vp_names = self._viewport_names()
        if self._target_vp_idx >= len(vp_names):
            self._target_vp_idx = 0

        imgui.text("Hedef Viewport:")
        imgui.same_line()
        imgui.push_item_width(140)
        _, self._target_vp_idx = imgui.combo("##pm_vp_target", self._target_vp_idx, vp_names)
        imgui.pop_item_width()

        imgui.same_line()
        _, self._apply_as_2d = imgui.checkbox("2D Mod", self._apply_as_2d)

        imgui.same_line()
        if imgui.button("Viewport'a Uygula"):
            target = None if vp_names[self._target_vp_idx].startswith("(") else vp_names[self._target_vp_idx]
            if self.app is not None:
                self.app.put_command(
                    cmd.ApplyPlaneToViewport(
                        plane_id=pl.plane_id,
                        target=target,
                        is_2d=self._apply_as_2d,
                        refocus=True,
                    )
                )
            self._status_text = f"'{pl.name}' uygulandı -> {vp_names[self._target_vp_idx]}"

        imgui.same_line()
        if imgui.button("2D Düzlemde Aç") and self.app is not None:
            self.app.put_command(
                cmd.OpenPanel(
                    name="plane_2d_view",
                    kwargs={"plane": pl, "title": f"2D: {pl.name}"},
                )
            )

        imgui.separator()

        # 2) plane_schema Alanları: Çalışma Düzlemi (Plane)
        if imgui.collapsing_header("Çalışma Düzlemi (Plane)", imgui.TreeNodeFlags_.default_open):
            flags = imgui.TableFlags_.borders_inner_v | imgui.TableFlags_.sizing_stretch_prop
            if imgui.begin_table("##pm_props_tbl", 2, flags):
                imgui.table_setup_column("Alan", imgui.TableColumnFlags_.width_fixed, 150)
                imgui.table_setup_column("Değer", imgui.TableColumnFlags_.width_stretch)

                # Düzlem Adı
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text("Düzlem Adı")
                imgui.table_set_column_index(1)
                imgui.push_item_width(-1)
                ch_n, new_name = imgui.input_text("##pl_name", str(pl.name or ""), 128)
                imgui.pop_item_width()
                if ch_n and new_name.strip():
                    pl.name = new_name.strip()

                # Alt Derinlik (-N)
                vol = pl.volume
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text("Alt Derinlik (-N) [mm]")
                imgui.table_set_column_index(1)
                d_minus = float(vol.depth_minus or 0.0)
                imgui.push_item_width(-1)
                ch_dm, new_dm = imgui.input_float("##pl_dminus", d_minus, step=50.0, format="%.2f")
                imgui.pop_item_width()
                if ch_dm:
                    vol.depth_minus = max(0.0, float(new_dm))

                # Üst Derinlik (+N)
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text("Üst Derinlik (+N) [mm]")
                imgui.table_set_column_index(1)
                d_plus = float(vol.depth_plus or 0.0)
                imgui.push_item_width(-1)
                ch_dp, new_dp = imgui.input_float("##pl_dplus", d_plus, step=50.0, format="%.2f")
                imgui.pop_item_width()
                if ch_dp:
                    vol.depth_plus = max(0.0, float(new_dp))

                # Kesit Modu (filter_mode)
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text("Kesit Modu")
                imgui.table_set_column_index(1)
                raw_mode = getattr(pl, "filter_mode", None) or getattr(vol, "mode", VolumeClipMode.CLIP)
                mode_str = getattr(raw_mode, "value", str(raw_mode)).lower()
                m_idx = _FILTER_MODES.index(mode_str) if mode_str in _FILTER_MODES else 0
                imgui.push_item_width(-1)
                ch_m, new_m_idx = imgui.combo("##pl_fmode", m_idx, _FILTER_MODES)
                imgui.pop_item_width()
                if ch_m:
                    chosen = _FILTER_MODES[new_m_idx]
                    if hasattr(pl, "set_filter_mode"):
                        from data.enums import SectionFilterMode
                        for sm in SectionFilterMode:
                            if sm.value.lower() == chosen:
                                pl.set_filter_mode(sm)
                                break
                    for cm in VolumeClipMode:
                        if cm.value.lower() == chosen:
                            vol.mode = cm
                            break

                # Otomatik İlişkilendir & Görünürlük
                if hasattr(pl, "auto_assoc"):
                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    imgui.text("Otomatik İlişkilendir")
                    imgui.table_set_column_index(1)
                    ch_aa, new_aa = imgui.checkbox("##pl_auto_assoc", bool(pl.auto_assoc))
                    if ch_aa:
                        pl.auto_assoc = bool(new_aa)

                if hasattr(pl, "is_visible"):
                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    imgui.text("Sahne Önizleme Görünür")
                    imgui.table_set_column_index(1)
                    ch_vis, new_vis = imgui.checkbox("##pl_vis", bool(pl.is_visible))
                    if ch_vis:
                        pl.is_visible = bool(new_vis)

                imgui.end_table()

        # 3) UCS Koordinat Bilgisi (Salt Okunur Özet)
        if imgui.collapsing_header("UCS & Sınırlar", imgui.TreeNodeFlags_.default_open):
            ucs = pl.ucs
            o = tuple(float(v) for v in ucs.origin)
            u = tuple(float(v) for v in ucs.u)
            v = tuple(float(v) for v in ucs.v)
            n = tuple(float(v) for v in ucs.normal)
            imgui.text_disabled(f"Orijin : ({o[0]:.2f}, {o[1]:.2f}, {o[2]:.2f})")
            imgui.text_disabled(f"U Ekseni: ({u[0]:.3f}, {u[1]:.3f}, {u[2]:.3f})")
            imgui.text_disabled(f"V Ekseni: ({v[0]:.3f}, {v[1]:.3f}, {v[2]:.3f})")
            imgui.text_disabled(f"Normal  : ({n[0]:.3f}, {n[1]:.3f}, {n[2]:.3f})")

            vol = pl.volume
            if vol.u_min is not None and vol.u_max is not None:
                imgui.text_disabled(
                    f"UV Sınırları: U=[{vol.u_min:.1f}, {vol.u_max:.1f}], "
                    f"V=[{vol.v_min:.1f}, {vol.v_max:.1f}]"
                )
            if imgui.button("Sınırları Temizle (Sonsuz Düzlem)"):
                vol.u_min = None
                vol.u_max = None
                vol.v_min = None
                vol.v_max = None
                self._status_text = f"'{pl.name}' UV sınırları kaldırıldı."