# ui/inspector/widgets.py
from __future__ import annotations

from imgui_bundle import imgui

from ui.widgets.color_picker import color_edit3


def _scene_groups(scene, math_model=None) -> list[tuple[str, list]]:
    """Projedeki tüm çizilen elemanları (0D..3D + Grid) ve bağımsız analiz elemanlarını toplar."""
    groups: list[tuple[str, list]] = []

    if scene is not None:
        grid = getattr(scene, "grid", None)
        if grid is not None:
            groups.append(("Grid", [grid]))

        for title, attr in (
            ("Point (0D)", "points"),
            ("Line (1D)", "lines"),
            ("Polygon (2D)", "polygons"),
            ("Solid (3D)", "solids"),
        ):
            pool = getattr(scene, attr, None)
            items = list(pool.values()) if isinstance(pool, dict) else list(pool or [])
            if items:
                groups.append((title, items))

    if math_model is not None:
        for title, attr, geom_attr in (
            ("Node (Bağımsız)", "nodes", "point"),
            ("Frame (Bağımsız)", "frames", "line"),
            ("Area (Bağımsız)", "areas", "polygon"),
            ("Link (Bağımsız)", "links", "line"),
            ("Solid (Bağımsız)", "solids", "solid"),
        ):
            pool = getattr(math_model, attr, None)
            raw = list(pool.values()) if isinstance(pool, dict) else list(pool or [])
            items = [el for el in raw if getattr(el, geom_attr, None) is None]
            if items:
                groups.append((title, items))

    return groups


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
        if head in ("point", "node", "line", "frame", "link", "polygon", "area", "solid", "grid"):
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


def _copy_to_clipboard(text: str):
    try:
        imgui.set_clipboard_text(text)
    except Exception:
        pass


def _col(r, g, b, a=1.0) -> imgui.ImVec4:
    return imgui.ImVec4(float(r), float(g), float(b), float(a))


# ----------------------------------------------------------------------
# Action
# ----------------------------------------------------------------------
def _trigger_action(action, obj, app) -> None:
    if action.command is not None:
        cmd_obj = action.command(obj) if callable(action.command) else action.command
        if cmd_obj is not None and app is not None:
            app.put_command(cmd_obj)
    elif action.callback is not None and app is not None:
        action.callback(obj, app)


def draw_group_actions(controller, group_idx: int, actions: list, app=None) -> None:
    if not actions:
        return
    obj = controller.active_objects[0] if getattr(controller, "active_objects", None) else None
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(4, 4))
    try:
        for ai, act in enumerate(actions):
            if ai > 0:
                imgui.same_line()
            if not act.enabled:
                imgui.begin_disabled()
            btn_text = f"{act.icon} {act.label}" if act.icon else act.label
            clicked = imgui.button(f"{btn_text}##grp_{group_idx}_act_{ai}")
            hovered = imgui.is_item_hovered()
            if not act.enabled:
                imgui.end_disabled()
            if act.tooltip and hovered:
                imgui.set_tooltip(act.tooltip)
            if clicked:
                _trigger_action(act, obj, app)
    finally:
        imgui.pop_style_var(1)


def _draw_action_field(controller, field_key, action, app=None):
    label = f"{action.icon} {action.label}" if action.icon else action.label
    obj = controller.active_objects[0] if getattr(controller, "active_objects", None) else None

    if not action.enabled:
        imgui.begin_disabled()

    btn_w = action.width if action.width > 0 else -1.0
    clicked = imgui.button(f"{label}##action_{field_key}", imgui.ImVec2(btn_w, 0))
    hovered = imgui.is_item_hovered()

    if not action.enabled:
        imgui.end_disabled()

    if action.tooltip and hovered:
        imgui.set_tooltip(action.tooltip)

    if clicked:
        _trigger_action(action, obj, app)


# ----------------------------------------------------------------------
# Schema dispatch
# ----------------------------------------------------------------------
def _combo_catalog_items(names: list[str], cur: str, mixed: bool) -> tuple[bool, str | None]:
    items = list(names)
    if mixed:
        items.insert(0, "<Karışık>")
        idx = 0
    else:
        if cur and cur not in items:
            items.insert(0, cur)
        idx = items.index(cur) if cur in items else -1
    if not items:
        return False, None
    changed, new_idx = imgui.combo("##v", idx, items)
    if not changed or not (0 <= new_idx < len(items)):
        return False, None
    picked = items[new_idx]
    if mixed and picked == "<Karışık>":
        return False, None
    return True, picked


