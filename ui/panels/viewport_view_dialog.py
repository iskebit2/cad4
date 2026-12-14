# ui/panels/viewport_view_dialog.py
from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np
from imgui_bundle import imgui

import app.commands as cmd
from app.settings.categories import Category
from assets.themes import ICONS
from ui.base.panel_base import PanelBase
from ui.base.schema_panel import SchemaPanel
from ui.helpers.schema_renderer import SchemaRenderer
from ui.helpers.schemas import Action, Field, Group
from viewport.viewport import ViewUCS, ViewportRenderKind, VolumeClipMode

if TYPE_CHECKING:
    from app.cad_app import CadApp


class ViewportViewDialog(PanelBase):
    panel_name = "viewport_view_dialog"
    title = "UCS & Görünüm"
    category = Category.VIEW
    menu_label = "UCS & Görünüm"
    icon = "axes"
    context = ("app",)

    width = 430
    height = 490
    pos_first_use = (40.0, 60.0)
    uses_draft = False
    show_apply_bar = False

    def __init__(self, app: "CadApp | None" = None, **overrides) -> None:
        super().__init__(app=app, **overrides)
        self._viewport_name: str | None = None
        self._renderer = SchemaRenderer(app, panel=self)
        self._dirty = False                     # SchemaRenderer uyumu için

        self._grid_axis_idx: int = 0
        self._grid_ord_idx: int = 0
        self._grid_custom_val: float = 0.0
        self._grid_use_custom: bool = False
        self._grid_dm: float = 500.0
        self._grid_dp: float = 500.0
        self._grid_is_2d: bool = True
        self._grid_items_cache: list[tuple[str, float]] | None = None

        self._pick_dm: float = 1000.0
        self._pick_dp: float = 1000.0
        self._pick_is_2d: bool = True

    def _target_viewport(self):
        vm = getattr(self.app, "viewport_manager", None) if self.app else None
        if vm is None:
            return None
        return vm.get(self._viewport_name) if self._viewport_name else vm.active

    def open(self, viewport_name: str | None = None, **kwargs) -> None:
        super().open(**kwargs)
        vm = getattr(self.app, "viewport_manager", None) if self.app else None
        vp = vm.get(viewport_name) if (vm and viewport_name) else (vm.active if vm else None)
        if vp is not None:
            self._viewport_name = vp.name
            self.title = f"UCS & Görünüm [{vp.name}]"
            if vp.grid_level is not None:
                self._grid_custom_val = float(vp.grid_level)
            self._grid_use_custom = vp.source_kind == "grid" and vp.grid_level is not None
            self._grid_items_cache = None

    # ------------------------------------------------------------------
    # Şema Tanımları (Proxy nesneleri üzerinden doğrudan okuma/yazma)
    # ------------------------------------------------------------------
    def _ucs_groups(self, vp) -> list[Group]:
        return [
            Group(
                "UCS / Plan",
                [
                    Field("is_2d", "bool", "2D Plan Modu"),
                    Field("origin", "float3", "Orijin"),
                    Field("u", "float3", "U Ekseni"),
                    Field("v", "float3", "V Ekseni"),
                    Field("normal", "float3", "Normal", editable=False),
                ],
                default_open=True,
            ),
            Group(
                "Görünüm Türü",
                [
                    Field(
                        "render_kind",
                        "enum",
                        "İçerik Türü",
                        choices=[k.value for k in ViewportRenderKind],
                    ),
                ],
                default_open=False,
            ),
        ]

    def _volume_groups(self) -> list[Group]:
        return [
            Group(
                "U / V Sınırları",
                [
                    Field("u_min", "float", "U Min", step=50.0, unit="mm"),
                    Field("u_max", "float", "U Max", step=50.0, unit="mm"),
                    Field("v_min", "float", "V Min", step=50.0, unit="mm"),
                    Field("v_max", "float", "V Max", step=50.0, unit="mm"),
                ],
                default_open=True,
            ),
            Group(
                "Derinlik & Kesim",
                [
                    Field("depth_minus", "float", "Alt (-N)", step=50.0, unit="mm"),
                    Field("depth_plus", "float", "Üst (+N)", step=50.0, unit="mm"),
                    Field(
                        "mode",
                        "enum",
                        "Clip Modu",
                        choices=[m.value for m in VolumeClipMode],
                    ),
                    Field("is_visible", "bool", "Hacim Çerçevesi"),
                    Field("is_editable", "bool", "Köşeler Düzenlenebilir"),
                ],
                default_open=True,
            ),
        ]

    def _filter_groups(self) -> list[Group]:
        return [
            Group(
                "Eleman Tipleri",
                [
                    Field("show_nodes", "bool", "Node"),
                    Field("show_areas", "bool", "Area"),
                    Field("show_links", "bool", "Link"),
                ],
                default_open=True,
            ),
            Group(
                "Yapısal Alt Tip",
                [
                    Field("only_beams", "bool", "Sadece Kiriş"),
                    Field("only_columns", "bool", "Sadece Kolon"),
                    Field("only_braces", "bool", "Sadece Çapraz"),
                ],
                default_open=True,
            ),
            Group(
                "Metin Filtreleri",
                [
                    Field("name_pattern", "str", "Etiket Deseni"),
                    Field("sections", "str", "Kesitler (virgülle)"),
                    Field("materials", "str", "Malzemeler (virgülle)"),
                ],
                default_open=True,
            ),
        ]

    # ------------------------------------------------------------------
    # Çizim
    # ------------------------------------------------------------------

    def draw_content(self) -> None:
        try:
            self._draw_content_impl()
        except Exception:
            import traceback
            traceback.print_exc()        # konsola tam traceback
            raise                        # uygulamayı durdur (debug için)

    def _draw_content_impl(self) -> None:
        vp = self._target_viewport()
        if vp is None:
            self.status_line("Aktif viewport bulunamadı.", "warn")
            return

        new_title = f"UCS & Görünüm [{vp.name}]"
        if self.title != new_title:
            self.title = new_title

        if imgui.begin_tab_bar(f"##tabs_{self._viewport_name or id(self)}"):
            try:
                self._tab("UCS / Plan", lambda: self._draw_ucs_tab(vp))
                self._tab("Hacim & Filtre", lambda: self._draw_volume_filter_tab(vp))
                self._tab("Yeni Görünüm", self._draw_new_vp_tab)
                self._tab("Katmanlar", lambda: self._draw_layers_tab(vp))
            finally:
                imgui.end_tab_bar()

        self._separator()
        self._button_row([
            (f'{ICONS.get("fit", "⌖")} Hacme Odakla', lambda: self._focus_volume(vp)),
            (f'{ICONS.get("refresh", "↺")} Sınırları Temizle', lambda: self._reset_limits(vp)),
        ])

    def _tab(self, label: str, draw_fn) -> None:
        if imgui.begin_tab_item(label)[0]:
            try:
                draw_fn()
            except Exception:
                import traceback
                traceback.print_exc()
            finally:
                imgui.end_tab_item()

    def _draw_schema_on(self, target, groups) -> None:
        self._renderer.draw(target, groups)

    def _draw_ucs_tab(self, vp) -> None:
        self._button_row([
            ("Global XY", lambda: vp.set_ucs(ViewUCS.global_xy(0.0), refocus=True)),
            ("Global XZ", lambda: vp.set_ucs(ViewUCS.global_xz(0.0), refocus=True)),
            ("Global YZ", lambda: vp.set_ucs(ViewUCS.global_yz(0.0), refocus=True)),
        ])

        eng = getattr(self.app, "engine", None)
        sel_nodes = [
            e for e in (eng.sel_mgr.get_selected() if (eng and eng.sel_mgr) else ())
            if hasattr(e, "x") and hasattr(e, "y") and hasattr(e, "z")
        ]
        if sel_nodes:
            btns = [
                ("Orijin <- Seçili", lambda: vp.set_ucs(
                    ViewUCS.from_axes((sel_nodes[0].x, sel_nodes[0].y, sel_nodes[0].z), vp.ucs.u, vp.ucs.v),
                    refocus=False,
                )),
            ]
            if len(sel_nodes) >= 2:
                btns.append(("2 Nokta + Z", lambda: vp.set_ucs(
                    ViewUCS.from_2_points_z_up(
                        (sel_nodes[0].x, sel_nodes[0].y, sel_nodes[0].z),
                        (sel_nodes[1].x, sel_nodes[1].y, sel_nodes[1].z),
                    ),
                    refocus=True,
                )))
            if len(sel_nodes) >= 3:
                btns.append(("3 Nokta", lambda: vp.set_ucs(
                    ViewUCS.from_3_points(
                        (sel_nodes[0].x, sel_nodes[0].y, sel_nodes[0].z),
                        (sel_nodes[1].x, sel_nodes[1].y, sel_nodes[1].z),
                        (sel_nodes[2].x, sel_nodes[2].y, sel_nodes[2].z),
                    ),
                    refocus=True,
                )))
            self._button_row(btns)

        imgui.spacing()
        self._draw_schema_on(vp.ucs_proxy, self._ucs_groups(vp))

    def _draw_volume_filter_tab(self, vp) -> None:
        self._draw_schema_on(vp.volume_proxy, self._volume_groups())
        imgui.spacing()
        self._draw_schema_on(vp.filter_proxy, self._filter_groups())

    def _draw_new_vp_tab(self) -> None:
        self.section_label("Aks / Kot Görünümü")
        axes = ["X (YZ)", "Y (XZ)", "Z (XY)"]
        cur_ax = axes[self._grid_axis_idx]
        self._combo("Aks Yönü", axes, cur_ax, lambda val: self._set_grid_axis(axes.index(val)))

        if self._grid_items_cache is None:
            self._grid_items_cache = self._grid_axis_items()
        items = self._grid_items_cache

        self._checkbox("Özel Koordinat", self._grid_use_custom,
                       lambda v: setattr(self, "_grid_use_custom", v))
        if not self._grid_use_custom and items:
            labels = [it[0] for it in items]
            idx = min(self._grid_ord_idx, len(labels) - 1)
            self._combo("Aks / Kot", labels, labels[idx],
                        lambda val: setattr(self, "_grid_ord_idx", labels.index(val)))
        else:
            self._float("Koordinat", self._grid_custom_val, 10.0, "%.2f",
                        lambda v: setattr(self, "_grid_custom_val", v))

        with self._columns(2):
            self._float("Alt (-N)", self._grid_dm, 10.0, "%.1f",
                        lambda v: setattr(self, "_grid_dm", max(0.0, v)))
            imgui.next_column()
            self._float("Üst (+N)", self._grid_dp, 10.0, "%.1f",
                        lambda v: setattr(self, "_grid_dp", max(0.0, v)))

        self._checkbox("2D Plan Olarak Aç", self._grid_is_2d,
                       lambda v: setattr(self, "_grid_is_2d", v))
        if imgui.button("Aks Görünümü Aç", imgui.ImVec2(150, 0)):
            self._open_grid_viewport(items)

        self._separator()
        self.section_label("Noktadan Görünüm Oluştur")
        with self._columns(2):
            self._float("Alt (-N) ", self._pick_dm, 10.0, "%.1f",
                        lambda v: setattr(self, "_pick_dm", max(0.0, v)))
            imgui.next_column()
            self._float("Üst (+N) ", self._pick_dp, 10.0, "%.1f",
                        lambda v: setattr(self, "_pick_dp", max(0.0, v)))

        self._checkbox("2D Plan Olarak Aç ", self._pick_is_2d,
                       lambda v: setattr(self, "_pick_is_2d", v))
        self._button_row([
            ("3 Pt", lambda: self._start_pick_vp("3pt")),
            ("2 Pt + Z", lambda: self._start_pick_vp("2pt_z")),
            ("Box", lambda: self._start_pick_vp("box")),
        ])

    def _draw_layers_tab(self, vp) -> None:
        try:
            self._draw_layers_tab_impl(vp)
        except Exception:
            import traceback
            traceback.print_exc()

    def _draw_layers_tab_impl(self, vp) -> None:
        eng = getattr(self.app, "engine", None)
        eng_show = getattr(eng, "show", None) if eng is not None else None
        if not isinstance(eng_show, dict) or not eng_show:
            self.status_line("Katman bilgisi yok.", "warn")
            return

        str_keys = [k for k in eng_show if isinstance(k, str)]
        if not str_keys:
            self.status_line("Katman bilgisi yok.", "warn")
            return

        self._button_row([
            (f'{ICONS.get("visibility", "👁")} Tümünü Aç',
             lambda: self._set_all_layers(eng_show, vp, True)),
            (f'{ICONS.get("hidden", "🚫")} Tümünü Kapat',
             lambda: self._set_all_layers(eng_show, vp, False)),
        ])
        imgui.spacing()

        def _make_field(layer_key: str) -> Field:
            return Field(
                key=layer_key,
                kind="bool",
                label=layer_key.replace("_", " ").title(),
                getter=lambda _t: bool(eng_show.get(layer_key, False)),
                setter=lambda _t, val: self._toggle_layer(eng_show, vp, layer_key, val),
            )

        layer_fields = [_make_field(k) for k in str_keys]
        self._draw_schema_on(vp, [Group("Görünürlük Katmanları", layer_fields, default_open=True)])

    @staticmethod
    def _toggle_layer(eng_show: dict[str, bool], vp, key: str, val: Any) -> None:
        eng_show[key] = bool(val)
        vp.invalidate()

    # ------------------------------------------------------------------
    # Yardımcılar
    # ------------------------------------------------------------------
    def _set_grid_axis(self, idx: int) -> None:
        self._grid_axis_idx = idx
        self._grid_ord_idx = 0
        self._grid_items_cache = None       # ← cache geçersiz

    def _grid_axis_items(self) -> list[tuple[str, float]]:
        project = self._resolve_project()
        grid = getattr(project, "grid", None) if project is not None else None
        if grid is None:
            return []
        axis = ("x", "y", "z")[self._grid_axis_idx]
        coords = list(getattr(grid, f"{axis}_coords", []) or [])
        labels = list(getattr(grid, f"{axis}_labels", []) or [])
        out = []
        for i, raw in enumerate(coords):
            v = float(raw)
            lbl = labels[i] if i < len(labels) and labels[i] else f"{axis.upper()}={v:g}"
            out.append((f"{lbl} ({v:g})", v))
        return out

    def _open_grid_viewport(self, items: list[tuple[str, float]]) -> None:
        axis = ("x", "y", "z")[self._grid_axis_idx]
        if not self._grid_use_custom and items:
            idx = min(self._grid_ord_idx, len(items) - 1)
            label_full, ordinate = items[idx]
            label = label_full.split(" (")[0]
        else:
            ordinate = float(self._grid_custom_val)
            label = f"{axis.upper()}={ordinate:g}"
        self._put(
            cmd.OpenGridViewport(
                axis=axis,
                ordinate=ordinate,
                label=label,
                depth_minus=max(0.0, float(self._grid_dm)),
                depth_plus=max(0.0, float(self._grid_dp)),
                is_2d=bool(self._grid_is_2d),
            )
        )

    def _start_pick_vp(self, mode_name: str) -> None:
        self._put(
            cmd.StartViewportCreation(
                mode=mode_name,
                is_2d=bool(self._pick_is_2d),
                depth_minus=max(0.0, float(self._pick_dm)),
                depth_plus=max(0.0, float(self._pick_dp)),
            )
        )

    @staticmethod
    def _set_all_layers(eng_show: dict[str, bool], vp, state: bool) -> None:
        for k in eng_show:
            eng_show[k] = state
        vp.invalidate()

    def _focus_volume(self, vp) -> None:
        eng = getattr(self.app, "engine", None)
        bounds = eng._combined_bounds() if eng else None
        vp.focus_on_volume(
            fallback_center=bounds.center if bounds is not None else None,
            fallback_radius=float(bounds.size) if bounds is not None else 2000.0,
        )

    @staticmethod
    def _reset_limits(vp) -> None:
        vp.clear_volume()
        vp.volume.mode = VolumeClipMode.STRICT
        vp.set_element_filter(None)
