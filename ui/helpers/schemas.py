# ui/helpers/schemas.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

from data.enums import PolygonType


@dataclass
class Field:
    key: str
    kind: str = "str"
    label: str | None = None
    choices: list[str] | None = None
    editable: bool = True
    step: float = 0.1
    format: str = "%.3f"
    unit: str | None = None


@dataclass
class Group:
    title: str
    fields: list[Field] = field(default_factory=list)
    default_open: bool = False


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


def set_path(d: dict, path: str, value):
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
    "Polygon": [("polygon_properties", "Poligon Paneli", "⬡"),
                ("frame_transfer", "Yük Aktarımı", "⚡")],
    "Solid":   [("definition", "Malzeme Tanımları", "⚙")],
}


def _common_header() -> Group:
    return Group(
        "Genel",
        [
            Field("label", "str", "Etiket"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk"),
        ],
        default_open=True,
    )


def point_schema(obj=None) -> list[Group]:
    st = obj if type(obj).__name__ == "Node" else getattr(obj, "structural_node", None)
    groups = [
        _common_header(),
        Group("Konum", [
            Field("x", "float", "X", step=0.1, format="%.3f"),
            Field("y", "float", "Y", step=0.1, format="%.3f"),
            Field("z", "float", "Z", step=0.1, format="%.3f"),
        ], default_open=True),
    ]
    if st is not None:
        groups.append(Group("Mesnet", [
            Field("restraint.ux", "bool", "UX"),
            Field("restraint.uy", "bool", "UY"),
            Field("restraint.uz", "bool", "UZ"),
            Field("restraint.rx", "bool", "RX"),
            Field("restraint.ry", "bool", "RY"),
            Field("restraint.rz", "bool", "RZ"),
            Field("constraint_name", "str", "Constraint"),
        ], default_open=True))
    return groups


def line_schema(obj=None) -> list[Group]:
    tname = type(obj).__name__ if obj is not None else ""
    st = obj if tname in ("Frame", "Link") else getattr(obj, "structural_elem", None)
    st_name = type(st).__name__ if st is not None else ""

    groups = [
        _common_header(),
        Group("Geometri", [
            Field("p1_text", "info", "Başlangıç (P1)"),
            Field("p2_text", "info", "Bitiş (P2)"),
            Field("length", "info", "Uzunluk"),
            Field("width", "float", "Çizgi Kalınlığı", step=0.5, format="%.2f"),
            Field("style", "enum", "Çizgi Stili", choices=["solid", "dashed", "dash_dot"]),
            Field("is_column", "bool", "Kolon"),
        ], default_open=True),
    ]

    if st_name == "Frame":
        groups.append(Group("Frame", [
            Field("section", "section_ref", "Kesit"),
            Field("rotation_deg", "float", "Açı (°)", step=1.0, format="%.2f"),
            Field("cardinal_pt", "str", "Kardinal Nokta"),
            Field("load_transfer", "bool", "Yük Aktarımı"),
        ], default_open=True))
    elif st_name == "Link":
        groups.append(Group("Link", [
            Field("propname", "link_prop_ref", "Link Prop"),
        ], default_open=True))

    return groups


def polygon_schema(obj=None) -> list[Group]:
    tname = type(obj).__name__ if obj is not None else ""
    st = obj if tname == "Area" else getattr(obj, "structural_elem", None)

    groups = [
        _common_header(),
        Group("Poligon", [
            Field("poly_type", "enum", "Tip", choices=[pt.name for pt in PolygonType]),
            Field("vertex_count", "info", "Köşe Sayısı"),
            Field("assoc_count", "info", "Bağlı Çubuk"),
            Field("show_zones_direction", "enum", "Rüzgar Yönü", choices=["", "01", "02"]),
        ], default_open=True),
    ]
    if st is not None:
        groups.append(Group("Area", [
            Field("section_name", "string_select", "Alan Kesiti"),
            Field("area_section", "info", "Kesit Detayı"),
            Field("material_info", "info", "Malzeme"),
            Field("thickness", "float", "Kalınlık", unit="mm"),
        ], default_open=True))
    return groups


def solid_schema(obj=None) -> list[Group]:
    return [
        _common_header(),
        Group("Solid", [
            Field("vertex_count", "info", "Köşe Sayısı"),
            Field("face_count", "info", "Yüzey Sayısı"),
            Field("material_name", "info", "Malzeme"),
            Field("solid_prop", "str", "Solid Prop"),
        ], default_open=True),
    ]


def grid_schema(_obj=None) -> list[Group]:
    return [
        Group("Aks Sistemi", [
            Field("x_summary", "info", "X Aksları"),
            Field("y_summary", "info", "Y Aksları"),
            Field("z_summary", "info", "Z Kotları"),
            Field("show_labels", "bool", "Etiket Göster"),
        ], default_open=True),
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
        return [Group("Genel", [Field("label", "str", "Etiket")], default_open=True)]
    return fn(obj)


def schema_for_object(obj) -> list[Group]:
    return schema_for(type(obj).__name__, obj)


class CatalogAdapter:
    def __init__(self, app):
        self.app = app

    @property
    def _project(self):
        ps = getattr(self.app, "project_service", None)
        return getattr(ps, "project", None) if ps else None

    def list_sections(self) -> list[str]:
        proj = self._project
        if proj is None:
            return []
        return sorted(proj.sections.keys())

    def get_section(self, name: str):
        proj = self._project
        if proj is None:
            return None
        return proj.sections.get(name)

    def list_area_sections(self) -> list[str]:
        proj = self._project
        if proj is None:
            return []
        return sorted(proj.area_sections.keys())

    def get_area_section(self, name: str):
        proj = self._project
        if proj is None:
            return None
        return proj.area_sections.get(name)

    def list_materials(self) -> list[str]:
        proj = self._project
        if proj is None:
            return []
        return sorted(proj.materials.keys())

    def get_material(self, name: str):
        proj = self._project
        if proj is None:
            return None
        return proj.materials.get(name)

    def list_link_props(self) -> list[str]:
        proj = self._project
        if proj is None:
            return []
        cat = getattr(proj, "link_props", None) or {}
        return sorted(cat.keys())

    def get_link_prop(self, name: str):
        proj = self._project
        if proj is None:
            return None
        cat = getattr(proj, "link_props", None) or {}
        return cat.get(name)

viewport_ucs_schema = [
    Group("UCS / Plan", [
        Field("is_2d", "bool", "2D Plan Modu"),
        Field("origin", "float3", "Orijin"),
        Field("u", "float3", "U Ekseni"),
        Field("v", "float3", "V Ekseni"),
    ], default_open=True),
    Group("Bilgi", [
        Field("normal", "float3", "Normal (salt okunur)", editable=False),
    ], default_open=False),
]

viewport_volume_schema = [
    Group("U / V Sınırları", [
        Field("u_min", "float", "U Min", step=10.0, unit="mm"),
        Field("u_max", "float", "U Max", step=10.0, unit="mm"),
        Field("v_min", "float", "V Min", step=10.0, unit="mm"),
        Field("v_max", "float", "V Max", step=10.0, unit="mm"),
    ], default_open=True),
    Group("Derinlik (-N / +N)", [
        Field("depth_minus", "float", "Alt (-N)", step=10.0, unit="mm"),
        Field("depth_plus", "float", "Üst (+N)", step=10.0, unit="mm"),
        Field("mode", "enum", "Clip Modu", choices=["intersect", "strict", "clip"]),
    ], default_open=True),
]

viewport_filter_schema = [
    Group("Eleman Tipleri", [
        Field("show_nodes", "bool", "Node"),
        Field("show_areas", "bool", "Area"),
        Field("show_links", "bool", "Link"),
    ], default_open=True),
    Group("Yapısal Alt Tip", [
        Field("only_beams", "bool", "Sadece Kiriş"),
        Field("only_columns", "bool", "Sadece Kolon"),
        Field("only_braces", "bool", "Sadece Çapraz"),
    ], default_open=True),
    Group("Metin Filtreleri", [
        Field("name_pattern", "str", "Etiket Deseni"),
        Field("sections", "str", "Kesitler (virgülle)"),
        Field("materials", "str", "Malzemeler (virgülle)"),
    ], default_open=True),
]