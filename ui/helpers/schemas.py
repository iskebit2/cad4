# ui/helpers/schemas.py
from __future__ import annotations

import dataclasses as _dc
import types as _types
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Union as _Union, get_args as _get_args, get_origin as _get_origin, get_type_hints as _get_type_hints

import app.commands as cmd
from data.enums import DistType, PolygonType

DEFAULT_PALETTE = [
    (0.90, 0.90, 0.90),
    (0.55, 0.55, 0.55),
    (0.20, 0.20, 0.20),
    (0.95, 0.30, 0.25),
    (0.95, 0.55, 0.20),
    (0.95, 0.85, 0.25),
    (0.35, 0.85, 0.40),
    (0.25, 0.75, 0.90),
    (0.30, 0.50, 0.95),
    (0.60, 0.35, 0.90),
    (0.90, 0.35, 0.70),
    (0.60, 0.40, 0.20),
]

RESTRAINT_PRESETS = {
    "Serbest":  (False, False, False, False, False, False),
    "Mafsal":   (True,  True,  True,  False, False, False),
    "Kayıcı":   (False, False, True,  False, False, False),
    "Ankastre": (True,  True,  True,  True,  True,  True),
}

PICKER_SCHEMAS = {
    "restraint": {
        "components": [
            ("ux", "UX"), ("uy", "UY"), ("uz", "UZ"),
            ("rx", "RX"), ("ry", "RY"), ("rz", "RZ"),
        ],
        "presets": RESTRAINT_PRESETS,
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


@dataclass
class Action:
    label: str
    callback: Callable[[Any, Any], Any] | None = None
    command: Any = None
    schema: str | None = None
    icon: str | None = None
    tooltip: str | None = None
    enabled: bool = True
    width: float = 0.0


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
    action: Action | None = None


@dataclass
class Group:
    title: str
    fields: list[Field] = field(default_factory=list)
    default_open: bool = False
    actions: list[Any] = field(default_factory=list)


def get_path(d: dict, path: str):
    cur = d
    for p in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(p)
        elif isinstance(cur, (list, tuple)) and p.isdigit():
            idx = int(p)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur


def set_path(d: dict, path: str, value) -> None:
    parts = path.split(".")
    cur = d
    for i, p in enumerate(parts[:-1]):
        next_p = parts[i + 1]
        is_next_int = next_p.isdigit()
        if isinstance(cur, dict):
            if p not in cur or cur[p] is None:
                cur[p] = [] if is_next_int else {}
            cur = cur[p]
        elif isinstance(cur, list):
            idx = int(p)
            while len(cur) <= idx:
                cur.append([] if is_next_int else {})
            cur = cur[idx]
    last_p = parts[-1]
    if isinstance(cur, list):
        cur[int(last_p)] = value
    elif isinstance(cur, dict):
        cur[last_p] = value


PANEL_LINKS: dict[str, list[tuple[str, str, str]]] = {
    "Node":    [("joint_load", "Yük / Kütle", "⚡")],
    "Point":   [("joint_load", "Yük / Kütle", "⚡")],
    "Frame":   [("frame_load", "Çubuk Yükleri", "⚡"),
                ("definition", "Kesit Tanımları", "⚙")],
    "Link":    [("definition", "Link Tanımları", "⚙")],
    "Area":    [("load_assign", "Alan Yükleri", "⚡")],
    "Polygon": [
        ("polygon_properties", "Poligon Paneli", "⬡"),
        ("polygon_frame_assoc", "Frame Assoc", "⛓"),
        ("polygon_assign_load", "Yük Ata", "⚡"),
        ("polygon_frame_transfer", "Yük Aktarımı", "⇄"),
    ],
    "Solid":   [("definition", "Malzeme Tanımları", "⚙")],
}


def _common_header() -> Group:
    return Group(
        title="Genel",
        fields=[
            Field("label", "str", "Etiket"),
            Field("is_selected", "bool", "Seçili"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk"),
            Field("unique_id", "int", "ID", None, False),
            Field("element_type", "str", "Tip", None, False),
        ],
        default_open=True,
    )


def point_schema(obj=None) -> list[Group]:
    return [
        _common_header(),
        Group(
            title="Konum",
            fields=[
                Field("x", "float", "X", step=0.1, format="%.3f"),
                Field("y", "float", "Y", step=0.1, format="%.3f"),
                Field("z", "float", "Z", step=0.1, format="%.3f"),
            ],
            default_open=False,
        ),
        Group(
            title="Yapısal",
            fields=[
                Field(
                    key="restraint",
                    label="Mesnet",
                    kind="command",
                    action=Action(label="Edit", schema="restraint"),
                ),
                Field(
                    key="spring",
                    label="Yay",
                    kind="command",
                    action=Action(label="Edit", schema="spring"),
                ),
                Field(
                    key="mass",
                    label="Kütle",
                    kind="command",
                    action=Action(label="Edit", schema="mass"),
                ),
                Field(
                    key="added_mass",
                    label="Ek Kütle",
                    kind="command",
                    action=Action(label="Edit", schema="mass"),
                ),
                Field(
                    key="loads",
                    label="Noktasal Yük",
                    kind="command",
                    action=Action(
                        label="Yük Ata",
                        command=lambda target: cmd.OpenPanel(
                            name="joint_load", kwargs={"target": target}
                        ),
                    ),
                ),
            ],
        ),
    ]


def line_schema(obj=None) -> list[Group]:
    tname = type(obj).__name__ if obj is not None else ""
    st = obj if tname in ("Frame", "Link") else getattr(obj, "structural_elem", None)
    st_name = type(st).__name__ if st is not None else ""

    groups = [
        _common_header(),
        Group(
            "Geometri",
            [
                Field("p1_text", "info", "Başlangıç (P1)"),
                Field("p2_text", "info", "Bitiş (P2)"),
                Field("length", "info", "Uzunluk"),
                Field("width", "float", "Çizgi Kalınlığı", step=0.5, format="%.2f"),
                Field("style", "enum", "Çizgi Stili", choices=["solid", "dashed", "dash_dot"]),
                Field("is_column", "bool", "Kolon"),
            ],
            default_open=True,
        ),
    ]

    if st_name == "Frame":
        groups.append(
            Group(
                "Frame",
                [
                    Field("section", "section_ref", "Kesit"),
                    Field("rotation_deg", "float", "Açı (°)", step=1.0, format="%.2f"),
                    Field("cardinal_pt", "str", "Kardinal Nokta"),
                    Field("load_transfer", "bool", "Yük Aktarımı"),
                ],
                default_open=True,
                actions=PANEL_LINKS.get("Frame", []),
            )
        )
    elif st_name == "Link":
        groups.append(
            Group(
                "Link",
                [
                    Field("propname", "link_prop_ref", "Link Prop"),
                ],
                default_open=True,
                actions=PANEL_LINKS.get("Link", []),
            )
        )

    return groups


def _open_polygon_tool(panel_name: str, label: str, icon: str) -> Action:
    return Action(
        label=label,
        icon=icon,
        callback=lambda obj, app: app.put_command(
            cmd.OpenPanel(
                name=panel_name,
                kwargs={"polygon_id": int(getattr(obj, "unique_id", 0))},
            )
        )
        if app is not None and hasattr(app, "put_command")
        else None,
    )


def polygon_schema(obj=None) -> list[Group]:
    tname = type(obj).__name__ if obj is not None else ""
    st = obj if tname == "Area" else getattr(obj, "structural_elem", None)

    poly_actions = [
        _open_polygon_tool("frame_assoc_panel", "Frame Assoc", "⛓"),
        _open_polygon_tool("polygon_assign_load", "Yük Ata", "⚡"),
        _open_polygon_tool("polygon_load_manager", "Yük Yönetimi", "☰"),
        _open_polygon_tool("polygon_wind_zones", "Rüzgar & Zone", "🌬"),
        _open_polygon_tool("frame_transfer_panel", "Yük Aktarımı", "⇄"),
    ]

    groups = [
        _common_header(),
        Group(
            "Poligon",
            [
                Field("poly_type", "enum", "Tip", choices=[pt.name for pt in PolygonType]),
                Field("dist_type", "enum", "Yük Dağılımı", choices=[dt.name for dt in DistType]),
                Field("vertex_count", "info", "Köşe Sayısı"),
                Field("assoc_count", "info", "Bağlı Çubuk"),
                Field("load_count", "info", "Atanan Yük"),
                Field("zone_dirs", "info", "Hesaplı Zone"),
                Field("show_zones_direction", "enum", "Rüzgar Yönü", choices=["", "01", "02"]),
            ],
            default_open=True,
            actions=poly_actions,
        ),
    ]
    if st is not None:
        groups.append(
            Group(
                "Area",
                [
                    Field("section_name", "string_select", "Alan Kesiti"),
                    Field("area_section", "info", "Kesit Detayı"),
                    Field("material_info", "info", "Malzeme"),
                    Field("thickness", "float", "Kalınlık", unit="mm"),
                ],
                default_open=True,
                actions=[
                    Action(
                        "Alan Yükleri",
                        icon="⚡",
                        callback=lambda _o, app: app.put_command(cmd.OpenPanel(name="load_assign"))
                        if app is not None and hasattr(app, "put_command")
                        else None,
                    )
                ],
            )
        )
    return groups


def solid_schema(obj=None) -> list[Group]:
    return [
        _common_header(),
        Group(
            "Solid",
            [
                Field("vertex_count", "info", "Köşe Sayısı"),
                Field("face_count", "info", "Yüzey Sayısı"),
                Field("material_name", "info", "Malzeme"),
                Field("solid_prop", "str", "Solid Prop"),
            ],
            default_open=True,
            actions=PANEL_LINKS.get("Solid", []),
        ),
    ]


def grid_schema(_obj=None) -> list[Group]:
    return [
        Group(
            "Aks Sistemi",
            [
                Field("x_summary", "info", "X Aksları"),
                Field("y_summary", "info", "Y Aksları"),
                Field("z_summary", "info", "Z Kotları"),
                Field("show_labels", "bool", "Etiket Göster"),
            ],
            default_open=True,
        ),
    ]


_SCHEMAS = {
    "Point": point_schema,
    "Node": point_schema,
    "Line": line_schema,
    "Frame": line_schema,
    "Link": line_schema,
    "Polygon": polygon_schema,
    "Area": polygon_schema,
    "Solid": solid_schema,
    "SolidElement": solid_schema,
    "Grid": grid_schema,
}


def schema_for(element_type: str, obj=None) -> list[Group]:
    fn = _SCHEMAS.get(element_type)
    if fn is None:
        return generic_schema_for(obj) if obj is not None else [
            Group("Genel", [Field("label", "str", "Etiket")], default_open=True)
        ]
    return fn(obj)


def schema_for_object(obj) -> list[Group]:
    if obj is None:
        return []
    return schema_for(type(obj).__name__, obj)


def multi_schema_for(objects: list) -> list[Group]:
    if not objects:
        return []
    first_type = type(objects[0]).__name__
    if all(type(o).__name__ == first_type for o in objects):
        base = schema_for(first_type, objects[0])
        out: list[Group] = []
        for grp in base:
            fields = [f for f in grp.fields if f.kind != "info"]
            if fields:
                out.append(Group(grp.title, fields, default_open=grp.default_open))
        return out
    return [_common_header()]


class CatalogAdapter:
    def __init__(self, app):
        self.app = app

    @property
    def _project(self):
        if self.app is None:
            return None
        cur = getattr(self.app, "current_project", None)
        if cur is not None:
            return cur
        ps = getattr(self.app, "project_service", None)
        return getattr(ps, "project", None) if ps else None

    def list_sections(self) -> list[str]:
        proj = self._project
        return sorted(proj.sections.keys()) if proj and getattr(proj, "sections", None) else []

    def get_section(self, name: str):
        proj = self._project
        return proj.sections.get(name) if proj and getattr(proj, "sections", None) else None

    def list_area_sections(self) -> list[str]:
        proj = self._project
        return sorted(proj.area_sections.keys()) if proj and getattr(proj, "area_sections", None) else []

    def get_area_section(self, name: str):
        proj = self._project
        return proj.area_sections.get(name) if proj and getattr(proj, "area_sections", None) else None

    def list_materials(self) -> list[str]:
        proj = self._project
        return sorted(proj.materials.keys()) if proj and getattr(proj, "materials", None) else []

    def get_material(self, name: str):
        proj = self._project
        return proj.materials.get(name) if proj and getattr(proj, "materials", None) else None

    def list_link_props(self) -> list[str]:
        proj = self._project
        cat = getattr(proj, "link_props", None) if proj else None
        return sorted(cat.keys()) if cat else []

    def get_link_prop(self, name: str):
        proj = self._project
        cat = getattr(proj, "link_props", None) if proj else None
        return cat.get(name) if cat else None


viewport_ucs_schema = [
    Group(
        "UCS / Plan",
        [
            Field("is_2d", "bool", "2D Plan Modu"),
            Field("origin", "float3", "Orijin"),
            Field("u", "float3", "U Ekseni"),
            Field("v", "float3", "V Ekseni"),
        ],
        default_open=True,
    ),
    Group(
        "Bilgi",
        [
            Field("normal", "float3", "Normal (salt okunur)", editable=False),
        ],
        default_open=False,
    ),
]

viewport_volume_schema = [
    Group(
        "U / V Sınırları",
        [
            Field("u_min", "float", "U Min", step=10.0, unit="mm"),
            Field("u_max", "float", "U Max", step=10.0, unit="mm"),
            Field("v_min", "float", "V Min", step=10.0, unit="mm"),
            Field("v_max", "float", "V Max", step=10.0, unit="mm"),
        ],
        default_open=True,
    ),
    Group(
        "Derinlik (-N / +N)",
        [
            Field("depth_minus", "float", "Alt (-N)", step=10.0, unit="mm"),
            Field("depth_plus", "float", "Üst (+N)", step=10.0, unit="mm"),
            Field("mode", "enum", "Clip Modu", choices=["intersect", "strict", "clip"]),
        ],
        default_open=True,
    ),
]

viewport_filter_schema = [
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


def _is_enum_type(tp) -> bool:
    try:
        return isinstance(tp, type) and issubclass(tp, Enum)
    except TypeError:
        return False


def _is_union(origin) -> bool:
    if origin is _Union:
        return True
    if hasattr(_types, "UnionType") and origin is _types.UnionType:
        return True
    return False


def _strip_optional(tp):
    origin = _get_origin(tp)
    if not _is_union(origin):
        return tp
    args = _get_args(tp)
    non_none = [a for a in args if a is not type(None)]
    return non_none[0] if len(non_none) == 1 else tp


def _is_dataclass_type(tp) -> bool:
    return isinstance(tp, type) and _dc.is_dataclass(tp)


_HINTS_CACHE: dict[type, dict] = {}


def _hints(cls) -> dict:
    h = _HINTS_CACHE.get(cls)
    if h is None:
        try:
            h = _get_type_hints(cls)
        except Exception:
            h = {}
        _HINTS_CACHE[cls] = h
    return h


_GENERIC_GROUP_TITLES = {
    "genel", "general", "geometry", "geometri", "section", "kesit",
    "material", "malzeme", "load", "yük", "analysis", "analiz",
}


def generic_schema_for(obj) -> list[Group]:
    if obj is None:
        return []

    cls = type(obj)
    hints = _hints(cls)
    is_dc = _dc.is_dataclass(obj)
    field_names: list[str] = []
    fmap: dict[str, _dc.Field] = {}

    if is_dc:
        for f in _dc.fields(obj):
            field_names.append(f.name)
            fmap[f.name] = f

    groups: dict[str, list[Field]] = {}
    order: list[str] = []

    def add(group_title: str, fld: Field) -> None:
        if group_title not in groups:
            groups[group_title] = []
            order.append(group_title)
        groups[group_title].append(fld)

    for name in field_names:
        cur = getattr(obj, name, None)
        tp = _strip_optional(hints.get(name, fmap[name].type))
        fld = _field_from_value_and_type(name, tp, cur)
        add(_guess_group_for(name), fld)

    for name, attr in vars(cls).items():
        if name.startswith("_") or name in fmap:
            continue
        if isinstance(attr, property):
            try:
                cur = getattr(obj, name)
            except Exception:
                continue
            tp = (
                _strip_optional(_get_type_hints(attr.fget).get("return", type(cur)))
                if attr.fget
                else type(cur)
            )
            fld = _field_from_value_and_type(name, tp, cur, editable=False)
            add(_guess_group_for(name), fld)

    if not groups and hasattr(obj, "__dict__"):
        for name, cur in vars(obj).items():
            if name.startswith("_"):
                continue
            add(_guess_group_for(name), _field_from_value_and_type(name, type(cur), cur))

    return [
        Group(title, groups[title], default_open=title.lower() in _GENERIC_GROUP_TITLES)
        for title in order
    ]


def _guess_group_for(name: str) -> str:
    n = name.lower()
    if any(k in n for k in ("load", "yük")):
        return "Yükler"
    if any(k in n for k in ("material", "mat")):
        return "Malzeme"
    if any(k in n for k in ("section", "kesit")):
        return "Kesit"
    if any(k in n for k in ("node", "nokta", "point")):
        return "Geometri"
    if any(k in n for k in ("x", "y", "z", "coord", "pos", "elev", "kot")):
        return "Geometri"
    if any(k in n for k in ("analysis", "analiz", "case", "combo")):
        return "Analiz"
    return "Genel"


def _field_from_value_and_type(name: str, tp, cur, editable: bool = True) -> Field:
    if _is_enum_type(tp):
        return Field(name, kind="enum", editable=editable)
    origin = _get_origin(tp)
    args = _get_args(tp)
    if (
        origin is tuple
        and len(args) == 3
        and all(a is float for a in args)
        and name in ("color", "renk")
    ):
        return Field(name, kind="color", editable=editable)
    if _is_dataclass_type(tp):
        return Field(name, kind="dataclass_ref", editable=editable)
    if tp is dict or origin is dict:
        return Field(name, kind="readonly", editable=False)
    if origin in (list, tuple) or tp in (list, tuple):
        return Field(name, kind="readonly", editable=False)
    if tp in (bool, int, float, str) or tp is type(None):
        return Field(name, kind="auto", editable=editable)
    return Field(name, kind="readonly", editable=False)