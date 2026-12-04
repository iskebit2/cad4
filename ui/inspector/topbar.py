# ui/inspector/topbar.py
from __future__ import annotations

import app.commands as cmd
from imgui_bundle import imgui
from assets.themes import ICONS


class TopBar:

    def __init__(self, inspector):
        self.inspector = inspector
        self._rep_dx = 1.0
        self._rep_dy = 0.0
        self._rep_dz = 0.0
        self._rep_count = 1
        self._link_prop = "LINK1"
        self._link_delete_original = True

    @property
    def app(self):
        return self.inspector.app

    @property
    def controller(self):
        return self.inspector.controller

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------
    def draw(self) -> None:
        io = imgui.get_io()
        if io.key_ctrl and imgui.is_key_pressed(imgui.Key.enter) and self.controller.is_dirty():
            self._on_apply()

        dirty = self.controller.is_dirty()
        has_sel = bool(self.controller.objects)
        has_frame = self._has_selected_type("Frame")

        imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(3, 3))
        try:
            self._btn("apply", ICONS.get("apply", "✔"), "Uygula (Ctrl+Enter)", self._on_apply, dirty)
            self._btn("cancel", ICONS.get("close", "✕"), "İptal", self._on_cancel, dirty)

            self._sep()

            self._btn("delete", ICONS.get("delete", "🗑"), "Seçilileri Sil (Delete)", self._on_delete, has_sel)
            self._btn("replicate", "📋", "Çoğalt…", self._on_replicate_popup, has_sel)
            self._btn("to_link", "⇄", "Frame → Link…", self._on_to_link_popup, has_frame)
            self._btn("hide", "👁", "Seçilileri Gizle", self._on_hide, has_sel)
            self._btn("show_all", "👁‍🗨", "Tümünü Göster", self._on_show_all, True)

            self._sep()

            self._btn("fit", "🎯", "Sahneye Sığdır", self._on_fit, True)
            self._btn("undo", ICONS.get("undo", "↶"), "Geri Al (Ctrl+Z)", self._on_undo, True)
            self._btn("redo", ICONS.get("redo", "↷"), "Yinele (Ctrl+Y)", self._on_redo, True)
        finally:
            imgui.new_line()
            imgui.pop_style_var(1)

        self._draw_popups()

    def _btn(self, key: str, icon: str, tip: str, fn, enabled: bool = True) -> None:
        if not enabled:
            imgui.begin_disabled()
        if imgui.button(f"{icon}##top_{key}", imgui.ImVec2(26, 26)):
            fn()
        if imgui.is_item_hovered():
            imgui.set_tooltip(tip)
        if not enabled:
            imgui.end_disabled()

        # Pencere genişliği yetiyorsa bir sonraki butonu yanına koy
        if imgui.get_content_region_avail().x > 30:
            imgui.same_line()

    def _sep(self) -> None:
        imgui.text_disabled("|")
        if imgui.get_content_region_avail().x > 30:
            imgui.same_line()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _has_selected_type(self, type_name: str) -> bool:
        return any(type(o).__name__ == type_name for o in self.controller.objects)

    def _selected_uids(self) -> list[int]:
        out = []
        for o in self.controller.objects:
            uid = getattr(o, "unique_id", None)
            if uid is not None:
                out.append(int(uid))
        return out

    # ------------------------------------------------------------------
    # Apply / Cancel
    # ------------------------------------------------------------------
    def _on_apply(self) -> None:
        if self.controller.apply():
            self.inspector.refresh()

    def _on_cancel(self) -> None:
        self.controller.cancel()
        self.inspector.refresh()

    # ------------------------------------------------------------------
    # Element actions
    # ------------------------------------------------------------------
    def _on_delete(self) -> None:
        if self.app:
            self.app.put_command(cmd.DeleteSelected())

    def _on_hide(self) -> None:
        uids = self._selected_uids()
        if self.app and uids:
            self.app.put_command(cmd.HideElements(uids=uids))

    def _on_show_all(self) -> None:
        if self.app:
            self.app.put_command(cmd.ShowAll())

    def _on_fit(self) -> None:
        if not self.app:
            return
        name = self._active_viewport_name()
        if not name:
            return
        self.app.put_command(cmd.ZoomExtents(target=name))

    def _active_viewport_name(self) -> str | None:
        ui = getattr(self.app, "ui", None)
        if ui is None:
            return None
        panels = getattr(ui, "_viewport_panels", None) or []
        for p in panels:
            if getattr(p, "is_hovered", lambda: False)() or getattr(p, "is_focused", lambda: False)():
                return p.viewport_name
        if panels:
            return panels[0].viewport_name
        return None

    def _on_undo(self) -> None:
        if self.app:
            self.app.put_command(cmd.Undo())

    def _on_redo(self) -> None:
        if self.app:
            self.app.put_command(cmd.Redo())

    # ------------------------------------------------------------------
    # Popups
    # ------------------------------------------------------------------
    def _on_replicate_popup(self) -> None:
        imgui.open_popup("##replicate_popup")

    def _on_to_link_popup(self) -> None:
        imgui.open_popup("##to_link_popup")

    def _draw_popups(self) -> None:
        self._draw_replicate_popup()
        self._draw_to_link_popup()

    def _draw_replicate_popup(self) -> None:
        if not imgui.begin_popup("##replicate_popup"):
            return
        imgui.text("Çoğalt")
        imgui.separator()
        imgui.set_next_item_width(140)
        _, self._rep_dx = imgui.input_float("ΔX", self._rep_dx, step=0.1, format="%.3f")
        imgui.set_next_item_width(140)
        _, self._rep_dy = imgui.input_float("ΔY", self._rep_dy, step=0.1, format="%.3f")
        imgui.set_next_item_width(140)
        _, self._rep_dz = imgui.input_float("ΔZ", self._rep_dz, step=0.1, format="%.3f")
        imgui.set_next_item_width(140)
        _, self._rep_count = imgui.input_int("Adet", self._rep_count)
        if self._rep_count < 1:
            self._rep_count = 1
        imgui.separator()
        col_w = (imgui.get_content_region_avail().x - imgui.get_style().item_spacing.x) * 0.5
        if imgui.button("Uygula", imgui.ImVec2(col_w, 0)):
            self.app.put_command(cmd.ReplicateSelected(
                dx=float(self._rep_dx),
                dy=float(self._rep_dy),
                dz=float(self._rep_dz),
                count=int(self._rep_count),
            ))
            imgui.close_current_popup()
        imgui.same_line()
        if imgui.button("İptal", imgui.ImVec2(col_w, 0)):
            imgui.close_current_popup()
        imgui.end_popup()

    def _draw_to_link_popup(self) -> None:
        if not imgui.begin_popup("##to_link_popup"):
            return
        imgui.text("Frame → Link")
        imgui.separator()
        imgui.set_next_item_width(180)
        _, self._link_prop = imgui.input_text("Link Prop", self._link_prop)
        _, self._link_delete_original = imgui.checkbox("Orijinali Sil", self._link_delete_original)
        imgui.separator()
        col_w = (imgui.get_content_region_avail().x - imgui.get_style().item_spacing.x) * 0.5
        if imgui.button("Dönüştür", imgui.ImVec2(col_w, 0)):
            self.app.put_command(cmd.ConvertFramesToLinks(
                link_prop_name=self._link_prop or "LINK1",
                delete_original=bool(self._link_delete_original),
            ))
            imgui.close_current_popup()
        imgui.same_line()
        if imgui.button("İptal", imgui.ImVec2(col_w, 0)):
            imgui.close_current_popup()
        imgui.end_popup()