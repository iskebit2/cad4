# ui/panels/outliner_panel.py
from __future__ import annotations

from imgui_bundle import imgui

from core.selection_policy import SelectionMode
from ui.base.panel_base import PanelBase
from app.settings.categories import Category


def _unique_id(el):
    if el is None:
        return None
    v = getattr(el, "unique_id", None)
    if v is not None:
        return v
    for attr in ("uid", "eid"):
        v = getattr(el, attr, None)
        if v is not None:
            return v
    return None


def _element_label(el) -> str:
    if el is None:
        return "?"
    v = getattr(el, "label", None)
    if v in (None, ""):
        v = getattr(el, "name", None)
    uid = _unique_id(el)
    t = getattr(el, "element_type", type(el).__name__)
    base = str(v) if v not in (None, "") else (f"{t}_{uid}" if uid is not None else t)
    st_node = getattr(el, "structural_node", None)
    st_elem = getattr(el, "structural_elem", None)
    if st_node is not None:
        return f"{base}  [Node]"
    if st_elem is not None:
        return f"{base}  [{type(st_elem).__name__}]"
    return base


def _parse_filter(flt: str):
    type_hint = None
    id_hint = None
    text = (flt or "").strip().lower()
    if ":" in text:
        head, tail = text.split(":", 1)
        head = head.strip()
        if head in ("point", "node", "line", "frame", "link", "polygon", "area", "solid"):
            type_hint = head
            text = tail.strip()
    if text.startswith("#"):
        try:
            id_hint = int(text[1:])
            text = ""
        except ValueError:
            pass
    return type_hint, id_hint, text


def _matches(el, type_name: str, text_hint: str, id_hint) -> bool:
    if id_hint is not None:
        return _unique_id(el) == id_hint
    if not text_hint:
        return True
    label = _element_label(el).lower()
    if text_hint in label:
        return True
    return text_hint in str(_unique_id(el)).lower()


def _scene_groups(math_model) -> list[tuple[str, list]]:
    if math_model is None:
        return []
    out: list[tuple[str, list]] = []
    for title, attr in (
        ("Node (0D)", "nodes"),
        ("Frame (1D)", "frames"),
        ("Area (2D)", "areas"),
        ("Link (1D)", "links"),
    ):
        pool = getattr(math_model, attr, None)
        items = list(pool.values()) if isinstance(pool, dict) else list(pool or [])
        if items:
            out.append((title, items))
    return out


class OutlinerPanel(PanelBase):

    panel_name = "outliner"
    title = "Outliner"
    category = Category.VIEW
    quick = True
    menu_label = "Outliner"
    icon = "list"
    shortcut = "F9"
    context = ("app",)

    def __init__(self, app=None, **overrides):
        super().__init__(app=app, **overrides)
        self.visible = False
        self._filter = ""
        self._open_groups: set[str] = set()
        self._scroll_to_id = None
        self._first_open = True

    def open(self, **kw) -> None:
        self.visible = True
        self._first_open = True

    def close(self) -> None:
        self.visible = False

    def _math_model(self):
        ps = getattr(self.app, "project_service", None)
        proj = getattr(ps, "project", None) if ps else None
        return getattr(proj, "math_model", None) if proj else None

    def _sel_mgr(self):
        eng = getattr(self.app, "engine", None) if self.app else None
        return getattr(eng, "sel_mgr", None) if eng else None

    def _selected_ids(self) -> set:
        sm = self._sel_mgr()
        if sm is None:
            return set()
        try:
            return {_unique_id(e) for e in sm.get_selected()}
        except Exception:
            return set()

    def on_selection_changed(self, selected: list) -> None:
        if selected:
            self._scroll_to_id = _unique_id(selected[0])

    def draw_content(self) -> None:
        if self._first_open and not getattr(self, "standalone", False):
            imgui.set_next_window_pos(imgui.ImVec2(280, 120), imgui.Cond_.first_use_ever)
            imgui.set_next_window_size(imgui.ImVec2(260, 520), imgui.Cond_.first_use_ever)
            self._first_open = False

        imgui.set_next_item_width(-1)
        changed, flt = imgui.input_text_with_hint(
            "##outliner_flt", "Ara (etiket, #id, line:)", self._filter,
        )
        if changed:
            self._filter = flt
        imgui.separator()

        model = self._math_model()
        if model is None:
            imgui.text_colored(imgui.ImVec4(0.6, 0.4, 0.4, 1.0), "Proje yok")
            return

        flt_clean = self._filter.strip()
        type_hint, id_hint, text_hint = _parse_filter(flt_clean)
        force_open = bool(flt_clean)
        selected_ids = self._selected_ids()

        groups = _scene_groups(model)
        if not groups:
            imgui.text_disabled("Henüz eleman yok")
            return

        for type_name, elements in groups:
            if type_hint and type_hint not in type_name.lower():
                continue
            filtered = [e for e in elements if _matches(e, type_name, text_hint, id_hint)]
            if not filtered:
                continue

            header = f"{type_name} ({len(filtered)})##tree_{type_name}"
            if force_open:
                imgui.set_next_item_open(True, imgui.Cond_.once)
            if not imgui.collapsing_header(header):
                continue

            imgui.indent(10)
            for el in filtered[:250]:
                label = _element_label(el)
                uid = _unique_id(el)
                is_selected = uid in selected_ids
                clicked = imgui.selectable(f"{label}##tree_{id(el)}", is_selected)[0]
                if self._scroll_to_id == uid:
                    imgui.set_scroll_here_y(0.3)
                    self._scroll_to_id = None
                if clicked:
                    self._select_element(el)
            if len(filtered) > 250:
                imgui.text_colored(imgui.ImVec4(0.6, 0.6, 0.6, 1.0), f"... ve {len(filtered) - 250} daha")
            imgui.unindent(10)

    def _select_element(self, el) -> None:
        sm = self._sel_mgr()
        if sm is None:
            return
        if hasattr(sm, "select_only"):
            sm.select_only(el)
        elif hasattr(sm, "select_multiple"):
            sm.select_multiple([el], mode=SelectionMode.REPLACE)
