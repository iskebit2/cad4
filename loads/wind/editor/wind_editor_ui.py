# cad4/loads/wind/editor/wind_editor_ui.py
from __future__ import annotations

from typing import Any

import numpy as np
from imgui_bundle import imgui

from app.settings.categories import Category
from tools.wind_scene_adapter import WindSceneAdapter
from ui.base.panel_base import PanelBase

from loads.wind.editor.camera import Camera
from loads.wind.editor.editor import EditorState, ZoneEditor
from loads.wind.editor.history import ZoneHistory
from loads.wind.editor.renderer_imgui import draw_zones


# ============================================================================
# Yön sabitleri
# ============================================================================

DIRECTIONS: dict[str, tuple[float, float, float]] = {
    "X+": (1.0, 0.0, 0.0),
    "Y+": (0.0, 1.0, 0.0),
    "X-": (-1.0, 0.0, 0.0),
    "Y-": (0.0, -1.0, 0.0),
}


def poly_area_3d(coords) -> float:
    pts = np.asarray(coords, dtype=float)
    if len(pts) > 1 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    if len(pts) < 3:
        return 0.0
    total = np.zeros(3, dtype=float)
    p0 = pts[0]
    for i in range(1, len(pts) - 1):
        total += np.cross(pts[i] - p0, pts[i + 1] - p0)
    return 0.5 * float(np.linalg.norm(total))


# ============================================================================
# Ana UI
# ============================================================================

