# ui/helpers/schemas/base_schema.py
from __future__ import annotations
import app.commands as cmd
from data.enums import DistType, PolygonType
from ui.helpers.schemas.base_schema import Action, Field, Group, _common_header, _put_cmd

def point_schema(_obj=None) -> list[Group]:
    return [
        _common_header(),
        Group(
            title="Konum",
            fields=[
                Field("x", "float", "X", step=0.1, format="%.3f"),
                Field("y", "float", "Y", step=0.1, format="%.3f"),
                Field("z", "float", "Z", step=0.1, format="%.3f"),
            ],
        ),
        Group(
            title="Yapısal",
            fields=[
                Field("restraint", "command", "Mesnet", action=Action("Edit", schema="restraint")),
                Field("spring", "command", "Yay", action=Action("Edit", schema="spring")),
                Field("mass", "command", "Kütle", action=Action("Edit", schema="mass")),
                Field("added_mass", "command", "Ek Kütle", action=Action("Edit", schema="mass")),
                Field(
                    "loads",
                    "command",
                    "Noktasal Yük",
                    action=Action(
                        label="Yük Ata",
                        command=lambda target: cmd.OpenPanel(name="joint_load", kwargs={"target": target}),
                    ),
                ),
            ],
        ),
    ]

PANEL_LINKS: dict[str, list[tuple[str, str, str]]] = {
    "Frame":   [("frame_load", "Çubuk Yükleri", "⚡"), ("definition", "Kesit Tanımları", "⚙")],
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
                [Field("propname", "link_prop_ref", "Link Prop")],
                default_open=True,
                actions=PANEL_LINKS.get("Link", []),
            )
        )

    return groups

def _open_polygon_tool(panel_name: str, label: str, icon: str) -> Action:
    return Action(
        label=label,
        icon=icon,
        callback=lambda obj, app: _put_cmd(
            app, cmd.OpenPanel(name=panel_name, kwargs={"polygon_id": int(getattr(obj, "unique_id", 0))})
        ),
    )

def polygon_schema(obj=None) -> list[Group]:
    tname = type(obj).__name__ if obj is not None else ""
    st = obj if tname == "Area" else getattr(obj, "structural_elem", None)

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
            actions=[
                _open_polygon_tool("frame_assoc_panel", "Frame Assoc", "⛓"),
                _open_polygon_tool("polygon_assign_load", "Yük Ata", "⚡"),
                _open_polygon_tool("polygon_load_manager", "Yük Yönetimi", "☰"),
                _open_polygon_tool("polygon_wind_zones", "Rüzgar & Zone", "🌬"),
                _open_polygon_tool("frame_transfer_panel", "Yük Aktarımı", "⇄"),
            ],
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
                actions=[Action("Alan Yükleri", icon="⚡", callback=lambda _o, app: _put_cmd(app, cmd.OpenPanel(name="load_assign")))],
            )
        )
    return groups


def solid_schema(_obj=None) -> list[Group]:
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