# ui/panels/plane_manager_panel.py
from typing import Optional, Dict, Any
from imgui_bundle import imgui
import app.commands as cmd
from app.settings.categories import Category
from ui.base.panel_base import PanelBase


class PlaneManagerPanel(PanelBase):
    panel_name = "plane_manager_panel"
    title = "Plane Manager"
    category = Category.VIEW
    quick = True
    icon = "▱"
    context = ("app",)

    def __init__(self, app=None, **overrides) -> None:
        super().__init__(app=app, **overrides)

        # UI üzerinde bekleyen (henüz Apply edilmemiş) geçici taslak state
        self._selected_plane_id: Optional[str] = None
        self._draft_data: Dict[str, Any] = {}
        self._is_dirty: bool = False

    def _sync_draft_from_model(self, plane_id: str) -> None:
        """Seçili düzlemin güncel verilerini yerel UI taslağına kopyalar."""
        plane = self._plane_service.get_plane(plane_id)
        if not plane:
            self._selected_plane_id = None
            self._draft_data.clear()
            self._is_dirty = False
            return

        self._selected_plane_id = plane_id
        self._draft_data = {
            "name": plane.name,
            "origin": list(plane.origin),
            "normal": list(plane.normal),
            "visible": plane.visible,
            "locked": plane.locked,
        }
        self._is_dirty = False

    def on_render(self) -> None:
        planes = self._plane_service.get_all_planes()

        # Üst Araç Çubuğu: Yeni Düzlem Ekleme & Aktif UCS Atama
        if imgui.button("+ New Plane"):
            self._command_queue.push(cmd.CreatePlaneCommand())

        imgui.same_line()
        can_set_ucs = self._selected_plane_id is not None
        if not can_set_ucs:
            imgui.begin_disabled()
        if imgui.button("Set Active UCS"):
            self._command_queue.push(cmd.SetActiveUCSCommand(plane_id=self._selected_plane_id))
        if not can_set_ucs:
            imgui.end_disabled()

        imgui.separator()

        # Sol/Üst Liste: Mevcut Düzlemler
        active_ucs_id = self._plane_service.get_active_ucs_id()
        if imgui.begin_child("##plane_list", size=(0, 160), border=True):
            for plane in planes:
                is_selected = (plane.id == self._selected_plane_id)
                prefix = "[UCS] " if plane.id == active_ucs_id else ""
                label = f"{prefix}{plane.name}##{plane.id}"

                clicked, _ = imgui.selectable(label, is_selected)
                if clicked and not is_selected:
                    self._sync_draft_from_model(plane.id)

            imgui.end_child()

        imgui.separator()

        # Alt Detay / Düzenleme Alanı (Tamamen _draft_data üzerinden çalışır)
        if self._selected_plane_id and self._draft_data:
            self._render_inspector()
        else:
            imgui.text_disabled("Düzenlemek için listeden bir düzlem seçin.")

    def _render_inspector(self) -> None:
        changed_name, new_name = imgui.input_text("Name", self._draft_data["name"])
        if changed_name:
            self._draft_data["name"] = new_name
            self._is_dirty = True

        changed_orig, new_orig = imgui.input_float3("Origin", self._draft_data["origin"])
        if changed_orig:
            self._draft_data["origin"] = list(new_orig)
            self._is_dirty = True

        changed_norm, new_norm = imgui.input_float3("Normal", self._draft_data["normal"])
        if changed_norm:
            self._draft_data["normal"] = list(new_norm)
            self._is_dirty = True

        changed_vis, new_vis = imgui.checkbox("Visible", self._draft_data["visible"])
        if changed_vis:
            self._draft_data["visible"] = new_vis
            self._is_dirty = True

        imgui.same_line()
        changed_lock, new_lock = imgui.checkbox("Locked", self._draft_data["locked"])
        if changed_lock:
            self._draft_data["locked"] = new_lock
            self._is_dirty = True

        imgui.spacing()

        # Açık Kullanıcı Onayı (Apply / Revert) ve Silme
        if not self._is_dirty:
            imgui.begin_disabled()

        if imgui.button("Apply"):
            self._command_queue.push(
                cmd.UpdatePlaneCommand(
                    plane_id=self._selected_plane_id,
                    payload=dict(self._draft_data),
                )
            )
            self._is_dirty = False

        imgui.same_line()
        if imgui.button("Revert"):
            self._sync_draft_from_model(self._selected_plane_id)

        if not self._is_dirty:
            imgui.end_disabled()

        imgui.same_line()
        if imgui.button("Delete"):
            self._command_queue.push(cmd.DeletePlaneCommand(plane_id=self._selected_plane_id))
            self._selected_plane_id = None
            self._draft_data.clear()
            self._is_dirty = False