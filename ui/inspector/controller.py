# ui/inspector/controller.py
from __future__ import annotations

from typing import Any

import app.commands as cmd
from ui.inspector.adapters import element_to_values
from ui.helpers.schemas import get_path, schema_for_object, set_path

MIXED = "__MIXED__"


def _shallow_copy(v):
    if isinstance(v, dict):
        return {k: _shallow_copy(x) for k, x in v.items()}
    if isinstance(v, list):
        return list(v)
    return v


class InspectorController:
    MIXED = MIXED

    def __init__(self, app=None, catalog=None):
        self._app = app
        self.catalog = catalog
        self.objects: list = []
        self._original: dict[int, dict] = {}
        self._draft: dict[int, dict] = {}
        self._dirty: bool = False
        self.active_type: str | None = None

    @property
    def active_objects(self) -> list:
        if self.active_type is None:
            return list(self.objects)
        return [o for o in self.objects if type(o).__name__ == self.active_type]

    def set_selection(self, elements) -> None:
        self.objects = list(elements or [])
        types = {type(o).__name__ for o in self.objects}
        if len(types) == 1:
            self.active_type = next(iter(types))
        elif self.active_type not in types:
            self.active_type = None
        self.load_values()

    def set_active_type(self, type_name: str | None) -> None:
        self.active_type = type_name

    def clear(self) -> None:
        self.objects = []
        self._original.clear()
        self._draft.clear()
        self._dirty = False

    def refresh_from_scene(self) -> None:
        self.load_values()

    def schema(self):
        if not self.objects:
            return []
        return schema_for_object(self.objects[0])

    def _analysis_data_for(self, obj):
        if type(obj).__name__ not in ("Polygon", "Area"):
            return getattr(obj, "analysis_data", None)
        poly = getattr(obj, "polygon", obj)
        ps = getattr(self._app, "project_service", None) if self._app is not None else None
        proj = getattr(ps, "project", None) or getattr(self._app, "current_project", None)
        if proj is not None and hasattr(proj, "polygon_analysis_data"):
            return proj.polygon_analysis_data(poly)
        return getattr(poly, "analysis_data", None)
    
    def load_values(self) -> None:
        self._original.clear()
        self._draft.clear()
        self._dirty = False
        for o in self.objects:
            uid = getattr(o, "unique_id", id(o))
            vals = element_to_values(
                o,
                analysis_data=self._analysis_data_for(o),
                catalog=self.catalog,
            )
            self._original[uid] = _shallow_copy(vals)
            self._draft[uid] = _shallow_copy(vals)

    def draft_values(self) -> dict:
        if not self.objects:
            return {}
        if len(self.objects) == 1:
            uid = getattr(self.objects[0], "unique_id", id(self.objects[0]))
            return self._draft.get(uid, {})
        drafts = [self._draft.get(getattr(o, "unique_id", id(o)), {}) for o in self.objects]
        return _common_of(drafts)

    def set_draft_value(self, key: str, value: Any) -> None:
        for obj in self.objects:
            uid = getattr(obj, "unique_id", id(obj))
            draft = self._draft.get(uid)
            if draft is None:
                continue
            set_path(draft, key, value)
            if key == "section_name" and self.catalog is not None:
                sec = self.catalog.get_area_section(str(value or ""))
                if sec is not None:
                    mat = getattr(sec, "material", None)
                    draft["area_section"] = f"{sec.name} ({sec.area_type}, t={sec.thickness:g})"
                    draft["material_info"] = getattr(mat, "name", "—") if mat is not None else "—"
                else:
                    draft["area_section"] = f"{value} (tanımsız)" if value else "—"
                    draft["material_info"] = "—"
        self._dirty = True

    def is_dirty(self) -> bool:
        for o in self.objects:
            uid = getattr(o, "unique_id", id(o))
            if self._draft.get(uid) != self._original.get(uid):
                return True
        return False

    def apply(self) -> bool:
        if self._app is None:
            return False
        changed = False
        for o in self.objects:
            uid = getattr(o, "unique_id", id(o))
            flat = self._diff(uid)
            if not flat:
                continue
            changes = self._flatten_for_edit(o, flat)
            if not changes:
                continue
            self._app.put_command(cmd.UpdateElementFields(
                element_uid=int(o.unique_id),
                changes=changes,
            ))
            self._original[uid] = _shallow_copy(self._draft[uid])
            changed = True
        self._dirty = False
        return changed

    def cancel(self) -> None:
        for uid, vals in self._original.items():
            self._draft[uid] = _shallow_copy(vals)
        self._dirty = False

    def mark_dirty(self) -> None:
        for o in self.objects:
            mark = getattr(o, "mark_dirty", None)
            if callable(mark):
                mark()

    def _diff(self, uid: int) -> dict:
        orig = self._original.get(uid, {})
        draft = self._draft.get(uid, {})
        out: dict = {}
        _collect_changes(orig, draft, "", out)
        return out

    def _flatten_for_edit(self, element, flat: dict) -> dict:
        out: dict = {}
        restraint_changed = False
        for key, val in flat.items():
            if "." in key:
                if key.startswith("restraint."):
                    restraint_changed = True
                continue
            out[key] = val
        if restraint_changed:
            draft = self._draft.get(getattr(element, "unique_id", id(element)), {})
            rv = draft.get("restraint", {}) if isinstance(draft, dict) else {}
            out["restraint"] = {
                key: bool(rv.get(key, False))
                for key in ("ux", "uy", "uz", "rx", "ry", "rz")
            }
        return out


def _collect_changes(orig, draft, prefix, out):
    if isinstance(orig, dict) and isinstance(draft, dict):
        for k in draft:
            sub = f"{prefix}.{k}" if prefix else k
            _collect_changes(orig.get(k), draft[k], sub, out)
        return
    if isinstance(orig, list) and isinstance(draft, list):
        if orig != draft:
            out[prefix] = list(draft)
        return
    if orig != draft:
        out[prefix] = draft


def _common_of(dicts):
    if not dicts:
        return {}
    if len(dicts) == 1:
        return dicts[0]

    def _keys(d, prefix=""):
        out = set()
        for k, v in d.items():
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                out |= _keys(v, full)
            else:
                out.add(full)
        return out

    all_keys = _keys(dicts[0])
    result = {}
    for key in all_keys:
        vals = [get_path(d, key) for d in dicts]
        first = vals[0]
        set_path(result, key, first if all(v == first for v in vals) else MIXED)
    return result