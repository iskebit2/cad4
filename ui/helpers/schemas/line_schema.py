# ui/helpers/schemas/line_schema.py
from typing import Any
import app.commands as cmd
from ui.helpers.schemas.base_schema import PRESETS, Action, Field, Group, Table, _common_header, _put_cmd

def _resolve_line_and_struct(obj: Any):
    """Hem Line hem Frame/Link hedeflerini (line, structural_elem) çiftine çözer."""
    if obj is None:
        return None, None
    tname = type(obj).__name__
    if tname == "Line":
        return obj, getattr(obj, "structural_elem", None)
    if tname in ("Frame", "Link"):
        return getattr(obj, "line", None), obj
    return obj, None


def _fmt_pt(pt: Any) -> str:
    if pt is None:
        return "-"
    return f"({pt.x:.3f}, {pt.y:.3f}, {pt.z:.3f})"


def _line_length(obj: Any) -> str:
    ln, st = _resolve_line_and_struct(obj)
    if ln is not None:
        return f"{ln.length:.3f}"
    if st is not None and hasattr(st, "get_length"):
        return f"{st.get_length():.3f}"
    return "-"


def _get_ln(obj: Any, attr: str, default=None):
    ln, _ = _resolve_line_and_struct(obj)
    return getattr(ln, attr, default) if ln is not None else default


def _set_ln(obj: Any, attr: str, val: Any) -> None:
    ln, _ = _resolve_line_and_struct(obj)
    if ln is not None:
        setattr(ln, attr, val)
        ln.mark_dirty()


def _get_st(obj: Any, attr: str, default=None):
    _, st = _resolve_line_and_struct(obj)
    return getattr(st, attr, default) if st is not None else default


def _set_st(obj: Any, attr: str, val: Any) -> None:
    _, st = _resolve_line_and_struct(obj)
    if st is not None:
        setattr(st, attr, val)
        if hasattr(st, "mark_dirty"):
            st.mark_dirty()

def _frame_load_rows(obj: Any) -> list[list[Any]]:
    """Frame üzerindeki dist_load_sets, point_loads ve gravity/temp yüklerini tablo satırına çevirir."""
    _, st = _resolve_line_and_struct(obj)
    if st is None:
        return []

    rows: list[list[Any]] = []
    dist_sets = getattr(st, "dist_load_sets", None) or {}
    for key, dload in dist_sets.items():
        pat = getattr(dload, "pattern_name", key[0] if isinstance(key, tuple) else "-")
        csys = getattr(dload, "coord_sys", "-")
        ldir = getattr(dload, "load_dir", "-")
        segs = getattr(dload, "segments", None) or []
        if not segs:
            rows.append([pat, f"{csys}/{ldir}", "0.00 -> 1.00", "0.000"])
        else:
            for s in segs:
                q_txt = (
                    f"{s.q1:.3f}"
                    if abs(s.q1 - s.q2) < 1e-6
                    else f"{s.q1:.3f} -> {s.q2:.3f}"
                )
                rows.append([pat, f"{csys}/{ldir}", f"{s.x1:.2f}..{s.x2:.2f}", q_txt])

    for pl in getattr(st, "point_loads", None) or []:
        pat = getattr(pl, "pattern_name", "-")
        val = getattr(pl, "force", getattr(pl, "p", "-"))
        rows.append([pat, "Noktasal", f"x={getattr(pl, 'dist', '-')}", str(val)])

    return rows


def _open_frame_load_panel(target: Any, app: Any) -> None:
    items = target if isinstance(target, list) else [target]
    frames = []
    for it in items:
        _, st = _resolve_line_and_struct(it)
        if st is not None and type(st).__name__ == "Frame":
            frames.append(st)
    _put_cmd(app, cmd.OpenPanel(name="frame_load", kwargs={"target": frames or target}))


