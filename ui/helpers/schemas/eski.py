# ui/helpers/schemas.py
from __future__ import annotations

import dataclasses as _dc
import types as _types
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Union as _Union, get_args as _get_args, get_origin as _get_origin, get_type_hints as _get_type_hints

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

RESTRAINT_PRESETS = {
    "Serbest":  (False, False, False, False, False, False),
    "Mafsal":   (True,  True,  True,  False, False, False),
    "Kayıcı":   (False, False, True,  False, False, False),
    "Ankastre": (True,  True,  True,  True,  True,  True),
}

PICKER_SCHEMAS = {
    "restraint": {
        "components": [("ux", "UX"), ("uy", "UY"), ("uz", "UZ"), ("rx", "RX"), ("ry", "RY"), ("rz", "RZ")],
        "presets": RESTRAINT_PRESETS,
    },
    "spring": {
        "components": [("u1", "U1"), ("u2", "U2"), ("u3", "U3"), ("r1", "R1"), ("r2", "R2"), ("r3", "R3")],
    },
    "mass": {
        "components": [("m1", "M1"), ("m2", "M2"), ("m3", "M3"), ("i1", "I1"), ("i2", "I2"), ("i3", "I3")],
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
    getter: Callable[[Any], Any] | None = None
    setter: Callable[[Any, Any], Any] | None = None


@dataclass
class Group:
    title: str
    fields: list[Field] = field(default_factory=list)
    default_open: bool = False
    actions: list[Any] = field(default_factory=list)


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


PANEL_LINKS: dict[str, list[tuple[str, str, str]]] = {
    "Node":    [("joint_load", "Yük / Kütle", "⚡")],
    "Point":   [("joint_load", "Yük / Kütle", "⚡")],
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


def _story_to_plane_2d(story, app) -> None:
    if story is None:
        return
    ucs = story.to_ucs()
    vol = story.to_view_volume()
    _put_cmd(
        app,
        cmd.OpenPanel(
            name="plane_2d_view",
            kwargs={
                "title": f"Kat Planı — {story.name} (Z={float(story.elevation):g})",
                "story_name": story.name,
                "ucs": ucs,
                "volume": vol,
                "filter_mode": getattr(vol.mode, "value", "strict"),
            },
        ),
    )


def _sync_story_grid_and_cuts(story, app) -> None:
    proj = _resolve_app_project(app)
    if proj is None:
        return

    ordered = proj.ordered_stories()
    if ordered and getattr(proj, "grid", None) is not None:
        base_z = ordered[0].bottom_elevation
        proj.grid.z_coords = [base_z] + [float(s.elevation) for s in ordered]
        proj.grid.z_labels = ["Base"] + [s.name for s in ordered]
        if hasattr(proj.grid, "mark_dirty"):
            proj.grid.mark_dirty()

    if hasattr(proj, "sync_story_section_cuts"):
        proj.sync_story_section_cuts()

    if story is not None:
        _put_cmd(
            app,
            cmd.OpenGridViewport(
                axis="z",
                ordinate=float(story.elevation),
                label=story.name or f"Z={float(story.elevation):g}",
                depth_minus=float(story.height),
                depth_plus=200.0,
                is_2d=True,
            ),
        )


def story_schema(_obj=None) -> list[Group]:
    return [
        Group(
            "Kat Tanımı (Story)",
            [
                Field("name", "str", "Kat Adı"),
                Field("elevation", "float", "Üst Kot (Z)", step=100.0, format="%.2f", unit="mm"),
                Field("height", "float", "Kat Yüksekliği", step=100.0, format="%.2f", unit="mm"),
                Field("bottom_elevation", "info", "Alt Kot", unit="mm"),
                Field("is_master", "bool", "Ana Kat (Master)"),
                Field("similar_to", "string_select", "Benzer Kat (Similar To)"),
            ],
            default_open=True,
            actions=[
                Action("2D Plan Aç", icon="⊞", tooltip="Story UCS ve ViewVolume ile 2D kat planı açar", callback=_story_to_plane_2d),
                Action(
                    "3D Kat Viewport",
                    icon="⬚",
                    tooltip="Bu kat kotunda (Z) filtreli viewport açar",
                    callback=lambda st, app: _put_cmd(
                        app,
                        cmd.OpenGridViewport(
                            axis="z",
                            ordinate=float(getattr(st, "elevation", 0.0)),
                            label=getattr(st, "name", "") or "Story",
                            depth_minus=float(getattr(st, "height", 0.0)),
                            depth_plus=200.0,
                            is_2d=True,
                        ),
                    ),
                ),
                Action("Grid & Kesit Eşitle", icon="⇄", tooltip="Kat kotlarını Grid Z kotlarına senkronize eder", callback=_sync_story_grid_and_cuts),
                Action("Kat Yönetimi", icon="☰", tooltip="Tüm katları düzenleme panelini açar", callback=lambda _st, app: _put_cmd(app, cmd.OpenPanel(name="story_manager"))),
            ],
        ),
        Group(
            "Kat Tipi & Diyafram",
            [
                Field("is_roof", "bool", "Çatı Katı"),
                Field("is_mezzanine", "bool", "Asma Kat (Mezzanine)"),
                Field("is_basement", "bool", "Bodrum Kat"),
                Field("diaphragm_name", "str", "Diyafram"),
                Field("section_cut_name", "str", "Kat Kesiti (SectionCut)"),
            ],
            default_open=True,
        ),
        Group(
            "Kolon Eki (Splice)",
            [
                Field("splice_story", "bool", "Ek Katı (Splice)"),
                Field("splice_height", "float", "Ek Yüksekliği", step=50.0, format="%.2f", unit="mm"),
            ],
        ),
    ]


def story_group_schema(stories: list | None = None) -> list[Group]:
    items = list(stories or [])
    ordered = sorted(items, key=lambda s: float(getattr(s, "elevation", 0.0)), reverse=True)
    story_names = [getattr(s, "name", "") for s in ordered if getattr(s, "name", "")]

    def _select_single_story(target_list, app, picked_name: str):
        match = next((s for s in (target_list or []) if getattr(s, "name", "") == picked_name), None)
        if match is not None:
            _put_cmd(app, cmd.OpenPanel(name="schema_panel", kwargs={"target": match, "title": f"Kat: {match.name}", "live": False}))

    def _open_selected_2d(target_list, app):
        if not target_list:
            return
        st = target_list[0]
        _put_cmd(
            app,
            cmd.OpenGridViewport(
                axis="z",
                ordinate=float(getattr(st, "elevation", 0.0)),
                label=getattr(st, "name", "") or "Story",
                depth_minus=float(getattr(st, "height", 0.0)),
                depth_plus=200.0,
                is_2d=True,
            ),
        )

    base_groups = [
        Group(grp.title, [f for f in grp.fields if f.kind != "info"], default_open=grp.default_open)
        for grp in story_schema(ordered[0] if ordered else None)
    ]

    selector_group = Group(
        title=f"Kat Seçimi ({len(ordered)} Kat)",
        fields=[
            Field(
                key="__active_story_pick__",
                kind="enum",
                label="Tekil Kat Seç",
                choices=story_names,
                action=Action(
                    label="Seç",
                    callback=lambda objs, app: _select_single_story(objs, app, getattr(objs[0], "__active_story_pick__", "")) if objs else None,
                ),
            ),
        ],
        default_open=True,
        actions=[
            Action("+ Yeni Kat Ekle", icon="+", callback=lambda _t, app: _put_cmd(app, cmd.AddStory())),
            Action("2D Plan Aç", icon="⊞", callback=_open_selected_2d),
            Action("Grid & Kesit Eşitle", icon="⇄", callback=lambda _t, app: _put_cmd(app, cmd.SyncStoriesToGrid())),
        ],
    )
    return [selector_group, *base_groups]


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
            actions=[
                Action("Grid Editörü", icon="⊞", callback=lambda _g, app: _put_cmd(app, cmd.OpenPanel(name="grid"))),
                Action("Kat Kotlarından (Story) Çek", icon="⇅", callback=lambda _g, app: _sync_story_grid_and_cuts(None, app)),
            ],
        ),
    ]


def plane_schema(_obj=None) -> list[Group]:
    return [
        Group(
            "Çalışma Düzlemi (Plane)",
            [
                Field("name", "str", "Düzlem Adı"),
                Field("depth_minus", "float", "Alt Derinlik (-N)", step=50.0, unit="mm"),
                Field("depth_plus", "float", "Üst Derinlik (+N)", step=50.0, unit="mm"),
                Field("filter_mode", "enum", "Kesit Modu", choices=["intersect", "strict", "clip"]),
                Field("auto_assoc", "bool", "Otomatik İlişkilendir"),
            ],
            default_open=True,
            actions=[
                Action(
                    "2D Düzlemde Aç",
                    icon="⊡",
                    callback=lambda pl, app: _put_cmd(
                        app, cmd.OpenPanel(name="plane_2d_view", kwargs={"plane": pl, "title": f"2D: {getattr(pl, 'name', 'Plane')}"})
                    ),
                ),
                Action("Kattan (Story) Düzlem Üret", icon="☰", callback=lambda _pl, app: _put_cmd(app, cmd.OpenPanel(name="story_manager"))),
            ],
        ),
    ]


def plane_2d_view_schema(_obj=None) -> list[Group]:
    return [
        Group(
            "2D Görünüm & Kat (Story)",
            [
                Field("title", "str", "Başlık"),
                Field("zoom", "float", "Zoom", step=0.1, format="%.2f"),
                Field("rot_deg", "float", "Dönme (°)", step=5.0, format="%.1f"),
                Field("flip", "bool", "Ters Çevir (Flip)"),
                Field("show_grid", "bool", "Aks (Grid) Göster"),
                Field("show_all", "bool", "Tüm Modeli Göster"),
                Field("auto_align_up", "bool", "Yukarı Otomatik Hizala"),
            ],
            default_open=True,
            actions=[
                Action("Fit", icon="⤢", callback=lambda view, _app: setattr(view, "_need_fit", True)),
                Action("Kat Seç (Story)", icon="☰", callback=lambda view, app: _put_cmd(app, cmd.OpenPanel(name="story_manager", kwargs={"target_view": view}))),
                Action("3D Plane Oluştur", icon="⊡", callback=lambda view, app: _put_cmd(app, cmd.OpenPanel(name="plane_manager", kwargs={"from_2d_view": view}))),
            ],
        ),
        Group(
            "Sınır & Kesit Filtresi",
            [
                Field("bounds_enabled", "bool", "Sınır Kutusu Aktif"),
                Field("bounds_locked", "bool", "Sınır Kilitli"),
                Field("filter_mode", "enum", "Filtre Modu", choices=["intersect", "strict", "clip"]),
                Field("tol", "float", "Tolerans", step=1e-5, format="%.6f"),
            ],
            default_open=True,
        ),
    ]


def viewport_schema(_vp=None) -> list[Group]:
    def _set_ucs_axis(target, axis_name: str, val) -> None:
        arr = np.asarray(val, dtype=float)
        if arr.shape != (3,) or np.linalg.norm(arr) < 1e-9:
            return
        o = arr if axis_name == "origin" else np.asarray(target.ucs.origin, dtype=float)
        u = arr if axis_name == "u" else np.asarray(target.ucs.u, dtype=float)
        v = arr if axis_name == "v" else np.asarray(target.ucs.v, dtype=float)
        if np.linalg.norm(np.cross(u, v)) < 1e-9:
            return
        target.set_ucs(ViewUCS.from_axes(o, u, v), refocus=False)

    def _set_vol(target, attr: str, val, *, non_neg: bool = False) -> None:
        v = abs(float(val)) if non_neg else float(val)
        setattr(target.volume, attr, v)
        target.invalidate()

    return [
        Group(
            "Görünüm",
            [
                Field("is_2d", "bool", "2D Plan Modu", setter=lambda t, val: t.set_2d_mode(bool(val), refocus=False)),
                Field(
                    "render_kind",
                    "enum",
                    "İçerik Türü",
                    choices=[k.value for k in ViewportRenderKind],
                    getter=lambda t: t.render_kind.value,
                    setter=lambda t, val: t.set_render_kind(val),
                ),
            ],
            default_open=True,
            actions=[
                Action("Hacme Odakla", callback=lambda t, _app: t.focus_on_volume(), icon="⌖"),
                Action("Hacmi Temizle", callback=lambda t, _app: t.clear_volume(), icon="✕"),
            ],
        ),
        Group(
            "UCS / Düzlem",
            [
                Field("ucs.origin", "float3", "Orijin", getter=lambda t: [float(x) for x in t.ucs.origin], setter=lambda t, val: _set_ucs_axis(t, "origin", val)),
                Field("ucs.u", "float3", "U Ekseni", getter=lambda t: [float(x) for x in t.ucs.u], setter=lambda t, val: _set_ucs_axis(t, "u", val)),
                Field("ucs.v", "float3", "V Ekseni", getter=lambda t: [float(x) for x in t.ucs.v], setter=lambda t, val: _set_ucs_axis(t, "v", val)),
                Field("ucs.normal", "float3", "Normal", editable=False, getter=lambda t: [float(x) for x in t.ucs.normal]),
            ],
        ),
        Group(
            "Kesim Hacmi (Clip)",
            [
                Field(
                    "volume.mode",
                    "enum",
                    "Clip Modu",
                    choices=[m.value for m in VolumeClipMode],
                    getter=lambda t: t.volume.mode.value,
                    setter=lambda t, val: t.set_clip_mode(VolumeClipMode(val)),
                ),
                Field("volume.depth_minus", "float", "Alt (-N)", step=10.0, unit="mm", getter=lambda t: float(t.volume.depth_minus or 0.0), setter=lambda t, val: _set_vol(t, "depth_minus", val, non_neg=True)),
                Field("volume.depth_plus", "float", "Üst (+N)", step=10.0, unit="mm", getter=lambda t: float(t.volume.depth_plus or 0.0), setter=lambda t, val: _set_vol(t, "depth_plus", val, non_neg=True)),
                Field("volume.u_min", "float", "U Min", step=10.0, unit="mm", getter=lambda t: float(t.volume.u_min or 0.0), setter=lambda t, val: _set_vol(t, "u_min", val)),
                Field("volume.u_max", "float", "U Max", step=10.0, unit="mm", getter=lambda t: float(t.volume.u_max or 0.0), setter=lambda t, val: _set_vol(t, "u_max", val)),
                Field("volume.v_min", "float", "V Min", step=10.0, unit="mm", getter=lambda t: float(t.volume.v_min or 0.0), setter=lambda t, val: _set_vol(t, "v_min", val)),
                Field("volume.v_max", "float", "V Max", step=10.0, unit="mm", getter=lambda t: float(t.volume.v_max or 0.0), setter=lambda t, val: _set_vol(t, "v_max", val)),
            ],
            default_open=True,
        ),
    ]


_SCHEMAS: dict[str, Callable[[Any], list[Group]]] = {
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
    "Plane": plane_schema,
    "Plane2DView": plane_2d_view_schema,
    "StoryDefinition": story_schema,
    "Viewport": viewport_schema,
}


def schema_for(element_type: str, obj=None) -> list[Group]:
    fn = _SCHEMAS.get(element_type)
    if fn is None:
        return generic_schema_for(obj) if obj is not None else [Group("Genel", [Field("label", "str", "Etiket")], default_open=True)]
    return fn(obj)


def schema_for_object(obj) -> list[Group]:
    return schema_for(type(obj).__name__, obj) if obj is not None else []


def multi_schema_for(objects: list) -> list[Group]:
    if not objects:
        return []
    first_type = type(objects[0]).__name__
    if all(type(o).__name__ == first_type for o in objects):
        if first_type == "StoryDefinition":
            return story_group_schema(objects)
        out: list[Group] = []
        for grp in schema_for(first_type, objects[0]):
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
        return _resolve_app_project(self.app)

    def _keys(self, attr: str) -> list[str]:
        cat = getattr(self._project, attr, None)
        return sorted(cat.keys()) if cat else []

    def _item(self, attr: str, name: str):
        cat = getattr(self._project, attr, None)
        return cat.get(name) if cat else None

    def list_sections(self) -> list[str]:      return self._keys("sections")
    def get_section(self, name: str):          return self._item("sections", name)
    def list_area_sections(self) -> list[str]: return self._keys("area_sections")
    def get_area_section(self, name: str):     return self._item("area_sections", name)
    def list_materials(self) -> list[str]:     return self._keys("materials")
    def get_material(self, name: str):         return self._item("materials", name)
    def list_link_props(self) -> list[str]:    return self._keys("link_props")
    def get_link_prop(self, name: str):        return self._item("link_props", name)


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