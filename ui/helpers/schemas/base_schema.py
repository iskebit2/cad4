# ui/helpers/schemas/base_schema.py
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal, Any, Callable, Union as _Union, get_args as _get_args, get_origin as _get_origin, get_type_hints as _get_type_hints
import dataclasses as _dc
import types as _types

import numpy as np

import app.commands as cmd
from data.enums import DistType, PolygonType
from domain.ucs import UCS as ViewUCS
from viewport.viewport import ViewportRenderKind, VolumeClipMode

DEFAULT_PALETTE = [
    (0.90, 0.90, 0.90), (0.55, 0.55, 0.55), (0.20, 0.20, 0.20),
    (0.95, 0.30, 0.25), (0.95, 0.55, 0.20), (0.95, 0.85, 0.25),
    (0.35, 0.85, 0.40), (0.25, 0.75, 0.90), (0.30, 0.50, 0.95),
    (0.60, 0.35, 0.90), (0.90, 0.35, 0.70), (0.60, 0.40, 0.20),
]

PRESETS = {
    "restraints": {
        "Serbest":  {"ux": False, "uy": False, "uz": False,
                     "rx": False, "ry": False, "rz": False},
        "Mafsal":   {"ux": True,  "uy": True,  "uz": True,
                     "rx": False, "ry": False, "rz": False},
        "Ankastre": {"ux": True,  "uy": True,  "uz": True,
                     "rx": True,  "ry": True,  "rz": True},
    },

    "cardinal": {
        "Center": 10,
        "Top Left": 1,
        "Top Center": 2,
        "Top Right": 3,
    },
}

VECTOR_SCHEMAS = {
    "restraint": {
        "components": [
            ("ux", "UX"), ("uy", "UY"), ("uz", "UZ"),
            ("rx", "RX"), ("ry", "RY"), ("rz", "RZ"),
        ],
        "presets": "restraints",
    },

    "spring": {
        "components": [
            ("u1", "U1"), ("u2", "U2"), ("u3", "U3"),
            ("r1", "R1"), ("r2", "R2"), ("r3", "R3"),
        ],
    },

    "mass": {
        "components": [
            ("m1", "M1"), ("m2", "M2"), ("m3", "M3"),
            ("i1", "I1"), ("i2", "I2"), ("i3", "I3"),
        ],
    },
}

WriteMode = Literal["buffered", "immediate"]

IMMEDIATE_TARGET_TYPES: frozenset[str] = frozenset({
    "Viewport",
    "ViewportUCSProxy",
    "ViewportVolumeProxy",
    "ViewportFilterProxy",
    "Plane",
    "Plane2DView",
    "Grid",
})

@dataclass
class Field:
    key: str
    kind: str = "auto"
    label: str | None = None
    choices: list | None = None
    editable: bool = True
    step: float = 0.1
    format: str = "%.3f"
    unit: str | None = None
    action: "Action | None" = None
    getter: Callable[[Any], Any] | None = None
    setter: Callable[[Any, Any], Any] | None = None
    mode: str | None = None      # None = hedeften otomatik | "buffered" | "immediate"
    bulk_setter: bool = False
    needs_app: bool = False

@dataclass
class Action:
    label: str
    callback: Callable[[Any, Any], Any] | None = None
    command: Any = None
    schema: str | None = None
    icon: str | None = None
    tooltip: str | None = None
    enabled: bool = True

@dataclass
class Group:
    title: str
    fields: list[Field] = field(default_factory=list)
    default_open: bool = False
    actions: list[Action | tuple] = field(default_factory=list)
    items: list["Field | Table"] = field(default_factory=list)   # ← yeni

@dataclass
class Table:
    title: str
    columns: list[str]                # sütun başlıkları
    rows: list[list[Any]]             # satır verileri
    default_open: bool = True

@dataclass
class Section:
    """Bir şemanın en üst öğesi: grup + tablo karışık olabilir."""
    title: str
    items: list[Group | Table] = field(default_factory=list)
    default_open: bool = True

def default_write_mode(target: Any) -> WriteMode:
    """Hedef nesneye göre şemanın varsayılan yazma politikasını döndürür."""
    if target is None:
        return "buffered"
    sample = target[0] if isinstance(target, (list, tuple)) and target else target
    if sample is None:
        return "buffered"

    explicit = getattr(sample, "__write_mode__", None)
    if explicit in ("buffered", "immediate"):
        return explicit

    tname = type(sample).__name__
    if tname in IMMEDIATE_TARGET_TYPES:
        return "immediate"

    return "buffered" if hasattr(sample, "unique_id") else "immediate"

