# ui/inspector/widgets.py
from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from domain.definition import AreaSection, LinkProp, Material, Section
from ui.widgets.color_picker import color_edit3


_SKIP = frozenset({
    "element_type", "unique_id", "pick_id", "needs_update",
    "show_axes_override", "connected", "dof_indices", "loads",
    "is_selected", "source_node_id",
    "node_i", "node_j", "nodes", "dist_loads",
})


def _scene_groups(scene, math_model=None):
    src = math_model or scene
    out = [
        ("Node", _collect(src, "Node")),
        ("Frame", _collect(src, "Frame")),
        ("Area", _collect(src, "Area")),
        ("Link", _collect(src, "Link")),
        ("Polygon", _collect(src, "Polygon")),
        ("Line", _collect(scene or math_model, "Line") or _collect(math_model, "Line")),
    ]
    return out


def _collect(scene, type_name):
    attr_map = {
        "Node": "nodes", "Frame": "frames",
        "Area": "areas", "Polygon": "polygons", "Line": "lines",
    }
    attr = attr_map.get(type_name)
    if attr and hasattr(scene, attr):
        seq = getattr(scene, attr) or []
        if isinstance(seq, dict):
            return list(seq.values())
        if isinstance(seq, (list, tuple, set)):
            return list(seq)
        try:
            return list(seq)
        except TypeError:
            pass
    if hasattr(scene, "iter_elements"):
        try:
            return list(scene.iter_elements(type=type_name))
        except (TypeError, AttributeError):
            pass
    if hasattr(scene, "all_elements"):
        elems = scene.all_elements
        if isinstance(elems, dict):
            elems = elems.values()
        return [e for e in elems
                if getattr(e, "element_type", type(e).__name__) == type_name]
    return []


def _element_label(el) -> str:
    if el is None:
        return "?"
    v = getattr(el, "label", None)
    if v not in (None, ""):
        return str(v)
    v = getattr(el, "name", None)
    if v not in (None, ""):
        return str(v)
    uid = _unique_id(el)
    t = getattr(el, "element_type", type(el).__name__)
    if uid is not None:
        return f"{t}_{uid}"
    return f"{t}@{hex(id(el) & 0xFFFF)}"


def _parse_filter(flt: str):
    type_hint = None
    id_hint = None
    text = flt
    if ":" in text:
        head, tail = text.split(":", 1)
        if head in ("node", "frame", "area", "polygon"):
            type_hint = head
            text = tail.strip()
    if text.startswith("#"):
        try:
            id_hint = int(text[1:])
            text = ""
        except ValueError:
            pass
    return type_hint, id_hint, text.strip()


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
def _draw_action_field(controller, field_key, action, app=None):
    label = action.icon if action.icon else action.label
    obj = None
    if getattr(controller, "active_objects", None):
        obj = controller.active_objects[0]

    if not action.enabled:
        imgui.begin_disabled()

    btn_w = action.width if action.width > 0 else -1.0
    clicked = imgui.button(f"{label}##action_{field_key}", imgui.ImVec2(btn_w, 0))
    hovered = imgui.is_item_hovered()

    if not action.enabled:
        imgui.end_disabled()

    if action.tooltip and hovered:
        imgui.set_tooltip(action.tooltip)

    if not clicked:
        return

    if action.command is not None:
        cmd_obj = action.command(obj) if callable(action.command) else action.command
        if cmd_obj is not None and app is not None:
            app.put_command(cmd_obj)
    elif action.callback is not None and app is not None:
        action.callback(obj, app)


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
        rgb = list(value[:3]) if (value and len(value) >= 3) else [0.5] * 3
        c, nv = color_edit3("",rgb)
        if not c:
            return False, None
        alpha = value[3] if value and len(value) > 3 else 1.0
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

    if kind == "list_object":
        return _draw_list_object(controller, field, value, mixed, catalog, app)

    if kind == "list":
        items = value if isinstance(value, (list, tuple)) else []
        imgui.text_disabled(f"({len(items)})")
        for it in list(items)[:30]:
            imgui.bullet_text(str(it))
        return False, None

    imgui.text_disabled(repr(value)[:80] if value is not None else "—")
    return False, None


def _draw_list_object(controller, field, value, mixed, catalog, app=None):
    items = list(value) if isinstance(value, list) else []
    changed = False
    new_items = [dict(it) if isinstance(it, dict) else it for it in items]

    if imgui.button(f"+ {field.label or field.key}"):
        new_items.append(_blank_item(field))
        changed = True
    imgui.same_line()
    imgui.text_disabled(f"({len(new_items)})")

    item_schema = field.item_schema or []
    for i, it in enumerate(new_items):
        imgui.push_id(f"{field.key}_{i}")
        try:
            header = f"{i}: {it.get('pattern_name', '?')}##item"
            open_ = imgui.collapsing_header(header)
            if open_:
                imgui.indent(12)
                for sub in item_schema:
                    sub_val = it.get(sub.key)
                    sub_changed, sub_new = _dispatch_schema(
                        controller, sub, sub_val, False, catalog, app,
                    )
                    if sub_changed:
                        it[sub.key] = sub_new
                        changed = True
                imgui.unindent(12)
            if imgui.button(f"Sil##{i}"):
                new_items.pop(i)
                changed = True
                break
        finally:
            imgui.pop_id()

    return changed, new_items if changed else None


def _blank_item(field):
    item = {}
    for sub in (field.item_schema or []):
        if sub.kind == "bool":
            item[sub.key] = False
        elif sub.kind == "int":
            item[sub.key] = 0
        elif sub.kind == "float":
            item[sub.key] = 0.0
        elif sub.kind == "enum" and sub.choices:
            item[sub.key] = sub.choices[0]
        else:
            item[sub.key] = ""
    return item