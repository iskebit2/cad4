# ui/panels/joint_load_panel.py
from __future__ import annotations

from imgui_bundle import imgui

import app.commands as cmd
from domain.definition import PointLoad
from domain.element import Node
from logging_config import CadLogger
from ui.base.panel_base import PanelBase
from app.settings.categories import Category
from ui.helpers.panel_actions import action_button

logger = CadLogger.get(__name__)

_DOF_ROWS = (
    ("fx", "Fx", "kN",   0.1),
    ("fy", "Fy", "kN",   0.1),
    ("fz", "Fz", "kN",   0.1),
    ("mx", "Mx", "kN·m", 0.1),
    ("my", "My", "kN·m", 0.1),
    ("mz", "Mz", "kN·m", 0.1),
)


def _extract_nodes(items) -> list[Node]:
    """Seçim listesindeki Node ve yapısal Point nesnelerini tekilleştirerek toplar."""
    out: list[Node] = []
    seen: set[int] = set()
    for e in items or ():
        nd = e if isinstance(e, Node) else getattr(e, "structural_node", None)
        if isinstance(nd, Node):
            uid = getattr(nd, "unique_id", id(nd))
            if uid not in seen:
                seen.add(uid)
                out.append(nd)
    return out


class JointLoadPanel(PanelBase):
    __abstract__ = False
    panel_name = "joint_load"
    title = "Joint Load"
    category = Category.LOADS
    quick = False
    context = ("selection_nodes", "patterns", "math_model")

    width = 640
    height = 620
    pos_first_use = (80.0, 60.0)

    def __init__(self, app=None, **overrides):
        super().__init__(app=app, **overrides)
        self.selection_nodes: list[Node] = []
        self.patterns: list[str] = []
        self.pattern: str = ""
        self.fx = self.fy = self.fz = 0.0
        self.mx = self.my = self.mz = 0.0
        self._status = ""
        logger.debug("init joint load panel")

    # ------------------------------------------------------------------
    def set_context(self, ctx: dict) -> None:
        if not isinstance(ctx, dict):
            return
        if "target" in ctx and ctx["target"] is not None:
            nodes = _extract_nodes(
                ctx["target"] if isinstance(ctx["target"], (list, tuple, set)) else [ctx["target"]]
            )
            if nodes:
                self.selection_nodes = nodes
        if "selection_nodes" in ctx and ctx["selection_nodes"]:
            self.selection_nodes = _extract_nodes(ctx["selection_nodes"])
        if "patterns" in ctx and ctx["patterns"]:
            self.patterns = list(ctx["patterns"])
        self._sync_from_app()

    def open(self, *args, **kwargs) -> None:
        logger.debug("JointLoadPanel.open çağrıldı: args=%s kwargs=%s", args, list(kwargs.keys()))
        target = kwargs.pop("target", args[0] if args else None)
        super().open(**kwargs)
        if target is not None:
            nodes = _extract_nodes(target if isinstance(target, (list, tuple, set)) else [target])
            if nodes:
                self.selection_nodes = nodes
        self._sync_from_app()

    def _on_context_ready(self) -> None:
        self.selection_nodes = _extract_nodes(getattr(self, "selection_nodes", None))
        pats = getattr(self, "patterns", None) or []
        self.patterns = list(pats)
        self._sync_from_app()

    def draw_content(self) -> None:
        self.draw_header()
        imgui.separator()
        self.draw_settings()
        imgui.separator()
        self.draw_table()
        imgui.separator()
        self.draw_actions()

    def _sync_from_app(self) -> None:
        app = getattr(self, "app", None)
        if app is None:
            return

        if not self.selection_nodes:
            self._refresh_targets(silent=True)

        if not self.patterns:
            proj = getattr(app, "project", None) or getattr(getattr(app, "project_service", None), "project", None)
            lp = getattr(proj, "load_patterns", None) if proj is not None else None
            if isinstance(lp, dict) and lp:
                self.patterns = list(lp.keys())

        if self.patterns and self.pattern not in self.patterns:
            self.pattern = self.patterns[0]
        elif not self.patterns:
            self.pattern = ""

    # ------------------------------------------------------------------
    # 1. HEADER
    # ------------------------------------------------------------------
    def draw_header(self) -> None:
        self.section_label("Hedef Node'lar:")
        imgui.same_line()
        if not self.selection_nodes:
            imgui.text_colored(
                imgui.ImVec4(1.0, 0.5, 0.3, 1.0),
                "(Seçili node yok — sahne üzerinden seçin)",
            )
            return

        labels = [
            getattr(n, "label", None) or f"N_{n.unique_id}"
            for n in self.selection_nodes[:6]
        ]
        text = ", ".join(labels)
        if len(self.selection_nodes) > 6:
            text += f" ... (+{len(self.selection_nodes) - 6})"
        imgui.text_colored(
            imgui.ImVec4(0.5, 0.9, 0.5, 1.0),
            f"{len(self.selection_nodes)} adet: {text}",
        )

    # ------------------------------------------------------------------
    # 2. SETTINGS
    # ------------------------------------------------------------------
    def draw_settings(self) -> None:
        imgui.text("Pattern:")
        imgui.same_line(90)
        imgui.push_item_width(180)
        if imgui.begin_combo("##pattern", self.pattern or "(yok)"):
            for p in self.patterns:
                sel = (p == self.pattern)
                if imgui.selectable(p, sel)[0]:
                    self.pattern = p
                if sel:
                    imgui.set_item_default_focus()
            imgui.end_combo()
        imgui.pop_item_width()

        imgui.same_line(300)
        imgui.text_disabled(f"({len(self.patterns)} pattern)")

    # ------------------------------------------------------------------
    # 4. TABLE
    # ------------------------------------------------------------------
    def draw_table(self) -> None:
        self.section_label("Yük Değerleri:")
        imgui.same_line()
        imgui.text_disabled("(UYGULA ile yeni yük eklenir)")

        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
        )
        if not imgui.begin_table("joint_load_table", 3, flags, imgui.ImVec2(0, 210)):
            return

        imgui.table_setup_column("Parametre", imgui.TableColumnFlags_.width_stretch)
        imgui.table_setup_column("Değer",     imgui.TableColumnFlags_.width_stretch)
        imgui.table_setup_column("Birim",     imgui.TableColumnFlags_.width_fixed, 70)
        imgui.table_headers_row()

        for attr, label, unit, step in _DOF_ROWS:
            imgui.table_next_row()
            imgui.table_set_column_index(0)
            imgui.text(label)

            imgui.table_set_column_index(1)
            imgui.push_item_width(-1)
            changed, val = imgui.input_float(
                f"##{attr}",
                float(getattr(self, attr)),
                step,
                1.0,
                "%.4f",
            )
            if changed:
                setattr(self, attr, float(val))
            imgui.pop_item_width()

            imgui.table_set_column_index(2)
            imgui.text_disabled(unit)

        imgui.end_table()

        self._draw_existing_loads_preview()

    def _draw_existing_loads_preview(self) -> None:
        if len(self.selection_nodes) != 1:
            return
        loads = getattr(self.selection_nodes[0], "loads", None) or []
        if not loads:
            return

        imgui.spacing()
        self.section_label(f"Mevcut Yükler ({len(loads)}):")
        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.scroll_y
        )
        if imgui.begin_table("joint_existing_loads", 4, flags, imgui.ImVec2(0, 110)):
            imgui.table_setup_column("Pattern", imgui.TableColumnFlags_.width_fixed, 90)
            imgui.table_setup_column("F (kN)",  imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("M (kN·m)", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("",        imgui.TableColumnFlags_.width_fixed, 32)
            imgui.table_headers_row()

            for idx, pl in enumerate(loads):
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.text(getattr(pl, "pattern_name", "-"))
                imgui.table_set_column_index(1)
                imgui.text(f"{pl.fx:.2f}, {pl.fy:.2f}, {pl.fz:.2f}")
                imgui.table_set_column_index(2)
                imgui.text(f"{pl.mx:.2f}, {pl.my:.2f}, {pl.mz:.2f}")
                imgui.table_set_column_index(3)
                if imgui.small_button(f"X##del_pl_{idx}"):
                    self._remove_load_at(idx)
            imgui.end_table()

    # ------------------------------------------------------------------
    # 5. ACTIONS
    # ------------------------------------------------------------------
    def _has_nonzero_load(self) -> bool:
        return any(abs(getattr(self, a)) > 1e-12 for a, *_ in _DOF_ROWS)

    def draw_actions(self) -> None:
        has_target = bool(self.pattern) and bool(self.selection_nodes)
        can_apply = has_target and self._has_nonzero_load()

        if action_button(" UYGULA ", 180, can_apply):
            self._apply()

        imgui.same_line()
        if action_button("Temizle", 90, has_target):
            self._clear()

        imgui.same_line()
        if action_button("Değerleri Sıfırla", 130, self._has_nonzero_load()):
            self.fx = self.fy = self.fz = self.mx = self.my = self.mz = 0.0

        imgui.same_line()
        if action_button("Hedefi Yenile", 120, True):
            self._refresh_targets()

        imgui.spacing()
        if not self.selection_nodes:
            self.status_line("⚠ Seçili node yok — sahne üzerinden seçin", "warn")
        elif not self.pattern:
            self.status_line("⚠ Pattern seçilmedi", "warn")
        elif not self._has_nonzero_load():
            self.status_line("ℹ En az bir kuvvet veya moment bileşeni girin", "info")
        else:
            self.status_line(
                f"✓ {len(self.selection_nodes)} node | "
                f"F=({self.fx:+.2f}, {self.fy:+.2f}, {self.fz:+.2f}) kN | "
                f"M=({self.mx:+.2f}, {self.my:+.2f}, {self.mz:+.2f}) kN·m | "
                f"Pat={self.pattern}",
                "info",
            )

        if self._status:
            imgui.separator()
            imgui.text_wrapped(self._status)

    # ------------------------------------------------------------------
    # APPLY / CLEAR
    # ------------------------------------------------------------------
    def _apply(self) -> None:
        if not self.pattern or not self.selection_nodes or not self._has_nonzero_load():
            return
        queue = self.app.command_queue
        n_queued = 0
        for n in self.selection_nodes:
            uid = getattr(n, "unique_id", None)
            if uid is None:
                continue
            cur = list(getattr(n, "loads", []) or [])
            cur.append(PointLoad(
                pattern_name=self.pattern,
                fx=self.fx, fy=self.fy, fz=self.fz,
                mx=self.mx, my=self.my, mz=self.mz,
            ))
            queue.put(cmd.UpdateElementFields(uid, {"loads": cur}))
            n_queued += 1
        self._status = f"{n_queued} node'a yük eklendi."
        logger.info("[JointLoad] %d node kuyruğa eklendi", n_queued)

    def _clear(self) -> None:
        if not self.pattern or not self.selection_nodes:
            return
        queue = self.app.command_queue
        n_queued = 0
        for n in self.selection_nodes:
            uid = getattr(n, "unique_id", None)
            if uid is None:
                continue
            cur = [
                pl for pl in (getattr(n, "loads", []) or [])
                if getattr(pl, "pattern_name", "") != self.pattern
            ]
            queue.put(cmd.UpdateElementFields(uid, {"loads": cur}))
            n_queued += 1
        self._status = f"{n_queued} node'dan '{self.pattern}' yükü kaldırıldı."

    def _remove_load_at(self, idx: int) -> None:
        if len(self.selection_nodes) != 1:
            return
        n = self.selection_nodes[0]
        uid = getattr(n, "unique_id", None)
        if uid is None:
            return
        cur = list(getattr(n, "loads", []) or [])
        if 0 <= idx < len(cur):
            cur.pop(idx)
            self.app.command_queue.put(cmd.UpdateElementFields(uid, {"loads": cur}))
            self._status = "Seçili yük satırı kaldırıldı."

    # ------------------------------------------------------------------
    def _refresh_targets(self, silent: bool = False) -> None:
        app = getattr(self, "app", None)
        if not app or not getattr(app, "engine", None):
            return
        scn = getattr(app.engine, "math_model", None)
        if scn is None:
            return
        nodes = _extract_nodes(scn.get_selected())
        if nodes:
            self.selection_nodes = nodes
            if not silent:
                self._status = f"{len(nodes)} node hedef listesine alındı."

    def on_scene_selection_changed(self, selected: list) -> None:
        nodes = _extract_nodes(selected)
        if nodes:
            self.selection_nodes = nodes