def _resolve_app_project(app):
    if app is None:
        return None
    proj = getattr(app, "current_project", None)
    if proj is not None:
        return proj
    ps = getattr(app, "project_service", None)
    return getattr(ps, "project", None) if ps else None


def _put_cmd(app, command) -> None:
    if app is not None and hasattr(app, "put_command") and command is not None:
        app.put_command(command)

def _common_header() -> Group:
    return Group(
        title="Genel",
        fields=[
            Field("label", "str", "Etiket"),
            Field("is_selected", "bool", "Seçili"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk"),
            Field("unique_id", "int", "ID", editable=False),
            Field("element_type", "str", "Tip", editable=False),
        ],
        default_open=True,
    )


def _strip_optional(tp):
    origin = _get_origin(tp)
    if origin is not _Union and origin is not getattr(_types, "UnionType", None):
        return tp
    non_none = [a for a in _get_args(tp) if a is not type(None)]
    return non_none[0] if len(non_none) == 1 else tp


_HINTS_CACHE: dict[type, dict] = {}
_GENERIC_GROUP_TITLES = {"genel", "general", "geometry", "geometri", "section", "kesit", "material", "malzeme", "load", "yük", "analysis", "analiz"}


def _hints(cls) -> dict:
    if cls not in _HINTS_CACHE:
        try:
            _HINTS_CACHE[cls] = _get_type_hints(cls)
        except Exception:
            _HINTS_CACHE[cls] = {}
    return _HINTS_CACHE[cls]

def _guess_group_for(name: str) -> str:
    n = name.lower()
    if any(k in n for k in ("load", "yük")):                   return "Yükler"
    if any(k in n for k in ("material", "mat")):               return "Malzeme"
    if any(k in n for k in ("section", "kesit")):              return "Kesit"
    if any(k in n for k in ("node", "nokta", "point")):        return "Geometri"
    if any(k in n for k in ("x", "y", "z", "coord", "pos", "elev", "kot")): return "Geometri"
    if any(k in n for k in ("analysis", "analiz", "case", "combo")): return "Analiz"
    return "Genel"


def _field_from_value_and_type(name: str, tp, editable: bool = True) -> Field:
    if isinstance(tp, type) and issubclass(tp, Enum):
        return Field(name, kind="enum", editable=editable)
    origin, args = _get_origin(tp), _get_args(tp)
    if origin is tuple and len(args) == 3 and all(a is float for a in args) and name in ("color", "renk"):
        return Field(name, kind="color", editable=editable)
    if isinstance(tp, type) and _dc.is_dataclass(tp):
        return Field(name, kind="dataclass_ref", editable=editable)
    if tp in (dict, list, tuple) or origin in (dict, list, tuple):
        return Field(name, kind="readonly", editable=False)
    if tp in (bool, int, float, str) or tp is type(None):
        return Field(name, kind="auto", editable=editable)
    return Field(name, kind="readonly", editable=False)

def generic_schema_for(obj) -> list[Group]:
    if obj is None:
        return []
    cls = type(obj)
    hints = _hints(cls)
    fmap = {f.name: f for f in _dc.fields(obj)} if _dc.is_dataclass(obj) else {}

    groups: dict[str, list[Field]] = {}
    order: list[str] = []

    def add(title: str, fld: Field) -> None:
        if title not in groups:
            groups[title] = []
            order.append(title)
        groups[title].append(fld)

    for name, f in fmap.items():
        tp = _strip_optional(hints.get(name, f.type))
        add(_guess_group_for(name), _field_from_value_and_type(name, tp))

    for name, attr in vars(cls).items():
        if name.startswith("_") or name in fmap or not isinstance(attr, property):
            continue
        try:
            cur = getattr(obj, name)
        except Exception:
            continue
        tp = _strip_optional(_get_type_hints(attr.fget).get("return", type(cur))) if attr.fget else type(cur)
        add(_guess_group_for(name), _field_from_value_and_type(name, tp, editable=False))

    if not groups and hasattr(obj, "__dict__"):
        for name, cur in vars(obj).items():
            if not name.startswith("_"):
                add(_guess_group_for(name), _field_from_value_and_type(name, type(cur)))

    return [Group(t, groups[t], default_open=t.lower() in _GENERIC_GROUP_TITLES) for t in order]
