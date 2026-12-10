# ui/panels/viewport_view_dialog.py
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from imgui_bundle import imgui

import app.commands as cmd
from assets.themes import ICONS
from tools.filter_query import ElementFilterQuery
from viewport.viewport import ViewUCS, VolumeClipMode

if TYPE_CHECKING:
    from app.cad_app import CadApp

B_SIZE = imgui.ImVec2(24, 22)


class ViewportViewDialog:
    panel_name = "viewport_view_dialog"
    title = "Viewport View Dialog"
    context = ("app",)
    default_width = 300.0
    default_height = 400.0
    default_pos = (20.0, 20.0)
    def __init__(self, app: "CadApp") -> None:
        self.app = app
        self.visible = False
        self._viewport_name: str | None = None

        # 0. Yeni Görünüm (Aks / Nokta)
        self._grid_axis_idx = 0
        self._grid_ordinate_idx = 0
        self._grid_custom_ordinate = 0.0
        self._grid_use_custom = False
        self._grid_depth_minus = 500.0
        self._grid_depth_plus = 500.0
        self._grid_is_2d = True

        self._pick_depth_minus = 1000.0
        self._pick_depth_plus = 1000.0
        self._pick_is_2d = True

        # 1. UCS & Plan
        self._ucs_preset = 0
        self._origin = [0.0, 0.0, 0.0]
        self._u_axis = [1.0, 0.0, 0.0]
        self._v_axis = [0.0, 1.0, 0.0]
        self._is_2d = False

        # 2. Hacim & Filtre
        self._use_uv_bounds = False
        self._u_min = -5000.0
        self._u_max = 5000.0
        self._v_min = -5000.0
        self._v_max = 5000.0

        self._use_depth = False
        self._depth_minus = 1000.0
        self._depth_plus = 1000.0
        self._clip_mode = VolumeClipMode.STRICT

        self._only_beams = False
        self._only_columns = False
        self._only_braces = False
        self._show_nodes = True
        self._show_areas = True
        self._show_links = True
        self._name_pattern = ""
        self._section_filter = ""
        self._material_filter = ""

        # 3. Katmanlar
        self._show_flags: dict[str, bool] = {}

    def open(self, viewport_name: str | None = None) -> None:
        vm = self.app.viewport_manager
        if vm is None:
            return
        vp = vm.get(viewport_name) if viewport_name else vm.active
        if vp is None:
            return
        self._viewport_name = vp.name
        self._load_from_viewport(vp)
        self.visible = True

    def _load_from_viewport(self, vp) -> None:
        ucs = vp.ucs
        self._ucs_preset = 0
        self._origin = [float(ucs.origin[0]), float(ucs.origin[1]), float(ucs.origin[2])]
        self._u_axis = [float(ucs.u[0]), float(ucs.u[1]), float(ucs.u[2])]
        self._v_axis = [float(ucs.v[0]), float(ucs.v[1]), float(ucs.v[2])]
        self._is_2d = bool(vp.is_2d)

        vol = vp.volume
        self._use_uv_bounds = None not in (vol.u_min, vol.u_max, vol.v_min, vol.v_max)
        self._u_min = float(vol.u_min) if vol.u_min is not None else -5000.0
        self._u_max = float(vol.u_max) if vol.u_max is not None else 5000.0
        self._v_min = float(vol.v_min) if vol.v_min is not None else -5000.0
        self._v_max = float(vol.v_max) if vol.v_max is not None else 5000.0

        self._use_depth = (vol.depth_minus is not None) or (vol.depth_plus is not None)
        self._depth_minus = float(vol.depth_minus) if vol.depth_minus is not None else 1000.0
        self._depth_plus = float(vol.depth_plus) if vol.depth_plus is not None else 1000.0
        self._clip_mode = vol.mode if vol.mode is not None else VolumeClipMode.STRICT

        eng = self.app.engine
        eng_show = getattr(eng, "show", None) if eng is not None else None
        self._show_flags = {k: bool(v) for k, v in eng_show.items()} if isinstance(eng_show, dict) else {}

        q: ElementFilterQuery | None = vp.element_filter
        if q is None or q.is_empty():
            self._only_beams = self._only_columns = self._only_braces = False
            self._show_nodes = self._show_areas = self._show_links = True
            self._name_pattern = self._section_filter = self._material_filter = ""
            return

        subs = q.structural_subtypes or set()
        self._only_beams = "beam" in subs
        self._only_columns = "column" in subs
        self._only_braces = "brace" in subs

        etypes = q.element_types or set()
        self._show_nodes = (not etypes) or ("Node" in etypes)
        self._show_areas = (not etypes) or ("Area" in etypes)
        self._show_links = (not etypes) or ("Link" in etypes)
        self._name_pattern = q.name_pattern or ""
        self._section_filter = ", ".join(sorted(q.sections)) if q.sections else ""
        self._material_filter = ", ".join(sorted(q.materials)) if q.materials else ""

    def _grid_axis_items(self) -> list[tuple[str, float]]:
        project = self.app.project_service.project
        grid = getattr(project, "grid", None) if project is not None else None
        if grid is None:
            return []
        axis = ("x", "y", "z")[self._grid_axis_idx]
        coords = list(getattr(grid, f"{axis}_coords", []) or [])
        labels = list(getattr(grid, f"{axis}_labels", []) or [])
        items: list[tuple[str, float]] = []
        for idx, val in enumerate(coords):
            lbl = str(labels[idx]) if idx < len(labels) and labels[idx] else f"{axis.upper()}={float(val):g}"
            items.append((f"{lbl} ({float(val):g})", float(val)))
        return items

    def draw(self) -> None:
        if not self.visible:
            return

        vm = self.app.viewport_manager
        vp = vm.get(self._viewport_name) if (vm and self._viewport_name) else (vm.active if vm else None)
        if vp is None:
            self.visible = False
            return

        imgui.set_next_window_size(imgui.ImVec2(440, 460), imgui.Cond_.first_use_ever)
        expanded, p_open = imgui.begin(f"UCS & Görünüm [{vp.name}]###vp_view_cfg", True)
        if not p_open:
            self.visible = False
            imgui.end()
            return
        if not expanded:
            imgui.end()
            return

        if imgui.begin_tab_bar("##vp_view_tabs"):
            if imgui.begin_tab_item("UCS / Plan")[0]:
                self._draw_ucs_tab(vp)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Yeni Görünüm")[0]:
                self._draw_new_vp_tab()
                imgui.end_tab_item()
            if imgui.begin_tab_item("Hacim & Filtre")[0]:
                self._draw_volume_filter_tab()
                imgui.end_tab_item()
            if imgui.begin_tab_item("Katmanlar")[0]:
                self._draw_layers_tab()
                imgui.end_tab_item()
            imgui.end_tab_bar()

        imgui.separator()
        if imgui.button(f'{ICONS["apply"]}##apply', B_SIZE):
            self._apply(vp)
            # self.visible = False
        imgui.same_line()
        if imgui.button(f'{ICONS["refresh"]}##refresh', B_SIZE):
            self._reset_limits(vp)

        imgui.end()

    def _draw_ucs_tab(self, vp) -> None:
        
        _, self._is_2d = imgui.checkbox("2D Plan Modu (Kapalıysa 3B / Iso)", self._is_2d)

        presets = ["Mevcut", "Global XY", "Global XZ", "Global YZ"]
        changed_preset, idx = imgui.combo("Düzlem", self._ucs_preset, presets)
        if changed_preset:
            self._ucs_preset = idx
            if idx == 1:
                self._origin = [0.0, 0.0, 0.0]
                self._u_axis = [1.0, 0.0, 0.0]
                self._v_axis = [0.0, 1.0, 0.0]
            elif idx == 2:
                self._origin = [0.0, 0.0, 0.0]
                self._u_axis = [1.0, 0.0, 0.0]
                self._v_axis = [0.0, 0.0, 1.0]
            elif idx == 3:
                self._origin = [0.0, 0.0, 0.0]
                self._u_axis = [0.0, 1.0, 0.0]
                self._v_axis = [0.0, 0.0, 1.0]

        if imgui.begin_table("##ucs_axes_tbl", 2, imgui.TableFlags_.sizing_stretch_same):
            imgui.table_setup_column("Eksen", imgui.TableColumnFlags_.width_fixed, 85.0)
            imgui.table_setup_column("Koordinat", imgui.TableColumnFlags_.width_stretch)

            for lbl, attr in (("Orijin", "_origin"), ("U Ekseni", "_u_axis"), ("V Ekseni", "_v_axis")):
                imgui.table_next_row()
                imgui.table_next_column()
                imgui.align_text_to_frame_padding()
                imgui.text(lbl)
                imgui.table_next_column()
                imgui.set_next_item_width(-1.0)
                _, val = imgui.input_float3(f"##{attr}", getattr(self, attr))
                setattr(self, attr, val)

            imgui.end_table()

        eng = self.app.engine
        sel_nodes = [
            e for e in (eng.sel_mgr.get_selected() if (eng and eng.sel_mgr) else ())
            if hasattr(e, "x") and hasattr(e, "y") and hasattr(e, "z")
        ]
        if sel_nodes:
            imgui.spacing()
            if imgui.small_button("Orijin <- Seçili Düğüm"):
                n0 = sel_nodes[0]
                self._origin = [float(n0.x), float(n0.y), float(n0.z)]
            if len(sel_nodes) >= 2:
                imgui.same_line()
                if imgui.small_button("2 Nokta + Z"):
                    n0, n1 = sel_nodes[0], sel_nodes[1]
                    ucs = ViewUCS.from_2_points_z_up((n0.x, n0.y, n0.z), (n1.x, n1.y, n1.z))
                    self._origin = list(map(float, ucs.origin))
                    self._u_axis = list(map(float, ucs.u))
                    self._v_axis = list(map(float, ucs.v))
            if len(sel_nodes) >= 3:
                imgui.same_line()
                if imgui.small_button("3 Nokta"):
                    n0, n1, n2 = sel_nodes[0], sel_nodes[1], sel_nodes[2]
                    ucs = ViewUCS.from_3_points((n0.x, n0.y, n0.z), (n1.x, n1.y, n1.z), (n2.x, n2.y, n2.z))
                    self._origin = list(map(float, ucs.origin))
                    self._u_axis = list(map(float, ucs.u))
                    self._v_axis = list(map(float, ucs.v))

    def _draw_new_vp_tab(self) -> None:
        axes = ["X (YZ)", "Y (XZ)", "Z (XY)"]
        changed_ax, ax_idx = imgui.combo("Aks Yönü##grid_vp_ax", self._grid_axis_idx, axes)
        if changed_ax:
            self._grid_axis_idx = ax_idx
            self._grid_ordinate_idx = 0

        items = self._grid_axis_items()
        _, self._grid_use_custom = imgui.checkbox("Özel Koordinat##grid_vp_cust", self._grid_use_custom)
        if not self._grid_use_custom and items:
            if self._grid_ordinate_idx >= len(items):
                self._grid_ordinate_idx = 0
            _, self._grid_ordinate_idx = imgui.combo("Aks / Kot##grid_vp_ord", self._grid_ordinate_idx, [it[0] for it in items])
        else:
            _, self._grid_custom_ordinate = imgui.drag_float("Koordinat##grid_vp_val", self._grid_custom_ordinate, 10.0)

        if imgui.begin_table("##grid_vp_tbl", 2, imgui.TableFlags_.sizing_stretch_same):
            imgui.table_next_row()
            imgui.table_next_column()
            _, self._grid_depth_minus = imgui.drag_float("Alt (-N)##grid_vp_dm", self._grid_depth_minus, 10.0, 0.0, 1e8)
            imgui.table_next_column()
            _, self._grid_depth_plus = imgui.drag_float("Üst (+N)##grid_vp_dp", self._grid_depth_plus, 10.0, 0.0, 1e8)
            imgui.end_table()

        _, self._grid_is_2d = imgui.checkbox("2D Plan Olarak Aç##grid_vp_2d", self._grid_is_2d)
        if imgui.button("Aks Görünümü Aç", imgui.ImVec2(150, 0)):
            axis = ("x", "y", "z")[self._grid_axis_idx]
            if not self._grid_use_custom and items:
                label_full, ordinate = items[self._grid_ordinate_idx]
                label = label_full.split(" (")[0]
            else:
                ordinate = float(self._grid_custom_ordinate)
                label = f"{axis.upper()}={ordinate:g}"
            self.app.put_command(
                cmd.OpenGridViewport(
                    axis=axis,
                    ordinate=ordinate,
                    label=label,
                    depth_minus=max(0.0, float(self._grid_depth_minus)),
                    depth_plus=max(0.0, float(self._grid_depth_plus)),
                    is_2d=bool(self._grid_is_2d),
                )
            )

        imgui.separator()
        if imgui.begin_table("##pick_vp_tbl", 2, imgui.TableFlags_.sizing_stretch_same):
            imgui.table_next_row()
            imgui.table_next_column()
            _, self._pick_depth_minus = imgui.drag_float("Alt (-N)##pick_vp_dm", self._pick_depth_minus, 10.0, 0.0, 1e8)
            imgui.table_next_column()
            _, self._pick_depth_plus = imgui.drag_float("Üst (+N)##pick_vp_dp", self._pick_depth_plus, 10.0, 0.0, 1e8)
            imgui.end_table()

        _, self._pick_is_2d = imgui.checkbox("2D Plan Olarak Aç##pick_vp_2d", self._pick_is_2d)
        for btn_lbl, mode_name in (("3 Pt", "3pt"), ("2 Pt + Z", "2pt_z"), ("Box", "box")):
            if imgui.button(btn_lbl, imgui.ImVec2(72, 0)):
                self.app.put_command(
                    cmd.StartViewportCreation(
                        mode=mode_name,
                        is_2d=bool(self._pick_is_2d),
                        depth_minus=max(0.0, float(self._pick_depth_minus)),
                        depth_plus=max(0.0, float(self._pick_depth_plus)),
                    )
                )
                # self.visible = False
            imgui.same_line()
        imgui.new_line()

    def _draw_volume_filter_tab(self) -> None:
        _, self._use_uv_bounds = imgui.checkbox("U / V Sınırları", self._use_uv_bounds)
        if self._use_uv_bounds and imgui.begin_table("##uv_tbl", 2, imgui.TableFlags_.sizing_stretch_same):
            imgui.table_next_row()
            imgui.table_next_column()
            _, self._u_min = imgui.drag_float("U Min", self._u_min, 10.0)
            imgui.table_next_column()
            _, self._u_max = imgui.drag_float("U Max", self._u_max, 10.0)
            imgui.table_next_row()
            imgui.table_next_column()
            _, self._v_min = imgui.drag_float("V Min", self._v_min, 10.0)
            imgui.table_next_column()
            _, self._v_max = imgui.drag_float("V Max", self._v_max, 10.0)
            imgui.end_table()

        _, self._use_depth = imgui.checkbox("Derinlik (-N / +N)", self._use_depth)
        if self._use_depth and imgui.begin_table("##depth_tbl", 2, imgui.TableFlags_.sizing_stretch_same):
            imgui.table_next_row()
            imgui.table_next_column()
            _, self._depth_minus = imgui.drag_float("Alt (-N)", self._depth_minus, 10.0, 0.0, 1e8)
            imgui.table_next_column()
            _, self._depth_plus = imgui.drag_float("Üst (+N)", self._depth_plus, 10.0, 0.0, 1e8)
            imgui.end_table()

        for mode, lbl in (
            (VolumeClipMode.STRICT, "Strict"),
            (VolumeClipMode.INTERSECT, "Intersect"),
            (VolumeClipMode.CLIP, "Clip"),
        ):
            if imgui.radio_button(lbl, self._clip_mode == mode):
                self._clip_mode = mode
            imgui.same_line()
        imgui.new_line()

        imgui.separator()
        if imgui.begin_table("##elem_type_tbl", 3, imgui.TableFlags_.sizing_stretch_same):
            imgui.table_next_row()
            for attr, lbl in (
                ("_only_beams", "Kiriş"),
                ("_only_columns", "Kolon"),
                ("_only_braces", "Çapraz"),
                ("_show_nodes", "Node"),
                ("_show_areas", "Area"),
                ("_show_links", "Link"),
            ):
                imgui.table_next_column()
                _, val = imgui.checkbox(lbl, getattr(self, attr))
                setattr(self, attr, val)
            imgui.end_table()

        _, self._name_pattern = imgui.input_text("Etiket", self._name_pattern)
        _, self._section_filter = imgui.input_text("Kesitler", self._section_filter)
        _, self._material_filter = imgui.input_text("Malzemeler", self._material_filter)

    def _draw_layers_tab(self) -> None:
        eng = self.app.engine
        eng_show = getattr(eng, "show", None) if eng is not None else None
        if not isinstance(eng_show, dict):
            imgui.text("Katman bilgisi yok.")
            return

        for k in eng_show:
            self._show_flags.setdefault(k, bool(eng_show[k]))
        for k in list(self._show_flags):
            if k not in eng_show:
                del self._show_flags[k]

        if imgui.button(f'{ICONS["visibility"]}##show_all', B_SIZE):
            for k in self._show_flags:
                self._show_flags[k] = True
        imgui.same_line()
        if imgui.button(f'{ICONS["hidden"]}##show_none', B_SIZE):
            for k in self._show_flags:
                self._show_flags[k] = False

        if imgui.begin_table("##engine_show_grid", 3, imgui.TableFlags_.sizing_stretch_same):
            for key in self._show_flags:
                imgui.table_next_column()
                label = key.replace("_", " ").title()
                _, self._show_flags[key] = imgui.checkbox(f"{label}##show_{key}", self._show_flags[key])
            imgui.end_table()

    def _build_ucs(self, fallback: ViewUCS) -> ViewUCS:
        u = np.asarray(self._u_axis, dtype=float)
        v = np.asarray(self._v_axis, dtype=float)
        if np.linalg.norm(u) < 1e-9 or np.linalg.norm(np.cross(u, v)) < 1e-9:
            return fallback
        return ViewUCS.from_axes(self._origin, u, v)

    def _build_filter(self) -> ElementFilterQuery | None:
        subtypes = set()
        if self._only_beams:
            subtypes.add("beam")
        if self._only_columns:
            subtypes.add("column")
        if self._only_braces:
            subtypes.add("brace")

        etypes = set()
        if subtypes or not (self._show_nodes and self._show_areas and self._show_links):
            etypes.add("Frame")
            if self._show_nodes:
                etypes.add("Node")
            if self._show_areas:
                etypes.add("Area")
            if self._show_links:
                etypes.add("Link")
            etypes.update({"Polygon", "Line"})

        sections = {s.strip() for s in self._section_filter.split(",") if s.strip()}
        materials = {m.strip() for m in self._material_filter.split(",") if m.strip()}
        pattern = self._name_pattern.strip() or None

        q = ElementFilterQuery(
            name_pattern=pattern,
            element_types=etypes,
            sections=sections,
            materials=materials,
            structural_subtypes=subtypes,
        )
        return None if q.is_empty() else q

    def _apply(self, vp) -> None:
        eng = self.app.engine
        if eng is not None and isinstance(getattr(eng, "show", None), dict):
            for k, v in self._show_flags.items():
                eng.show[k] = bool(v)

        ucs = self._build_ucs(vp.ucs)
        vp.ucs = ucs
        vp.is_2d = bool(self._is_2d)

        u_min = self._u_min if self._use_uv_bounds else None
        u_max = self._u_max if self._use_uv_bounds else None
        v_min = self._v_min if self._use_uv_bounds else None
        v_max = self._v_max if self._use_uv_bounds else None
        d_minus = max(0.0, self._depth_minus) if self._use_depth else None
        d_plus = max(0.0, self._depth_plus) if self._use_depth else None

        vp.set_volume(
            u_min=u_min,
            u_max=u_max,
            v_min=v_min,
            v_max=v_max,
            depth_minus=d_minus,
            depth_plus=d_plus,
            mode=self._clip_mode,
            refocus=False,
        )
        vp.set_element_filter(self._build_filter())

        bounds = eng._combined_bounds() if eng else None
        vp.focus_on_volume(
            fallback_center=bounds.center if bounds is not None else None,
            fallback_radius=float(bounds.size) if bounds is not None else 2000.0,
        )

    def _reset_limits(self, vp) -> None:
        self._use_uv_bounds = False
        self._use_depth = False
        self._clip_mode = VolumeClipMode.STRICT
        self._only_beams = self._only_columns = self._only_braces = False
        self._show_nodes = self._show_areas = self._show_links = True
        self._name_pattern = self._section_filter = self._material_filter = ""
        vp.clear_volume()
        vp.volume.mode = VolumeClipMode.STRICT
        vp.set_element_filter(None)

    def close(self):
        super().close()