def _clear_frame_loads(target: Any, app: Any) -> None:
    from app.commands.base import BulkPlan

    items = target if isinstance(target, list) else [target]
    plans: list[BulkPlan] = []
    for it in items:
        _, st = _resolve_line_and_struct(it)
        if st is not None and getattr(st, "dist_load_sets", None):
            plans.append(
                BulkPlan(
                    element=st,
                    before={"dist_load_sets": dict(st.dist_load_sets)},
                    after={"dist_load_sets": {}},
                )
            )
    if plans and app is not None:
        app.put_command(cmd.BulkUpdate(plans=plans))
            
def line_schema(obj=None) -> list[Group]:
    ln, st = _resolve_line_and_struct(obj)
    st_name = type(st).__name__ if st is not None else ""

    # 1) Üst Aksiyonlar (Terfi veya İlgili Paneller)
    geo_actions: list[Action] = []
    if st is None and ln is not None:
        geo_actions = [
            Action(
                "Frame Yap",
                icon="╋",
                callback=lambda o, app: _put_cmd(
                    app, cmd.PromoteToFrame(uid=int(getattr(_resolve_line_and_struct(o)[0], "unique_id", 0)))
                ),
            ),
            Action(
                "Link Yap",
                icon="⛓",
                callback=lambda o, app: _put_cmd(
                    app, cmd.PromoteToLink(uid=int(getattr(_resolve_line_and_struct(o)[0], "unique_id", 0)))
                ),
            ),
        ]

    groups: list[Group] = [
        _common_header(),
        Group(
            title="Geometri (Line)",
            fields=[
                Field(
                    "p1_text", "info", "Başlangıç (P1)",
                    getter=lambda o: _fmt_pt(getattr(_resolve_line_and_struct(o)[0], "p1", None)),
                ),
                Field(
                    "p2_text", "info", "Bitiş (P2)",
                    getter=lambda o: _fmt_pt(getattr(_resolve_line_and_struct(o)[0], "p2", None)),
                ),
                Field("length", "info", "Uzunluk", getter=_line_length),
                Field(
                    "width", "float", "Çizgi Kalınlığı", step=0.5, format="%.2f",
                    getter=lambda o: _get_ln(o, "width", 1.0),
                    setter=lambda o, v: _set_ln(o, "width", float(v)),
                ),
                Field(
                    "style", "enum", "Çizgi Stili",
                    choices=["solid", "dashed", "dash_dot"],
                    getter=lambda o: _get_ln(o, "style", "solid"),
                    setter=lambda o, v: _set_ln(o, "style", str(v)),
                ),
                Field(
                    "is_column", "bool", "Kolon",
                    getter=lambda o: _get_ln(o, "is_column", False),
                    setter=lambda o, v: _set_ln(o, "is_column", bool(v)),
                ),
            ],
            default_open=True,
            actions=geo_actions,
        ),
    ]

    # 2) FRAME KATMANI
    if st_name == "Frame":
        cardinal_choices = list(PRESETS["cardinal"].keys())
        groups.extend([
            Group(
                title="Frame — Kesit & Yönelim",
                fields=[
                    Field(
                        "section", "section_ref", "Kesit",
                        getter=lambda o: _get_st(o, "section"),
                        setter=lambda o, v: _set_st(o, "section", v),
                    ),
                    Field(
                        "section_info", "info", "Kesit Özeti",
                        getter=lambda o: getattr(_get_st(o, "section"), "name", "-") or "-",
                    ),
                    Field(
                        "rotation_deg", "float", "Açı (Beta)", step=1.0, format="%.2f", unit="°",
                        getter=lambda o: _get_st(o, "rotation_deg", 0.0),
                        setter=lambda o, v: _set_st(o, "rotation_deg", float(v)),
                    ),
                    Field(
                        "mirror_abt2", "bool", "Mirror Local 2",
                        getter=lambda o: _get_st(o, "mirror_abt2", False),
                        setter=lambda o, v: _set_st(o, "mirror_abt2", bool(v)),
                    ),
                    Field(
                        "mirror_abt3", "bool", "Mirror Local 3",
                        getter=lambda o: _get_st(o, "mirror_abt3", False),
                        setter=lambda o, v: _set_st(o, "mirror_abt3", bool(v)),
                    ),
                    Field(
                        "load_transfer", "bool", "Yük Aktarımı",
                        getter=lambda o: _get_st(o, "load_transfer", True),
                        setter=lambda o, v: _set_st(o, "load_transfer", bool(v)),
                    ),
                    Field(
                        "design_proc", "str", "Design Prosedürü",
                        getter=lambda o: _get_st(o, "design_proc", "From Material"),
                        setter=lambda o, v: _set_st(o, "design_proc", str(v)),
                    ),
                ],
                default_open=True,
                actions=[
                    Action(
                        "Çubuk Yükleri", icon="⚡",
                        callback=lambda _o, app: _put_cmd(app, cmd.OpenPanel(name="frame_load")),
                    ),
                    Action(
                        "Kesit Tanımları", icon="⚙",
                        callback=lambda _o, app: _put_cmd(app, cmd.OpenPanel(name="definition")),
                    ),
                ],
            ),
            Group(
                title="Insertion Point & Offsets",
                fields=[
                    Field(
                        "cardinal_pt", "str", "Kardinal Nokta",
                        getter=lambda o: _get_st(o, "cardinal_pt", "10 (centroid)"),
                        setter=lambda o, v: _set_st(o, "cardinal_pt", str(v)),
                    ),
                    Field(
                        "insertion_coord_sys", "str", "Koordinat Sistemi",
                        getter=lambda o: _get_st(o, "insertion_coord_sys", "Local"),
                        setter=lambda o, v: _set_st(o, "insertion_coord_sys", str(v)),
                    ),
                    Field(
                        "transform", "bool", "Transform Stiffness",
                        getter=lambda o: _get_st(o, "transform", True),
                        setter=lambda o, v: _set_st(o, "transform", bool(v)),
                    ),
                    Field(
                        "jt_offset_i", "float3", "Joint Offset I",
                        getter=lambda o: _get_st(o, "jt_offset_i", (0.0, 0.0, 0.0)),
                        setter=lambda o, v: _set_st(o, "jt_offset_i", tuple(v)),
                    ),
                    Field(
                        "jt_offset_j", "float3", "Joint Offset J",
                        getter=lambda o: _get_st(o, "jt_offset_j", (0.0, 0.0, 0.0)),
                        setter=lambda o, v: _set_st(o, "jt_offset_j", tuple(v)),
                    ),
                    Field(
                        "offset_type", "enum", "End Offset Tipi",
                        choices=["User", "Automatic"],
                        getter=lambda o: _get_st(o, "offset_type", "User"),
                        setter=lambda o, v: _set_st(o, "offset_type", str(v)),
                    ),
                    Field(
                        "offset_length_i", "float", "End Offset I", step=10.0, format="%.2f",
                        getter=lambda o: _get_st(o, "offset_length_i", 0.0),
                        setter=lambda o, v: _set_st(o, "offset_length_i", float(v)),
                    ),
                    Field(
                        "offset_length_j", "float", "End Offset J", step=10.0, format="%.2f",
                        getter=lambda o: _get_st(o, "offset_length_j", 0.0),
                        setter=lambda o, v: _set_st(o, "offset_length_j", float(v)),
                    ),
                    Field(
                        "rigid_factor", "float", "Rigid Zone Factor", step=0.1, format="%.3f",
                        getter=lambda o: _get_st(o, "rigid_factor", 0.0),
                        setter=lambda o, v: _set_st(o, "rigid_factor", float(v)),
                    ),
                ],
                default_open=False,
            ),
            Group(
                title="Output Stations & Auto Mesh",
                fields=[
                    Field(
                        "station_type", "enum", "Station Tipi",
                        choices=["MinNumSta", "MaxStaSpcg", "User"],
                        getter=lambda o: _get_st(o, "station_type", "MinNumSta"),
                        setter=lambda o, v: _set_st(o, "station_type", str(v)),
                    ),
                    Field(
                        "min_num_sta", "int", "Min Station", step=1,
                        getter=lambda o: _get_st(o, "min_num_sta", 3),
                        setter=lambda o, v: _set_st(o, "min_num_sta", int(v)),
                    ),
                    Field(
                        "add_at_elm_int", "bool", "Eleman Kesişiminde",
                        getter=lambda o: _get_st(o, "add_at_elm_int", True),
                        setter=lambda o, v: _set_st(o, "add_at_elm_int", bool(v)),
                    ),
                    Field(
                        "add_at_pt_load", "bool", "Noktasal Yükte",
                        getter=lambda o: _get_st(o, "add_at_pt_load", True),
                        setter=lambda o, v: _set_st(o, "add_at_pt_load", bool(v)),
                    ),
                    Field(
                        "auto_mesh", "bool", "Auto Mesh Aktif",
                        getter=lambda o: _get_st(o, "auto_mesh", False),
                        setter=lambda o, v: _set_st(o, "auto_mesh", bool(v)),
                    ),
                    Field(
                        "mesh_at_joints", "bool", "Düğümlerde Böl",
                        getter=lambda o: _get_st(o, "mesh_at_joints", False),
                        setter=lambda o, v: _set_st(o, "mesh_at_joints", bool(v)),
                    ),
                    Field(
                        "mesh_at_frames", "bool", "Çubuklarda Böl",
                        getter=lambda o: _get_st(o, "mesh_at_frames", False),
                        setter=lambda o, v: _set_st(o, "mesh_at_frames", bool(v)),
                    ),
                    Field(
                        "mesh_num_segments", "int", "Segment Sayısı", step=1,
                        getter=lambda o: _get_st(o, "mesh_num_segments", 0),
                        setter=lambda o, v: _set_st(o, "mesh_num_segments", int(v)),
                    ),
                    Field(
                        "mesh_max_length", "float", "Max Mesh Uzunluğu", step=100.0, format="%.2f",
                        getter=lambda o: _get_st(o, "mesh_max_length", 0.0),
                        setter=lambda o, v: _set_st(o, "mesh_max_length", float(v)),
                    ),
                ],
                default_open=False,
            ),
        ])
    if st_name == "Frame":
        load_rows = _frame_load_rows(obj)
        groups.append(
            Group(
                title=f"Çubuk Yükleri ({len(load_rows)})",
                fields=[
                    Field(
                        "load_transfer", "bool", "Döşeme Yük Aktarımı",
                        getter=lambda o: _get_st(o, "load_transfer", True),
                        setter=lambda o, v: _set_st(o, "load_transfer", bool(v)),
                    ),
                ],
                default_open=True,
                actions=[
                    Action(
                        "Yük Ekle / Düzenle",
                        icon="⚡",
                        callback=_open_frame_load_panel,
                    ),
                    Action(
                        "Tüm Yükleri Sil",
                        icon="✕",
                        enabled=bool(load_rows),
                        callback=_clear_frame_loads,
                    ),
                ],
            )
        )
        if load_rows:
            groups.append(
                Table(
                    title="Atanmış Çubuk Yükleri",
                    columns=["Pattern", "Sistem/Yön", "Aralık", "q (kN/m)"],
                    rows=load_rows,
                    default_open=True,
                )
            )
    # 3) LINK KATMANI
    elif st_name == "Link":
        groups.append(
            Group(
                title="Link",
                fields=[
                    Field(
                        "propname", "link_prop_ref", "Link Özelliği",
                        getter=lambda o: _get_st(o, "propname", "LINK1"),
                        setter=lambda o, v: _set_st(o, "propname", str(v)),
                    ),
                ],
                default_open=True,
                actions=[
                    Action(
                        "Link Tanımları", icon="⚙",
                        callback=lambda _o, app: _put_cmd(app, cmd.OpenPanel(name="definition")),
                    ),
                ],
            )
        )

    return groups