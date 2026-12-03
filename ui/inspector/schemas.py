# ui/inspector/schemas.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

import app.commands as cmd
from data.enums import PolygonType


@dataclass
class Action:
    label: str
    command: Any = None
    callback: Callable | None = None
    icon: str | None = None
    tooltip: str | None = None
    width: float = -1.0
    enabled: bool = True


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
    item_schema: list[Any] | None = None
    action: Action | None = None


@dataclass
class Group:
    title: str
    fields: list[Field] = field(default_factory=list)
    default_open: bool = False
    actions: list[Action] = field(default_factory=list)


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


# ============================================================================
# NODE
# ============================================================================
def node_schema():
    return [
        Group("Genel", [
            Field("label", "str", "Label"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk"),
        ]),
        Group("Konum", [
            Field("x", "float", "X", step=0.1, format="%.3f", unit="(L)"),
            Field("y", "float", "Y", step=0.1, format="%.3f", unit="(L)"),
            Field("z", "float", "Z", step=0.1, format="%.3f", unit="(L)"),
            Field("coord_sys", "str", "Koordinat Sistemi"),
            Field("coord_type", "str", "Tip"),
            Field("special_jt", "bool", "Özel Düğüm"),
        ]),
        Group("Mesnet", [
            Field("restraint.ux", "bool", "UX"),
            Field("restraint.uy", "bool", "UY"),
            Field("restraint.uz", "bool", "UZ"),
            Field("restraint.rx", "bool", "RX"),
            Field("restraint.ry", "bool", "RY"),
            Field("restraint.rz", "bool", "RZ"),
        ], default_open=False),
        Group("Kütle", [
            Field("mass_1", "float", "M1", step=0.1, format="%.3f", unit="(M)"),
            Field("mass_2", "float", "M2", step=0.1, format="%.3f", unit="(M)"),
            Field("mass_3", "float", "M3", step=0.1, format="%.3f", unit="(M)"),
            Field("mmi_1", "float", "MMI1", step=0.1, format="%.3f", unit="(M·L²)"),
            Field("mmi_2", "float", "MMI2", step=0.1, format="%.3f", unit="(M·L²)"),
            Field("mmi_3", "float", "MMI3", step=0.1, format="%.3f", unit="(M·L²)"),
        ], default_open=False),
        Group("Ek Kütle", [
            Field("added_mass_1", "float", "ΔM1", step=0.1, format="%.3f", unit="(M)"),
            Field("added_mass_2", "float", "ΔM2", step=0.1, format="%.3f", unit="(M)"),
            Field("added_mass_3", "float", "ΔM3", step=0.1, format="%.3f", unit="(M)"),
            Field("added_mmi_1", "float", "ΔMMI1", step=0.1, format="%.3f", unit="(M·L²)"),
            Field("added_mmi_2", "float", "ΔMMI2", step=0.1, format="%.3f", unit="(M·L²)"),
            Field("added_mmi_3", "float", "ΔMMI3", step=0.1, format="%.3f", unit="(M·L²)"),
            Field("mass_coord_sys", "str", "Kütle CS"),
        ], default_open=False),
        Group("Bağlantı", [
            Field("constraint_name", "str", "Constraint"),
        ], default_open=False),
        Group("Yay (Spring)", [
            Field("spring_u1", "float", "U1", step=1.0, format="%.3f", unit="(F/L)"),
            Field("spring_u2", "float", "U2", step=1.0, format="%.3f", unit="(F/L)"),
            Field("spring_u3", "float", "U3", step=1.0, format="%.3f", unit="(F/L)"),
            Field("spring_r1", "float", "R1", step=1.0, format="%.3f", unit="(M/rad)"),
            Field("spring_r2", "float", "R2", step=1.0, format="%.3f", unit="(M/rad)"),
            Field("spring_r3", "float", "R3", step=1.0, format="%.3f", unit="(M/rad)"),
        ], default_open=False),
    ]


# ============================================================================
# FRAME
# ============================================================================
def frame_schema():
    return [
        Group("Genel", [
            Field("label", "str", "Label"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk"),
            Field("action_plane", "action", "Plane",
                  action=Action(
                      "Plane",
                      callback=lambda obj, app: app.put_command(
                          cmd.ElementToPlane(element_id=int(obj.unique_id), kind="frame",
                                             frame_local_12=True)
                      ),
                      icon="⊡",
                  )),
        ]),
        Group("Kesit", [
            Field("section", "section_ref", "Kesit"),
            Field("section_info", "info", "Kesit Özeti"),
        ]),
        Group("Geometri", [
            Field("rotation_deg", "float", "Rotation (°)", step=1.0, format="%.2f"),
        ]),
        Group("Insertion Point", [
            Field("cardinal_pt", "str", "Kardinal Nokta"),
            Field("mirror2", "bool", "Mirror 2"),
            Field("mirror3", "bool", "Mirror 3"),
            Field("transform", "bool", "Transform"),
            Field("insertion_coord_sys", "str", "CS"),
            Field("jt_offset_i", "str", "I Offset (x,y,z)"),
            Field("jt_offset_j", "str", "J Offset (x,y,z)"),
        ], default_open=False),
        Group("End Offset", [
            Field("offset_type", "enum", "Tip", choices=["User", "Automatic"]),
            Field("offset_length_i", "float", "I Uzunluğu", step=1.0, format="%.3f"),
            Field("offset_length_j", "float", "J Uzunluğu", step=1.0, format="%.3f"),
            Field("rigid_factor", "float", "Rigid Factor", step=0.1, format="%.3f"),
        ], default_open=False),
        Group("Output Stations", [
            Field("station_type", "enum", "Tip", choices=["MinNumSta", "MaxStaSpcg", "User"]),
            Field("min_num_sta", "int", "Min Adet"),
            Field("add_at_elm_int", "bool", "Eleman İçi"),
            Field("add_at_pt_load", "bool", "Noktasal Yükte"),
            Field("max_sta_spcg", "float", "Max Aralık", step=1.0, format="%.3f"),
        ], default_open=False),
        Group("Auto Mesh", [
            Field("auto_mesh", "bool", "Aktif"),
            Field("mesh_at_joints", "bool", "Düğümlerde"),
            Field("mesh_at_frames", "bool", "Çubuklarda"),
            Field("mesh_num_segments", "int", "Segment Sayısı"),
            Field("mesh_max_length", "float", "Max Uzunluk", step=1.0, format="%.3f"),
            Field("mesh_max_degrees", "float", "Max Açı", step=1.0, format="%.2f"),
        ], default_open=False),
        Group("Local Axes", [
            Field("mirror_abt2", "bool", "Mirror 2"),
            Field("mirror_abt3", "bool", "Mirror 3"),
        ], default_open=False),
        Group("Design", [
            Field("design_proc", "str", "Design Prosedürü"),
            Field("load_transfer", "bool", "Load Transfer"),
        ], default_open=False),
        Group("Yayılı Yük Setleri", [
            Field("dist_load_sets_list", "list_object",
                  "Pattern → Segment Seti",
                  item_schema=[
                      Field("pattern_name", "str", "Pattern"),
                      Field("coord_sys", "enum", "CoordSys", choices=["Local", "Global"]),
                      Field("load_dir", "enum", "Yön",
                            choices=["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]),
                      Field("mode", "enum", "Mode", choices=["REPLACE", "ADD"]),
                      Field("is_relative", "bool", "Relative"),
                      Field("segments_text", "str", "Segmentler"),
                  ]),
        ], default_open=True),
    ]


# ============================================================================
# AREA
# ============================================================================
def area_schema() -> list[Group]:
    return [
        Group("Genel", [
            Field("label", "str", "Etiket"),
            Field("unique_id", "info", "ID"),
            Field("node_count", "info", "Düğüm Sayısı"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk"),
            Field("action_plane", "action", "Plane",
                  action=Action(
                      "Plane",
                      callback=lambda obj, app: app.put_command(
                          cmd.ElementToPlane(element_id=int(obj.unique_id), kind="area")
                      ),
                      icon="⊡",
                  )),
        ]),
        Group("Kesit", [
            Field("section_name", "string_select", "Kesit"),
            Field("area_section", "info", "Kesit Detayı"),
            Field("material_info", "info", "Malzeme"),
            Field("thickness", "float", "Kalınlık", unit="mm"),
        ]),
    ]


# ============================================================================
# LINK
# ============================================================================
def link_schema():
    return [
        Group("Genel", [
            Field("label", "str", "Label"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk"),
        ]),
        Group("Link", [
            Field("propname", "link_prop_ref", "Prop"),
        ]),
    ]


def line_schema():
    return [
        Group("Genel", [
            Field("label", "str", "Etiket"),
            Field("color", "color", "Renk"),
            Field("width", "float", "Kalınlık", step=0.5, format="%.2f"),
            Field("style", "enum", "Stil", choices=["solid", "dashed", "dash_dot"]),
            Field("visible", "bool", "Görünür"),
            Field("is_column", "bool", "Kolon"),
        ]),
        Group("Geometri", [
            Field("v1x", "float", "Başlangıç X"),
            Field("v1y", "float", "Başlangıç Y"),
            Field("v1z", "float", "Başlangıç Z"),
            Field("v2x", "float", "Bitiş X"),
            Field("v2y", "float", "Bitiş Y"),
            Field("v2z", "float", "Bitiş Z"),
            Field("length", "info", "Uzunluk"),
        ]),
    ]


def grid_schema():
    return [
        Group("Koordinatlar", [
            Field("x_coords", "str", "X"),
            Field("y_coords", "str", "Y"),
            Field("z_coords", "str", "Z"),
        ]),
        Group("Etiketler", [
            Field("x_labels", "str", "X"),
            Field("y_labels", "str", "Y"),
            Field("z_labels", "str", "Z"),
        ]),
        Group("Görsel", [
            Field("show_labels", "bool", "Etiket Göster"),
            Field("label_position", "enum", "Konum",
                  choices=["end", "both_ends", "middle"]),
            Field("label_overflow", "float", "Taşma", step=0.1, format="%.3f"),
        ]),
    ]


# ============================================================================
# POLYGON
# ============================================================================
def polygon_schema() -> list[Group]:
    return [
        Group("Genel", fields=[
            Field("label", "str", "Etiket"),
            Field("poly_type", "enum", "Tip",
                  choices=[pt.name for pt in PolygonType]),
            Field("color", "color", "Renk"),
            Field("is_visible", "bool", "Görünür"),
            Field("action_plane", "action", "Plane",
                  action=Action(
                      "Plane",
                      callback=lambda obj, app: app.put_command(
                          cmd.ElementToPlane(element_id=int(obj.unique_id), kind="poly")
                      ),
                      icon="⊡",
                  )),
            Field("action_show", "action", "Show",
                  action=Action(
                      "Show",
                      command=lambda obj: cmd.TogglePolygon(enabled=None),
                      icon="✎",
                  )),
        ]),
        Group("Assoc", fields=[
            Field("assoc_auto", "bool", "Otomatik Tara"),
            Field("assoc_depth", "float", "Depth"),
            Field("assoc_count", "info", "Assoc Sayısı"),
            Field("action_frame_assoc", "action", "Assoc",
                  action=Action(
                      "Assoc",
                      callback=lambda obj, app: app.put_command(
                          cmd.OpenPanel(name="frame_assoc_panel",
                                        kwargs={"polygon_id": int(obj.unique_id)})
                      ),
                      icon="🔗",
                  )),
            Field("action_scan", "action", "Tara",
                  action=Action(
                      "Tara",
                      callback=lambda obj, app: app.put_command(
                          cmd.ScanAssociations(polygon_id=obj.unique_id)
                      ),
                      icon="⊞",
                  )),
            Field("action_clear", "action", "Temizle",
                  action=Action(
                      "İlişkileri Temizle",
                      callback=lambda obj, app: app.put_command(
                          cmd.ClearAssociations(polygon_id=obj.unique_id)
                      ),
                      icon="🗑",
                  )),
        ], default_open=False),
        Group("Rüzgar Bölgeleri", fields=[
            Field("show_zones_direction", "enum", "Yön",
                  choices=["01", "02", ""]),
        ]),
    ]


_SCHEMAS = {
    "Node": node_schema,
    "Frame": frame_schema,
    "Area": area_schema,
    "Link": link_schema,
    "Polygon": polygon_schema,
    "Line": line_schema,
    "Grid": grid_schema,
}


def schema_for(element_type: str):
    fn = _SCHEMAS.get(element_type)
    return fn() if fn else [Group("Genel", [])]


def multi_schema_for(elements):
    if not elements:
        return []
    types = {type(e).__name__ for e in elements}
    if len(types) == 1:
        return schema_for(next(iter(types)))
    return [
        Group("Genel", [
            Field("label", "str", "Label"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk (R,G,B)"),
        ]),
    ]


def schema_for_object(obj):
    return schema_for(type(obj).__name__)


class Catalog(Protocol):
    def list_sections(self) -> list[str]: ...
    def get_section(self, name: str) -> Any | None: ...
    def list_materials(self) -> list[str]: ...
    def get_material(self, name: str) -> Any | None: ...
    def list_link_props(self) -> list[str]: ...
    def list_load_patterns(self) -> list[str]: ...


class CatalogAdapter:
    def __init__(self, app):
        self.app = app

    @property
    def _project(self):
        return getattr(self.app, "current_project", None)

    def list_sections(self) -> list[str]:
        names = set()
        proj = self._project
        if proj is not None:
            names.update(proj.sections.keys())
        disk_cat = getattr(self.app, "section_catalog", None)
        if isinstance(disk_cat, dict):
            names.update(disk_cat.keys())
        return sorted(names)

    def get_section(self, name: str):
        proj = self._project
        if proj is not None and name in proj.sections:
            return proj.sections[name]
        disk_cat = getattr(self.app, "section_catalog", None)
        if isinstance(disk_cat, dict):
            return disk_cat.get(name)
        return None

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
        cat = getattr(self.app, "link_prop_catalog", None) or {}
        return sorted(cat.keys())

    def get_link_prop(self, name: str) -> Any | None:
        cat = getattr(self.app, "link_prop_catalog", None) or {}
        return cat.get(name)

    def list_load_patterns(self) -> list[str]:
        return []