def draw_schema_field(controller, field, catalog, app=None) -> bool:
    from ui.inspector.adapters import MIXED
    from ui.inspector.schemas import get_path

    key = field.key
    value = get_path(controller.draft_values(), key)
    mixed = value == MIXED

    imgui.table_next_row()
    imgui.table_set_column_index(0)
    imgui.align_text_to_frame_padding()
    label = field.label or key
    if field.unit:
        label = f"{label} {field.unit}"
    imgui.text(label)

    imgui.table_set_column_index(1)
    imgui.set_next_item_width(-1)
    imgui.push_id(key)
    try:
        changed, new_value = _dispatch_schema(controller, field, value, mixed, catalog, app)
    finally:
        imgui.pop_id()

    if changed:
        controller.set_draft_value(key, new_value)
        return True
    return False


def _dispatch_schema(controller, field, value, mixed, catalog, app=None):
    kind = field.kind

    if kind == "action" and field.action is not None:
        _draw_action_field(controller, field.key, field.action, app)
        return False, None

    if kind == "bool":
        v = False if mixed else bool(value)
        c, nv = imgui.checkbox("##v", v)
        return c, bool(nv)

    if kind == "int":
        v = 0 if mixed else int(value or 0)
        c, nv = imgui.input_int("##v", v)
        return c, int(nv)

    if kind == "float":
        v = 0.0 if mixed else float(value or 0.0)
        c, nv = imgui.input_float("##v", v, step=field.step, format=field.format)
        return c, float(nv)

    if kind == "str":
        v = "" if mixed else str(value or "")
        c, nv = imgui.input_text("##v", v)
        return c, str(nv)

    if kind == "color":
        if mixed or not isinstance(value, (list, tuple)) or len(value) < 3:
            rgb = [0.8, 0.8, 0.8]
        else:
            rgb = [float(value[0]), float(value[1]), float(value[2])]
        c, nv = color_edit3("", rgb)
        if not c:
            return False, None
        alpha = value[3] if isinstance(value, (list, tuple)) and len(value) > 3 else 1.0
        return True, [*nv, alpha]

    if kind == "enum":
        choices = list(field.choices or [])
        cur = "" if mixed else (str(value) if value is not None else "")
        c, picked = _combo_catalog_items(choices, cur, mixed)
        if c and picked is not None:
            return True, picked
        return False, None

    if kind == "info":
        imgui.text_disabled("<Karışık>" if mixed else (str(value) if value is not None else "—"))
        return False, None

    if kind == "section_ref":
        if catalog is None:
            imgui.text_disabled("(catalog yok)")
            return False, None
        names = catalog.list_sections()
        cur = "" if mixed else (getattr(value, "name", "") if value else "")
        c, picked = _combo_catalog_items(names, cur, mixed)
        if c and picked is not None:
            sec = catalog.get_section(picked)
            if sec is not None:
                return True, sec
        return False, None

    if kind == "material_ref":
        if catalog is None:
            imgui.text_disabled("(catalog yok)")
            return False, None
        names = catalog.list_materials()
        cur = "" if mixed else (getattr(value, "name", "") if value else "")
        c, picked = _combo_catalog_items(names, cur, mixed)
        if c and picked is not None:
            mat = catalog.get_material(picked)
            if mat is not None:
                return True, mat
        return False, None

    if kind == "link_prop_ref":
        if catalog is None:
            imgui.text_disabled("(catalog yok)")
            return False, None
        names = catalog.list_link_props()
        cur = "" if mixed else (getattr(value, "name", "") if value else "")
        c, picked = _combo_catalog_items(names, cur, mixed)
        if c and picked is not None:
            lp = catalog.get_link_prop(picked)
            if lp is not None:
                return True, lp
        return False, None

    if kind == "string_select":
        if catalog is not None and field.key == "section_name" and hasattr(catalog, "list_area_sections"):
            names = catalog.list_area_sections()
            cur = "" if mixed else str(value or "")
            c, picked = _combo_catalog_items(names, cur, mixed)
            if c and picked is not None:
                return True, picked
            return False, None
        v = "" if mixed else str(value or "")
        c, nv = imgui.input_text("##v", v)
        return c, str(nv)

    imgui.text_disabled(repr(value)[:80] if value is not None else "—")
    return False, None