class ZoneEditorUI(PanelBase):
    panel_name = "zone_editor_ui"
    title = "Wind Zone Editor"
    category = Category.TOOLS

    width = 1200
    height = 760

    def __init__(self, app: Any = None, **overrides: Any) -> None:
        super().__init__(app=app, **overrides)

        # Proje durumu
        self._project_loaded = False
        self._loaded_project = None
        self._polygons: list[Any] = []
        self._polygon_labels: list[str] = []
        self._selected_polygon_idxs: set[int] = set()

        # Analiz girdileri
        self._points: dict[str, list[float]] = {}
        self._polygons_dict: dict[str, list[str]] = {}
        self._wind_config: dict[str, Any] = {}

        # Analiz sonucu
        self._zones: list[Any] = []
        self._engine_data: dict[str, Any] = {}
        self._result_dir_key: str = "X+"
        self._analyzed_directions: dict[str, dict[str, Any]] = {}

        # Editör durumu
        self._editor: ZoneEditor | None = None
        self._camera = Camera()
        self._state = EditorState()
        self._history = ZoneHistory()

        # Viewport
        self.viewport_width = 800
        self.viewport_height = 600
        self._viewport_rect_min = (0.0, 0.0)
        self._viewport_rect_max = (0.0, 0.0)
        self._viewport_hovered = False

        # Mouse
        self._orbit_active = False
        self._pan_active = False
        self._vertex_drag_active = False
        self._last_mouse = (0.0, 0.0)

        # Status
        self._status = ""
        self._error = ""

    def run_analysis(self, dir_key: str):
        """Seçili polygonlar için verilen yönde analiz çalıştırır."""
        if not self._selected_polygon_idxs:
            self._error = "En az bir polygon seçin"
            return

        proj = self._resolve_project()
        if proj is None:
            self._error = "Proje yok"
            return

        selected_polys = [
            self._polygons[i] for i in sorted(self._selected_polygon_idxs)
        ]

        try:
            points, polygons_dict, wind_config = (
                WindSceneAdapter.build_inputs_for_polygons(proj, selected_polys)
            )
            self._points = points
            self._polygons_dict = polygons_dict
            self._wind_config = wind_config

            w_dir = DIRECTIONS[dir_key]
            zones, engine_data = WindSceneAdapter.analyze(
                points, polygons_dict, wind_config, w_dir,
            )

            WindSceneAdapter.store_zones(
                proj, dir_key, zones, engine_data, w_dir,
            )

            self._zones = zones
            self._engine_data = engine_data
            self._result_dir_key = dir_key

            self._editor = ZoneEditor(zones, project=proj)
            self._editor.state.active_direction = dir_key
            self._camera = self._editor.camera
            self._state = self._editor.state
            self._history = self._editor.history

            self._analyzed_directions[dir_key] = {
                "zones": zones,
                "engine_data": engine_data,
            }

            self._error = ""
            self._status = (
                f"{dir_key}: {len(zones)} zone | "
                f"q_p={engine_data['q_p']:.4f} kN/m² | "
                f"z_ref={engine_data['z_ref']:.3f} m | "
                f"e={engine_data['e']:.3f} m"
            )
        except Exception as e:
            self._error = f"Analiz hatası: {e}"
            self._status = ""

    def _select_direction(self, dir_key: str):
        if dir_key in self._analyzed_directions:
            data = self._analyzed_directions[dir_key]
            self._zones = data["zones"]
            self._engine_data = data["engine_data"]
            self._result_dir_key = dir_key
            if self._editor is not None:
                self._editor.zones = [self._editor._copy(z) for z in self._zones]
                self._editor.state.active_direction = dir_key
            self._status = f"{dir_key} sonuçları yüklendi"
        else:
            self._result_dir_key = dir_key
            self._status = f"Yön {dir_key} seçildi — Calc'a basın"
        
    def draw_content(self):
        self._ensure_project_loaded()

        avail = imgui.get_content_region_avail()
        panel_width = 320
        vw = max(200, int(avail.x - panel_width - 8))
        vh = max(200, int(avail.y))
        self.viewport_width = vw
        self.viewport_height = vh

        imgui.begin_child("##viewport", (vw, vh), True)
        self._draw_viewport(vw, vh)
        imgui.end_child()

        imgui.same_line()

        imgui.begin_child("##control_panel", (panel_width, vh), True)
        self._draw_control_panel()
        imgui.end_child()


    def _ensure_project_loaded(self):
        """Projeyi yükler — sadece ilk açılışta veya proje değiştiyse."""
        proj = self._resolve_project()
        if proj is None:
            self._error = "Proje yüklenemedi"
            return

        if proj is self._loaded_project and self._project_loaded:
            return

        self._loaded_project = proj
        self.load_project()


    def load_project(self):
        """Aktif projeden polygon listesini okur. Seçim sıfırlanır."""
        proj = self._resolve_project()
        if proj is None:
            self._error = "Proje yüklenemedi"
            return

        mm = proj.math_model
        self._polygons = list(mm.polygons.values())
        self._polygon_labels = []
        for poly in self._polygons:
            lbl = getattr(poly, "label", None) or f"Poly-{getattr(poly, 'unique_id', '?')}"
            ptype = getattr(poly, "poly_type", None)
            npts = len(getattr(poly, "points", None) or [])
            self._polygon_labels.append(f"{lbl} | {ptype} | {npts} nokta")

        self._selected_polygon_idxs = set()
        self._zones = []
        self._engine_data = {}
        self._editor = None
        self._analyzed_directions.clear()
        self._project_loaded = True
        self._status = f"{len(self._polygons)} polygon yüklendi"
        self._error = ""
        
    def _draw_viewport(self, vw: int, vh: int):
        draw_list = imgui.get_window_draw_list()

        rect_min = imgui.get_cursor_screen_pos()
        rect_max = imgui.ImVec2(rect_min.x + vw, rect_min.y + vh)
        self._viewport_rect_min = (rect_min.x, rect_min.y)
        self._viewport_rect_max = (rect_max.x, rect_max.y)
        self._viewport_hovered = imgui.is_mouse_hovering_rect(rect_min, rect_max)

        if self._zones:
            if self._editor is not None:
                draw_zones(
                    draw_list=draw_list,
                    camera=self._camera,
                    zones=self._editor.zones,
                    width=vw, height=vh,
                    selected_idx=self._editor.state.selected_zone_idx,
                    hover_idx=self._editor.state.hover_zone_idx,
                    show_labels=self._editor.state.show_labels,
                    show_vertices=self._editor.state.show_vertices,
                    offset_x=rect_min.x,
                    offset_y=rect_min.y,
                )
            else:
                draw_zones(
                    draw_list=draw_list,
                    camera=self._camera,
                    zones=self._zones,
                    width=vw, height=vh,
                    selected_idx=None,
                    hover_idx=None,
                    show_labels=True,
                    show_vertices=False,
                    offset_x=rect_min.x,
                    offset_y=rect_min.y,
                )
        else:
            text = "Henüz analiz yok — polygon seçip Calc'a basın"
            if self._error:
                text = self._error
            draw_list.add_text(
                imgui.ImVec2(rect_min.x + 20, rect_min.y + 20),
                imgui.IM_COL32(120, 120, 120, 255),
                text,
            )

        if self._viewport_hovered and self._editor is not None:
            self._handle_mouse(vw, vh)

        imgui.invisible_button("##viewport_interact", (vw, vh))

    def _handle_mouse(self, vw: int, vh: int):
        mouse = imgui.get_mouse_pos()
        mx = mouse.x - self._viewport_rect_min[0]
        my = mouse.y - self._viewport_rect_min[1]

        editor = self._editor
        if editor is None:
            return

        if imgui.is_mouse_clicked(imgui.MouseButton_.left):
            if editor.state.edit_mode == "move_vertex":
                self._vertex_drag_active = True
            editor.click(mx, my, vw, vh)

        if self._vertex_drag_active and imgui.is_mouse_down(imgui.MouseButton_.left):
            editor.drag_vertex(mx, my, vw, vh)

        if imgui.is_mouse_released(imgui.MouseButton_.left):
            self._vertex_drag_active = False

        if imgui.is_mouse_clicked(imgui.MouseButton_.right):
            self._orbit_active = True
            self._last_mouse = (mx, my)

        if self._orbit_active and imgui.is_mouse_down(imgui.MouseButton_.right):
            dx = mx - self._last_mouse[0]
            dy = my - self._last_mouse[1]
            self._camera.orbit(dx, dy)
            self._last_mouse = (mx, my)

        if imgui.is_mouse_released(imgui.MouseButton_.right):
            self._orbit_active = False

        if imgui.is_mouse_clicked(imgui.MouseButton_.middle):
            self._pan_active = True
            self._last_mouse = (mx, my)

        if self._pan_active and imgui.is_mouse_down(imgui.MouseButton_.middle):
            dx = mx - self._last_mouse[0]
            dy = my - self._last_mouse[1]
            self._camera.pan(dx, dy, vw, vh)
            self._last_mouse = (mx, my)

        if imgui.is_mouse_released(imgui.MouseButton_.middle):
            self._pan_active = False

        if not (self._orbit_active or self._pan_active or self._vertex_drag_active):
            editor.hover(mx, my, vw, vh)

        wheel = imgui.get_io().mouse_wheel
        if abs(wheel) > 1e-6:
            self._camera.zoom(wheel)

    # ------------------------------------------------------------------
    # Kontrol paneli — PanelBase yardımcıları ile
    # ------------------------------------------------------------------

    def _draw_control_panel(self):
        # ------------------------------------------------------------------
        # 1. Polygon listesi
        # ------------------------------------------------------------------
        self._header(f"Polygonlar ({len(self._polygons)})")

        if not self._polygons:
            self.status_line("Polygon yok", "warn")
        else:
            list_height = min(220, len(self._polygons) * 22 + 10)
            imgui.begin_child("##polygon_list", (0, list_height), True)
            for i, lbl in enumerate(self._polygon_labels):
                is_selected = (i in self._selected_polygon_idxs)
                if imgui.selectable(lbl, is_selected)[0]:
                    if is_selected:
                        self._selected_polygon_idxs.discard(i)
                    else:
                        self._selected_polygon_idxs.add(i)
            imgui.end_child()

            self._info("Seçili", f"{len(self._selected_polygon_idxs)} / {len(self._polygons)}")
            self._button_row([
                ("Tümünü Seç", lambda: self._selected_polygon_idxs.update(range(len(self._polygons)))),
                ("Temizle", lambda: self._selected_polygon_idxs.clear()),
            ])

        self._separator()

        # ------------------------------------------------------------------
        # 2. Yön seçici
        # ------------------------------------------------------------------
        self.section_label("Rüzgar Yönü")
        dir_items = list(DIRECTIONS.keys())
        self._combo(
            "Yön",
            dir_items,
            self._result_dir_key,
            on_change=self._select_direction,
        )

        self._separator()

        # ------------------------------------------------------------------
        # 3. Calc + Temizle
        # ------------------------------------------------------------------
        if self.action_button("Calc", width=120):
            self.run_analysis(self._result_dir_key)

        imgui.same_line()
        if self.action_button("Temizle##clear_results", width=100):
            self._zones = []
            self._engine_data = {}
            self._editor = None
            self._analyzed_directions.clear()
            self._status = "Sonuçlar temizlendi"

        self._separator()

        # ------------------------------------------------------------------
        # 4. Sonuç paneli
        # ------------------------------------------------------------------
        if self._engine_data:
            self._header("Sonuç")
            ed = self._engine_data
            self._info("q_p", f"{ed['q_p']:.4f} kN/m²")
            self._info("q_b", f"{ed['q_b']:.4f} kN/m²")
            self._info("z_ref", f"{ed['z_ref']:.3f} m")
            self._info("e", f"{ed['e']:.3f} m")
            self._info("Zone", str(len(self._zones)))

            self._header("Zone Listesi")

            if self._zones:
                proj = self._resolve_project()
                to_m = WindSceneAdapter._length_scale(
                    WindSceneAdapter._project_unit_system(proj),
                    WindSceneAdapter.WIND_UNIT_SYSTEM,
                )

                rows = []
                for i, z in enumerate(self._zones):
                    area_m2 = poly_area_3d(z.coords) * (to_m ** 2)
                    rows.append([
                        z.label,
                        str(getattr(z, "surface", "-")),
                        f"({z.cpe10[0]:+.2f},{z.cpe10[1]:+.2f})",
                        f"({z.cpe1[0]:+.2f},{z.cpe1[1]:+.2f})",
                        f"{area_m2:.2f}",
                    ])

                def on_zone_click(row, _ci):
                    # row[0] = label → index bul
                    for i, z in enumerate(self._zones):
                        if z.label == row[0]:
                            if self._editor is not None:
                                self._editor.state.selected_zone_idx = i
                            break

                self._table(
                    columns=["Zone", "Yüzey", "CPE10", "CPE1", "Alan m²"],
                    rows=rows,
                    on_cell_click=on_zone_click,
                    height=180,
                )
            else:
                self.status_line("Zone üretilmedi", "warn")
        else:
            self.status_line("Henüz sonuç yok", "info")

        self._separator()

        # ------------------------------------------------------------------
        # 5. Edit modu (editör varsa)
        # ------------------------------------------------------------------
        if self._editor is not None:
            self._header("Edit Modu")
            self._combo(
                "Mod",
                ["select", "move_vertex", "split"],
                self._editor.state.edit_mode,
                on_change=lambda v: setattr(self._editor.state, "edit_mode", v),
            )
            self._checkbox(
                "Label göster",
                self._editor.state.show_labels,
                on_change=lambda v: setattr(self._editor.state, "show_labels", v),
            )
            self._checkbox(
                "Vertex göster",
                self._editor.state.show_vertices,
                on_change=lambda v: setattr(self._editor.state, "show_vertices", v),
            )

            self._separator()

            # Seçili zone detayı
            sel_idx = self._editor.state.selected_zone_idx
            if sel_idx is not None and sel_idx < len(self._editor.zones):
                z = self._editor.zones[sel_idx]
                kind_name = z.kind.name if hasattr(z.kind, "name") else str(z.kind)

                self._header("Seçili Zone")
                self._info("Label", z.label)
                self._info("Surface", z.surface)
                self._info("Table", z.table_type)
                self._info("Kind", kind_name)
                self._info("Pitch", f"{z.pitch:.2f}°")

                self._text_input(
                    "Yeni Label",
                    z.label,
                    on_change=lambda v: self._editor.change_selected_label(v),
                )

                self._button_row([
                    ("Undo", lambda: self._editor.undo()),
                    ("Redo", lambda: self._editor.redo()),
                ])

            self._separator()

            # LoadManager'a yaz
            if self.action_button("LoadManager'a Yaz", width=200):
                try:
                    proj = self._resolve_project()
                    WindSceneAdapter.store_zones(
                        proj,
                        self._result_dir_key,
                        self._editor.zones,
                        self._engine_data,
                        DIRECTIONS[self._result_dir_key],
                    )
                    self._status = f"{len(self._editor.zones)} zone LoadManager'a yazıldı"
                except Exception as e:
                    self._error = f"Yazma hatası: {e}"

        # ------------------------------------------------------------------
        # 6. Status / error
        # ------------------------------------------------------------------
        self._separator()
        if self._error:
            self.status_line(self._error, "error")
        if self._status:
            self.status_line(self._status, "info")