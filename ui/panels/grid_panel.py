# ui/panels/grid_panel.py
from __future__ import annotations

import re
from typing import Any

from imgui_bundle import imgui

import app.commands as cmd
from core.units import Dimension, UnitSystem, convert_value, unit_change_event
from domain.story import StoryDefinition, SEISMIC_ROLE_SUPERSTRUCTURE
from domain.grid import Grid, ObliqueAxis
from ui.base.panel_base import PanelBase
from app.settings.categories import Category
from viewport.viewport import ViewUCS, ViewVolume

_FLOAT_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


class GridPanel(PanelBase):
    __abstract__ = False
    panel_name = "grid"
    title = "Grid & Düzlemler"
    category = Category.VIEW
    quick = True
    menu_label = "Grid Panel"
    icon = "hash"
    shortcut = "CTRL+G"
    context = ("app")

    def __init__(self, app=None):
        super().__init__(app=app)
        self.width = 385
        self.height = 450
        self.pos_first_use = (180, 90)

        self._draft: dict[str, Any] | None = None
        self._obl: dict[str, Any] = self._blank_oblique()
        self._plane_index: dict[str, int] = {"STORY": 0, "XY": 0, "XZ": 0, "YZ": 0}
        self._last_unit: str | None = None
        self._status_msg: str = ""
        unit_change_event.subscribe(self._on_unit_event)
        self._story_form = {
            "name": "",
            "height": self._default_story_height(),
            "sync_z": True,
            "seismic_role": SEISMIC_ROLE_SUPERSTRUCTURE,
            "is_rigid_basement": False,
        }

    # ------------------------------------------------------------------
    # Proje & Birim Yardımcıları
    # ------------------------------------------------------------------
    def _get_project(self):
        app = getattr(self, "app", None)
        if app is None:
            return None
        current = getattr(app, "current_project", None)
        if current is not None:
            return current
        svc = getattr(app, "project_service", None)
        return getattr(svc, "project", None) if svc is not None else None

    @property
    def grid(self) -> Grid | None:
        p = self._resolve_project()
        return p.grid if p is not None else None

    @property
    def length_unit(self) -> str:
        p = self._resolve_project()
        return p.unit_system.length_unit if p is not None else "mm"

    def _default_step(self) -> float:
        p = self._resolve_project()
        target = p.unit_system if p is not None else UnitSystem.N_MM
        return float(convert_value(Dimension.LENGTH, 100.0, UnitSystem.N_MM, target))

    def _blank_oblique(self) -> dict[str, Any]:
        p = self._resolve_project()
        target = p.unit_system if p is not None else UnitSystem.N_MM
        span = float(convert_value(Dimension.LENGTH, 10000.0, UnitSystem.N_MM, target))
        return {"name": "", "x1": 0.0, "y1": 0.0, "x2": span, "y2": span}

    def _sorted_stories(self) -> list[Any]:
        p = self._resolve_project()
        raw = getattr(p, "stories", None) if p is not None else None
        if not raw:
            return []
        items = list(raw.values()) if isinstance(raw, dict) else list(raw)
        return sorted(items, key=lambda s: float(getattr(s, "elevation", 0.0)))

    def _project_planes(self) -> list[Any]:
        p = self._resolve_project()
        raw = getattr(p, "planes", None) if p is not None else None
        if not raw:
            return []
        return list(raw.values()) if isinstance(raw, dict) else list(raw)

    @property
    def renderer(self):
        e = getattr(self.app, "engine", None)
        return getattr(e, "grid", None) if e is not None else None

    def _on_unit_event(self, _from_sys, _to_sys, _reason: str = "") -> None:
        self.on_unit_changed()

    def on_unit_changed(self) -> None:
        self._last_unit = self.length_unit
        self._obl = self._blank_oblique()
        self._reset_draft()

    def _refresh_draft(self) -> None:
        self.draft = None
        self._original = None
        self._dirty = False

    def open(self, **kw) -> None:
        super().open(**kw)
        self._reset_draft()

    # ------------------------------------------------------------------
    # Draft Hazırlama
    # ------------------------------------------------------------------
    @staticmethod
    def _paired_sorted(coords: list[float], labels: list[str], prefix: str) -> tuple[list[float], list[str]]:
        paired: dict[float, str] = {}
        for i, c in enumerate(coords):
            lbl = labels[i].strip() if i < len(labels) and labels[i] else ""
            if c not in paired or (lbl and not paired[c]):
                paired[c] = lbl
        ordered = sorted(paired.items(), key=lambda kv: kv[0])
        out_c = [c for c, _ in ordered]
        out_l = [lbl if lbl else f"{prefix}{i + 1}" for i, (_, lbl) in enumerate(ordered)]
        return out_c, out_l

    def _reset_draft(self) -> None:
        g = self.grid
        if g is None:
            self._draft = None
            return
        xs, xn = self._paired_sorted(g.x_coords, g.x_labels, "X")
        ys, yn = self._paired_sorted(g.y_coords, g.y_labels, "Y")
        zs, zn = self._paired_sorted(g.z_coords, g.z_labels, "Z")
        self._draft = {
            "xs": ", ".join(self._f(v) for v in xs),
            "ys": ", ".join(self._f(v) for v in ys),
            "zs": ", ".join(self._f(v) for v in zs),
            "xn": ", ".join(xn),
            "yn": ", ".join(yn),
            "zn": ", ".join(zn),
            "boundary": "; ".join(f"{self._f(x)},{self._f(y)}" for x, y in g.boundary_coords),
            "show_labels": bool(g.show_labels),
            "label_pos": g.label_position,
            "overflow": float(g.label_overflow),
        }
        self._status_msg = ""

    # ------------------------------------------------------------------
    # Ana Çizim (Kompakt Sekmeli Düzen)
    # ------------------------------------------------------------------
    def draw_content(self) -> None:
        g = self.grid
        if g is None:
            imgui.text_colored(imgui.ImVec4(0.95, 0.35, 0.35, 1.0), "Aktif grid yok")
            return

        cur_unit = self.length_unit
        if self._draft is None or self._last_unit != cur_unit:
            self._last_unit = cur_unit
            self._obl = self._blank_oblique()
            self._reset_draft()

        if imgui.begin_tab_bar("##grid_panel_tabs"):
            if imgui.begin_tab_item("Akslar##tab_ortho")[0]:
                self._tab_ortho()
                imgui.end_tab_item()

            if imgui.begin_tab_item("Eğik & Etiket##tab_obl")[0]:
                self._tab_oblique_and_labels()
                imgui.end_tab_item()

            if imgui.begin_tab_item("Kat & Düzlem##tab_planes")[0]:
                self._tab_story_and_planes()
                imgui.end_tab_item()

            imgui.end_tab_bar()

        if self._status_msg:
            imgui.separator()
            imgui.text_disabled(self._status_msg)

    # ------------------------------------------------------------------
    # 1. SEKME: Ortogonal Akslar + Story Senkronizasyonu
    # ------------------------------------------------------------------
    def _tab_ortho(self) -> None:
        d = self._draft
        u = self.length_unit
        tflags = imgui.TableFlags_.borders_inner_h | imgui.TableFlags_.sizing_stretch_prop

        if imgui.begin_table("##ortho_tbl", 3, tflags):
            imgui.table_setup_column("Eksen", imgui.TableColumnFlags_.width_fixed, 42.0)
            imgui.table_setup_column(f"Koordinat ({u})", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("İsimler", imgui.TableColumnFlags_.width_fixed, 105.0)
            imgui.table_headers_row()

            for axis_lbl, c_key, n_key in (
                ("X", "xs", "xn"),
                ("Y", "ys", "yn"),
                ("Z", "zs", "zn"),
            ):
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text_colored(imgui.ImVec4(0.75, 0.88, 1.0, 1.0), axis_lbl)

                imgui.table_set_column_index(1)
                imgui.set_next_item_width(-1)
                _, d[c_key] = imgui.input_text(f"##{c_key}", d[c_key], 0)

                imgui.table_set_column_index(2)
                imgui.set_next_item_width(-1)
                _, d[n_key] = imgui.input_text(f"##{n_key}", d[n_key], 0)

            imgui.end_table()

        imgui.spacing()
        imgui.text_disabled(f"Sınır Poligonu ({u})  [x1,y1; x2,y2; x3,y3]")
        imgui.set_next_item_width(-1)
        _, d["boundary"] = imgui.input_text("##boundary", d["boundary"], 0)

        stories = self._sorted_stories()
        if stories:
            imgui.spacing()
            if imgui.small_button(f"Z Kotlarını Katlardan Al ({len(stories)} Kat)##sync_story_z"):
                d["zs"] = ", ".join(self._f(float(getattr(s, "elevation", 0.0))) for s in stories)
                d["zn"] = ", ".join(str(getattr(s, "name", f"K{i+1}")) for i, s in enumerate(stories))
                self._status_msg = "Kat kotları Z taslağına aktarıldı."

        imgui.spacing()
        w = (imgui.get_content_region_avail().x - 6) / 2.0
        if imgui.button("Uygula##ortho_apply", imgui.ImVec2(w, 26)):
            self._apply_ortho()
        imgui.same_line()
        if imgui.button("Sıfırla##ortho_reset", imgui.ImVec2(w, 26)):
            self._reset_draft()

    def _apply_ortho(self) -> None:
        g = self.grid
        if g is None:
            return
        d = self._draft
        raw_xs = self._floats(d["xs"])
        raw_ys = self._floats(d["ys"])
        raw_zs = self._floats(d["zs"])
        if not raw_xs or not raw_ys:
            self._status_msg = "Hata: X ve Y için en az 1 koordinat girin."
            return

        bnd_text = d["boundary"].strip()
        bnd_pairs = self._pairs(bnd_text)
        if bnd_text and len(bnd_pairs) < 3:
            self._status_msg = "Uyarı: Sınır için en az 3 nokta (x,y; ...) gerekir."
            return

        xs, xn = self._paired_sorted(raw_xs, self._strs(d["xn"]), "X")
        ys, yn = self._paired_sorted(raw_ys, self._strs(d["yn"]), "Y")
        zs, zn = self._paired_sorted(raw_zs, self._strs(d["zn"]), "Z")
        g.x_coords, g.x_labels = xs, xn
        g.y_coords, g.y_labels = ys, yn
        g.z_coords, g.z_labels = zs, zn
        g.boundary_coords = bnd_pairs
        self._reset_draft()
        self._commit()
        self._status_msg = "Ortogonal akslar güncellendi."

    # ------------------------------------------------------------------
    # 2. SEKME: Eğik Akslar & Etiketler
    # ------------------------------------------------------------------
    def _tab_oblique_and_labels(self) -> None:
        d = self._obl
        u = self.length_unit
        step = self._default_step()

        imgui.text_disabled("Yeni Eğik Aks")
        if imgui.begin_table("##obl_form", 3, imgui.TableFlags_.sizing_stretch_prop):
            imgui.table_setup_column("L", imgui.TableColumnFlags_.width_fixed, 56.0)
            imgui.table_setup_column("A", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("B", imgui.TableColumnFlags_.width_stretch)

            imgui.table_next_row()
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text("Ad")
            imgui.table_set_column_index(1)
            imgui.set_next_item_width(-1)
            _, d["name"] = imgui.input_text_with_hint("##obl_name", "E1", d["name"], 32)
            imgui.table_set_column_index(2)
            if imgui.button("+ Ekle##obl_add", imgui.ImVec2(-1, 0)):
                self._add_oblique()

            imgui.table_next_row()
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text(f"P1 ({u})")
            imgui.table_set_column_index(1)
            imgui.set_next_item_width(-1)
            _, d["x1"] = imgui.input_float("##obl_x1", d["x1"], step=step, format="%.2f")
            imgui.table_set_column_index(2)
            imgui.set_next_item_width(-1)
            _, d["y1"] = imgui.input_float("##obl_y1", d["y1"], step=step, format="%.2f")

            imgui.table_next_row()
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
            imgui.text(f"P2 ({u})")
            imgui.table_set_column_index(1)
            imgui.set_next_item_width(-1)
            _, d["x2"] = imgui.input_float("##obl_x2", d["x2"], step=step, format="%.2f")
            imgui.table_set_column_index(2)
            imgui.set_next_item_width(-1)
            _, d["y2"] = imgui.input_float("##obl_y2", d["y2"], step=step, format="%.2f")

            imgui.end_table()

        g = self.grid
        if g and g.oblique_axes:
            for o in list(g.oblique_axes):
                imgui.push_id(f"obl_{o.name}")
                ch, vis = imgui.checkbox("##v", o.visible)
                if ch:
                    o.visible = vis
                    self._commit()
                imgui.same_line()
                imgui.text_colored(imgui.ImVec4(*o.color, 1.0), o.name or "-")
                imgui.same_line()
                imgui.text_disabled(f"({o.p1[0]:g},{o.p1[1]:g})→({o.p2[0]:g},{o.p2[1]:g})")
                imgui.same_line()
                if imgui.small_button("Sil##del"):
                    g.oblique_axes = [x for x in g.oblique_axes if x is not o]
                    self._commit()
                imgui.pop_id()

        imgui.separator()
        imgui.text_disabled("Etiket & Balon Ayarları")
        ld = self._draft
        _, ld["show_labels"] = imgui.checkbox("Balonları göster", ld["show_labels"])

        positions = ["end", "both_ends", "middle"]
        labels = ["Çizgi ucunda", "Her iki uçta", "Ortada"]
        idx = positions.index(ld["label_pos"]) if ld["label_pos"] in positions else 0
        imgui.set_next_item_width(150)
        ch, new_idx = imgui.combo("Konum##lbl_pos", idx, labels)
        if ch:
            ld["label_pos"] = positions[new_idx]

        imgui.set_next_item_width(150)
        _, ld["overflow"] = imgui.input_float(f"Taşma ({u})##lbl_ovf", ld["overflow"], step=step * 0.5, format="%.1f")

        if imgui.button("Etiketleri Uygula##lbl_apply", imgui.ImVec2(-1, 24)) and g is not None:
            g.show_labels = ld["show_labels"]
            g.label_position = ld["label_pos"]
            g.label_overflow = max(0.0, ld["overflow"])
            self._commit()
            self._status_msg = "Etiket ayarları uygulandı."

    def _add_oblique(self) -> None:
        g = self.grid
        if g is None:
            return
        d = self._obl
        name = d["name"].strip() or f"E{len(g.oblique_axes) + 1}"
        g.oblique_axes.append(ObliqueAxis(name=name, p1=(d["x1"], d["y1"]), p2=(d["x2"], d["y2"])))
        self._obl = self._blank_oblique()
        self._commit()

    def _default_story_height(self) -> float:
        p = self._resolve_project()
        target = p.unit_system if p is not None else UnitSystem.N_MM
        return float(convert_value(Dimension.LENGTH, 3000.0, UnitSystem.N_MM, target))

    def _stories_container(self):
        p = self._resolve_project()
        if p is None:
            return None
        stories = getattr(p, "stories", None)
        if stories is None:
            p.stories = {}
            stories = p.stories
        return stories

    def _make_story_obj(self, name: str, elevation: float, height: float):
        
        return StoryDefinition(name=name, elevation=elevation, height=height)

    def _add_story(self) -> None:
        container = self._stories_container()
        if container is None:
            return
        stories = self._sorted_stories()
        f = self._story_form
        h = max(0.0, float(f["height"]))
        if h <= 0:
            self._status_msg = "Hata: Kat yüksekliği pozitif olmalı."
            return

        if stories:
            top = stories[-1]
            elev = float(getattr(top, "elevation", 0.0)) + float(getattr(top, "height", 0.0))
        else:
            # İlk kat: zemin 0'dan başlar, üst kot = height
            elev = h

        name = f["name"].strip() or f"Kat {len(stories) + 1}"
        role = f.get("seismic_role", "superstructure")

        
        st = StoryDefinition(
            name=name,
            elevation=elev,
            height=h,
            seismic_role=role,
            is_rigid_basement=bool(f.get("is_rigid_basement", False)),
        )

        if isinstance(container, dict):
            container[st.name] = st
        elif isinstance(container, list):
            container.append(st)

        if f.get("sync_z", True):
            self._ensure_z_grid(elev, name)

        f["name"] = ""
        self._reset_draft()
        self._commit()
        self._status_msg = f"'{name}' eklendi (Kot: {elev:g}, h: {h:g}, rol: {role})."

    def _remove_story(self, st: Any) -> None:
        container = self._stories_container()
        if container is None:
            return
        sname = getattr(st, "name", None)
        if isinstance(container, dict):
            for k, v in list(container.items()):
                if v is st or k == sname:
                    container.pop(k, None)
                    break
        elif isinstance(container, list):
            container[:] = [x for x in container if x is not st]
        self._commit()
        self._status_msg = f"'{sname or 'Kat'}' silindi."

    def _ensure_z_grid(self, elev: float, label: str) -> None:
        g = self.grid
        if g is None:
            return
        # İlk Z kotu yoksa Base (0.0) ekle
        if not g.z_coords:
            g.z_coords = [0.0]
            g.z_labels = ["Base"]
        if any(abs(z - elev) <= 1e-6 for z in g.z_coords):
            return
        coords = list(g.z_coords) + [elev]
        labels = list(g.z_labels) + [label]
        g.z_coords, g.z_labels = self._paired_sorted(coords, labels, "Z")
        g.invalidate_axes()

    def _sync_stories_from_z_grid(self) -> None:
        g = self.grid
        container = self._stories_container()
        if g is None or container is None or len(g.z_coords) < 2:
            self._status_msg = "En az 2 Z kotu gerekli (Base + kat)."
            return

        zs, zn = self._paired_sorted(g.z_coords, g.z_labels, "K")
        existing = self._sorted_stories()
        added = 0

        # zs[0] = Base (zemin) — atla; zs[1:] = kat üst kotları
        from domain.story import StoryDefinition
        for i in range(1, len(zs)):
            z = zs[i]
            if any(abs(float(getattr(s, "elevation", 0.0)) - z) <= 1e-6 for s in existing):
                continue
            # height = mevcut kot - önceki kot
            h = max(0.0, z - zs[i - 1])
            lbl = zn[i] if i < len(zn) else f"Kat {i}"
            st = StoryDefinition(name=lbl, elevation=z, height=h)
            if isinstance(container, dict):
                container[lbl] = st
            elif isinstance(container, list):
                container.append(st)
            added += 1

        self._commit()
        self._status_msg = f"Z akslarından {added} yeni kat üretildi."

    def _tab_story_and_planes(self) -> None:
        u = self.length_unit
        step = self._default_step()
        tflags = imgui.TableFlags_.borders_inner_h | imgui.TableFlags_.sizing_stretch_prop

        stories = self._sorted_stories()
        imgui.text_colored(imgui.ImVec4(0.75, 0.88, 1.0, 1.0), f"Katlar (Story) — Toplam: {len(stories)}")

        # Yeni kat ekleme satırı
        from domain.story import SEISMIC_ROLES, SEISMIC_ROLE_LABELS, SEISMIC_ROLE_SUPERSTRUCTURE

        sf = self._story_form
        imgui.set_next_item_width(90)
        _, sf["name"] = imgui.input_text_with_hint("##st_new_name", f"Kat {len(stories) + 1}", sf["name"], 32)
        imgui.same_line()
        imgui.set_next_item_width(80)
        _, sf["height"] = imgui.input_float(f"h ({u})##st_new_h", sf["height"], step=step, format="%.0f")
        imgui.same_line()
        imgui.set_next_item_width(95)
        role_labels = [SEISMIC_ROLE_LABELS.get(r, r) for r in SEISMIC_ROLES]
        cur_role = sf.get("seismic_role", SEISMIC_ROLE_SUPERSTRUCTURE)
        role_idx = SEISMIC_ROLES.index(cur_role) if cur_role in SEISMIC_ROLES else 0
        ch_r, new_idx = imgui.combo("##st_role", role_idx, role_labels)
        if ch_r:
            sf["seismic_role"] = SEISMIC_ROLES[new_idx]
        imgui.same_line()
        if imgui.button("+ Ekle##st_add"):
            self._add_story()

        # Rijit bodrum checkbox — sadece bodrum seçiliyse
        if sf.get("seismic_role") == "basement":
            imgui.same_line()
            _, sf["is_rigid_basement"] = imgui.checkbox(
                "Rijit##st_rigid", sf.get("is_rigid_basement", False)
            )

        _, sf["sync_z"] = imgui.checkbox("Z aksına da ekle", sf["sync_z"])
        imgui.same_line()
        if imgui.small_button("Z→Kat Üret##z2st"):
            self._sync_stories_from_z_grid()
        imgui.same_line()
        if imgui.small_button("Height'ları Yeniden Hesapla##recalc_heights"):
            g = self.grid
            zs, zn = self._paired_sorted(g.z_coords, g.z_labels, "K")
            for i in range(1, len(zs)):
                z = zs[i]
                h = max(0.0, z - zs[i - 1])
                for s in self._sorted_stories():
                    if abs(float(getattr(s, "elevation", 0.0)) - z) <= 1e-6:
                        s.height = h
                        break
            self._commit()
            self._status_msg = "Kat yükseklikleri Z kotlarından yeniden hesaplandı."
        # Kat listesi tablosu
        from domain.story import SEISMIC_ROLE_LABELS, SEISMIC_ROLE_SUPERSTRUCTURE

        if stories:
            tbl_h = min(155, 28 + len(stories) * 26)
            if imgui.begin_table("##story_plane_tbl", 5, tflags, imgui.ImVec2(0, tbl_h)):
                imgui.table_setup_column("Kat", imgui.TableColumnFlags_.width_stretch)
                imgui.table_setup_column(f"Kot ({u})", imgui.TableColumnFlags_.width_fixed, 70.0)
                imgui.table_setup_column(f"h ({u})", imgui.TableColumnFlags_.width_fixed, 60.0)
                imgui.table_setup_column("Rol", imgui.TableColumnFlags_.width_fixed, 75.0)
                imgui.table_setup_column("İşlem", imgui.TableColumnFlags_.width_fixed, 68.0)
                imgui.table_headers_row()

                for idx, st in enumerate(stories):
                    sname = str(getattr(st, "name", f"K{idx+1}"))
                    elev = float(getattr(st, "elevation", 0.0))
                    h_val = float(getattr(st, "height", 0.0))
                    role = getattr(st, "seismic_role", SEISMIC_ROLE_SUPERSTRUCTURE)

                    imgui.table_next_row()
                    imgui.push_id(f"st_row_{idx}_{sname}")

                    imgui.table_set_column_index(0)
                    imgui.align_text_to_frame_padding()
                    imgui.text(sname)

                    imgui.table_set_column_index(1)
                    imgui.set_next_item_width(-1)
                    ch_e, new_e = imgui.input_float("##elev", elev, 0.0, 0.0, "%.0f")
                    if ch_e:
                        st.elevation = float(new_e)
                        self._commit()

                    imgui.table_set_column_index(2)
                    imgui.set_next_item_width(-1)
                    ch_h, new_h = imgui.input_float("##h", h_val, 0.0, 0.0, "%.0f")
                    if ch_h:
                        st.height = max(0.0, float(new_h))
                        self._commit()

                    imgui.table_set_column_index(3)
                    imgui.text(SEISMIC_ROLE_LABELS.get(role, role)[:10])

                    imgui.table_set_column_index(4)
                    if imgui.small_button("Plan"):
                        self._open_plane_viewport("XY", float(getattr(st, "elevation", elev)), hint=f"Plan_{sname}")
                    imgui.same_line()
                    if imgui.small_button("×"):
                        self._remove_story(st)

                    imgui.pop_id()
                imgui.end_table()
        else:
            imgui.text_disabled("Henüz kat tanımlı değil.")

        imgui.separator()

        # Grid Aks Düzlemleri (XY / XZ / YZ)
        imgui.text_disabled(f"Grid Aks Düzlemleri [{u}]")
        if imgui.begin_table("##grid_plane_tbl", 3, tflags):
            imgui.table_setup_column("Düzlem", imgui.TableColumnFlags_.width_fixed, 60.0)
            imgui.table_setup_column("Aks / Kot", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("İşlem", imgui.TableColumnFlags_.width_fixed, 52.0)

            for plane in ("XY", "XZ", "YZ"):
                entries = self._plane_entries(plane)
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text(plane)

                imgui.table_set_column_index(1)
                if not entries:
                    imgui.text_disabled("Seviye yok")
                    continue

                idx = max(0, min(self._plane_index.get(plane, 0), len(entries) - 1))
                imgui.set_next_item_width(-1)
                ch, new_idx = imgui.combo(f"##lvl_{plane}", idx, [lbl for _, lbl in entries])
                if ch:
                    self._plane_index[plane] = new_idx

                imgui.table_set_column_index(2)
                if imgui.small_button(f"Aç##open_{plane}"):
                    val, lbl = entries[self._plane_index.get(plane, 0)]
                    self._open_plane_viewport(plane, val, hint=f"{plane}_{lbl.split()[0]}")
            imgui.end_table()

        # Proje İçi Kayıtlı Düzlemler (project.planes)
        planes = self._project_planes()
        if planes:
            imgui.separator()
            imgui.text_disabled(f"Kayıtlı Düzlemler ({len(planes)})")
            for pl in planes:
                pname = str(getattr(pl, "name", getattr(pl, "label", "Plane")))
                pid = getattr(pl, "unique_id", id(pl))
                imgui.push_id(f"pl_{pid}")
                imgui.align_text_to_frame_padding()
                imgui.text(pname)
                imgui.same_line()
                if imgui.small_button("Aç##pl_open"):
                    self._activate_project_plane(pl)
                imgui.same_line()
                if imgui.small_button("Özellik##pl_prop") and self.app and hasattr(self.app, "put_command"):
                    self.app.put_command(cmd.OpenPanel(name="schema_panel", kwargs={"target": pl, "title": pname}))
                imgui.pop_id()

    def _plane_entries(self, plane: str) -> list[tuple[float, str]]:
        g = self.grid
        if g is None:
            return []
        if plane == "XY":
            coords, labels = self._paired_sorted(g.z_coords, g.z_labels, "Z")
        elif plane == "XZ":
            coords, labels = self._paired_sorted(g.y_coords, g.y_labels, "Y")
        elif plane == "YZ":
            coords, labels = self._paired_sorted(g.x_coords, g.x_labels, "X")
        else:
            return []
        return [(c, f"{lbl} ({c:g})") for c, lbl in zip(coords, labels)]

    def _make_ucs(self, plane: str, level: float) -> ViewUCS:
        if plane == "XY":
            return ViewUCS.from_axes((0.0, 0.0, level), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        if plane == "XZ":
            return ViewUCS.from_axes((0.0, level, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        return ViewUCS.from_axes((level, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))

    def _make_volume(self, plane: str) -> ViewVolume:
        g = self.grid
        xs = sorted(set(g.x_coords)) or [0.0]
        ys = sorted(set(g.y_coords)) or [0.0]
        zs = sorted(set(g.z_coords)) or [0.0]
        v = ViewVolume()
        if plane == "XY":
            v.set_bounds(xs[0], xs[-1], ys[0], ys[-1])
        elif plane == "XZ":
            v.set_bounds(xs[0], xs[-1], zs[0], zs[-1])
        else:
            v.set_bounds(ys[0], ys[-1], zs[0], zs[-1])
        return v

    def _open_plane_viewport(self, plane: str, level: float, hint: str | None = None) -> None:
        ucs = self._make_ucs(plane, level)
        volume = self._make_volume(plane)
        ui = getattr(self.app, "ui", None)
        if ui is not None and hasattr(ui, "open_viewport_on_plane"):
            ui.open_viewport_on_plane(
                name_hint=hint or f"{plane}_{level:g}",
                ucs=ucs,
                volume=volume,
                is_2d=True,
            )

    def _activate_project_plane(self, pl: Any) -> None:
        ps = getattr(self.app, "plane_service", None)
        if ps is not None and hasattr(ps, "activate_plane"):
            ps.activate_plane(pl)
            return
        ui = getattr(self.app, "ui", None)
        ucs = getattr(pl, "ucs", None)
        if ui is not None and ucs is not None and hasattr(ui, "open_viewport_on_plane"):
            ui.open_viewport_on_plane(
                name_hint=str(getattr(pl, "name", "Plane")),
                ucs=ucs,
                volume=getattr(pl, "volume", None) or self._make_volume("XY"),
                is_2d=True,
            )

    # ------------------------------------------------------------------
    # Commit & Parse Yardımcıları
    # ------------------------------------------------------------------
    def _commit(self) -> None:
        r = self.renderer
        if r is not None:
            r.mark_dirty()
        p = self._resolve_project()
        if p is not None and getattr(p, "scene", None) is not None:
            p.scene.mark_dirty()
        g = self.grid
        if g is not None:
            g.invalidate_axes()

    @staticmethod
    def _f(v: float) -> str:
        return f"{int(v)}" if float(v).is_integer() else f"{v:g}"

    @classmethod
    def _floats(cls, text: str) -> list[float]:
        return [float(s) for s in text.replace(",", " ").split() if _FLOAT_RE.match(s)]

    @staticmethod
    def _strs(text: str) -> list[str]:
        return [s.strip() for s in text.split(",") if s.strip()]

    @classmethod
    def _pairs(cls, text: str) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for chunk in text.split(";"):
            parts = chunk.split(",")
            if len(parts) != 2:
                continue
            a, b = parts[0].strip(), parts[1].strip()
            if _FLOAT_RE.match(a) and _FLOAT_RE.match(b):
                out.append((float(a), float(b)))
        return out
