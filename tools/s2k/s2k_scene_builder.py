# tools/s2k/scene_builder.py
"""Scene & MathModel inşası: node/frame/area/link + load assignment.

S2K değerleri float (S2K CurrUnits) — dönüşüm convert_project_units'te.
"""
from __future__ import annotations

import logging
import math
from collections import defaultdict

import numpy as np
import pandas as pd

from domain.definition import (
    AreaSection,
    AreaUniformLoad,
    AreaUniformToFrameLoad,
    DistType,
    FrameDistributedLoad,
    FrameGravityLoad,
    LoadDirection,
    NodalMass,
    PointLoad,
    Restraint,
    Spring,
)
from domain.element import Area, Frame, Node
from tools.s2k.context import LoadContext
from tools.s2k.handlers.loads import _sap_frame_dir_code

logger = logging.getLogger(__name__)


# ============================================================================
# YARDIMCILAR
# ============================================================================

def _order_polygon_nodes(nodes: list[Node]) -> list[Node]:
    """Poligon düğümlerini sırala — kelebek (self-intersecting) geometrisini düzeltir."""
    n = len(nodes)
    if n <= 3:
        return nodes

    pts = np.array([[nd.x, nd.y, nd.z] for nd in nodes], dtype=float)
    rel = pts - pts.mean(axis=0)

    def _shoelace(proj_pts: np.ndarray) -> float:
        x, y = proj_pts[:, 0], proj_pts[:, 1]
        return float(0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))

    best_area = -1.0
    best_order = list(range(n))

    for keep in ((0, 1), (0, 2), (1, 2)):
        proj = rel[:, keep]
        order = np.argsort(np.arctan2(proj[:, 1], proj[:, 0]))
        for cand in (order, order[::-1]):
            area = _shoelace(proj[cand])
            if area > best_area:
                best_area = area
                best_order = cand.tolist()

    return [nodes[i] for i in best_order]


def _safe_float(row: dict, key: str, default: float = 0.0) -> float:
    val = row.get(key)
    if val is None:
        return default
    try:
        f = float(val)
        return default if math.isnan(f) or math.isinf(f) else f
    except (ValueError, TypeError):
        return default


def _opt_float(v) -> float | None:
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", "None", "nan", "NaN", "inf", "-inf"):
        return None
    try:
        f = float(s)
        return None if math.isnan(f) or math.isinf(f) else f
    except (TypeError, ValueError):
        return None


def _to_bool(v, default: bool = False) -> bool:
    if v is None:
        return default
    return str(v).strip().upper() in ("YES", "TRUE", "1")


def _clean_str(v, default: str = "") -> str:
    if v is None:
        return default
    s = str(v).strip()
    return default if s in ("", "None", "nan", "NaN") else s


def _rows(df: pd.DataFrame | None) -> list[dict]:
    if df is None or df.empty:
        return []
    return df.to_dict("records")


def _sections_dict(builder) -> dict:
    secs = getattr(builder, "sections", None)
    if secs:
        return secs
    proj = getattr(builder, "project", None)
    return getattr(proj, "sections", {}) if proj is not None else {}


# ============================================================================
# PARSER
# ============================================================================
def _parse_restraints(df: pd.DataFrame | None) -> dict[str, dict[str, bool]]:
    rows = _rows(df)
    if not rows:
        return {}
    dof_map = {"U1": "ux", "U2": "uy", "U3": "uz", "R1": "rx", "R2": "ry", "R3": "rz"}
    out: dict[str, dict[str, bool]] = {}
    for row in rows:
        jid = _clean_str(row.get("Joint"))
        if not jid:
            continue
        rel = {our: True for sap, our in dof_map.items() if _clean_str(row.get(sap)).upper() == "YES"}
        if rel:
            out[jid] = rel
    return out


def _parse_frame_assign(df: pd.DataFrame | None, ctx: LoadContext) -> dict[str, tuple[str, float]]:
    if df is None or df.empty or "Frame" not in df.columns:
        return {}
    out: dict[str, tuple[str, float]] = {}
    for row in _rows(df):
        fid = _clean_str(row.get("Frame"))
        if not fid:
            continue
        sect = ""
        for col in ("AnalSect", "Section", "SectionName"):
            s = _clean_str(row.get(col))
            if s:
                sect = s
                break
        if ctx and sect in ctx.auto_select_lists:
            members = ctx.auto_select_lists[sect]
            if members:
                sect = members[len(members) // 2]
        out[fid] = (sect, _safe_float(row, "Angle", 0.0))
    return out


def _parse_frame_release(df: pd.DataFrame | None) -> dict[str, dict]:
    if df is None or df.empty or "Frame" not in df.columns:
        return {}
    i_cols = ("PI", "V2I", "V3I", "TI", "M2I", "M3I")
    j_cols = ("PJ", "V2J", "V3J", "TJ", "M2J", "M3J")
    out: dict[str, dict] = {}
    for row in _rows(df):
        fid = _clean_str(row.get("Frame"))
        if not fid:
            continue
        ri = {c: _clean_str(row.get(c), "No").upper() == "YES" for c in i_cols}
        rj = {c: _clean_str(row.get(c), "No").upper() == "YES" for c in j_cols}
        if any(ri.values()) or any(rj.values()):
            out[fid] = {"i": ri, "j": rj}
    return out


def _parse_area_assign(df: pd.DataFrame | None) -> dict[str, dict]:
    if df is None or df.empty or "Area" not in df.columns:
        return {}
    out: dict[str, dict] = {}
    for r in _rows(df):
        aid = _clean_str(r.get("Area"))
        if not aid:
            continue
        out[aid] = {
            "section": _clean_str(r.get("Section")),
            "mat_prop": _clean_str(r.get("MatProp")),
            "thick_over": _opt_float(r.get("ThickOver")),
            "offset_over": _opt_float(r.get("OffsetOver")),
        }
    return out


def _parse_link_assign(df: pd.DataFrame | None) -> dict[str, str]:
    if df is None or df.empty or "Link" not in df.columns:
        return {}
    out: dict[str, str] = {}
    for r in _rows(df):
        lid = _clean_str(r.get("Link"))
        if not lid:
            continue
        prop = _clean_str(r.get("Prop") or r.get("LinkProp") or r.get("PropName"))
        if prop:
            out[lid] = prop
    return out


def _sap_area_dir(s: str) -> LoadDirection:
    return {
        "1": LoadDirection.LOCAL_1, "2": LoadDirection.LOCAL_2, "3": LoadDirection.LOCAL_3,
        "X": LoadDirection.GLOBAL_X, "Y": LoadDirection.GLOBAL_Y, "Z": LoadDirection.GLOBAL_Z,
        "GX": LoadDirection.GLOBAL_X, "GY": LoadDirection.GLOBAL_Y, "GZ": LoadDirection.GLOBAL_Z,
        "GRAV": LoadDirection.GRAVITY, "GRAVITY": LoadDirection.GRAVITY,
        "PX": LoadDirection.PROJECTED_X, "PY": LoadDirection.PROJECTED_Y, "PZ": LoadDirection.PROJECTED_Z,
    }.get(_clean_str(s).upper(), LoadDirection.GRAVITY)


def _fallback_section_name(builder, ctx: LoadContext) -> str:
    secs = _sections_dict(builder)
    if secs:
        return next(iter(secs.keys()))
    from data.enums import SectionType
    if hasattr(builder, "add_section"):
        sec = builder.add_section(
            "DEFAULT", profile_type=SectionType.RECT,
            profile_params={"h": 200.0, "b": 100.0}, color=(0.5, 0.5, 0.5),
        )
    else:
        sec = builder.create_section(
            "DEFAULT", profile_type=SectionType.RECT,
            profile_params={"h": 200.0, "b": 100.0}, color=(0.5, 0.5, 0.5),
        )
    ctx.sections.setdefault("DEFAULT", sec)
    return "DEFAULT"


# ============================================================================
# NODE
# ============================================================================
def create_nodes(builder, ctx: LoadContext) -> dict[str, Node]:
    rows = _rows(ctx.df_joints)
    if not rows:
        return {}

    restraints = _parse_restraints(ctx.df_restraints)
    out: dict[str, Node] = {}

    for row in rows:
        jid = _clean_str(row.get("Joint"))
        if not jid:
            continue
        raw_x = row.get("XorR") if row.get("XorR") is not None else row.get("X")
        x = _opt_float(raw_x)
        y = _opt_float(row.get("Y"))
        z = _opt_float(row.get("Z"))
        if x is None or y is None or z is None:
            logger.info("[Node] %s: geçersiz koordinat", jid)
            continue

        restraint_data = restraints.get(jid)
        restraint = Restraint(**restraint_data) if restraint_data else None
        node = builder.create_node(x, y, z, label=jid, restraint=restraint)
        node.coord_sys = _clean_str(row.get("CoordSys"), "GLOBAL")
        node.coord_type = _clean_str(row.get("CoordType"), "Cartesian")
        node.special_jt = _to_bool(row.get("SpecialJt"), False)
        out[jid] = node

    _apply_joint_constraints(ctx, out)
    _apply_joint_added_mass(ctx, out)
    _apply_joint_springs(ctx, out)
    return out


def _apply_joint_constraints(ctx: LoadContext, node_map: dict[str, Node]) -> None:
    for jid, cname in ctx.joint_constraints.items():
        node = node_map.get(jid)
        if node is not None:
            node.constraint_name = cname


def _apply_joint_springs(ctx: LoadContext, node_map: dict[str, Node]) -> None:
    for jid, data in ctx.joint_springs.items():
        node = node_map.get(jid)
        if node is None:
            continue
        node.spring = Spring(
            *(float(data.get(dof, 0.0) or 0.0)
              for dof in ("u1", "u2", "u3", "r1", "r2", "r3"))
        )


def _apply_joint_added_mass(ctx: LoadContext, node_map: dict[str, Node]) -> None:
    if not ctx.joint_added_mass:
        return
    for jid, data in ctx.joint_added_mass.items():
        node = node_map.get(jid)
        if node is None:
            continue
        node.mass_coord_sys = _clean_str(data.get("coord_sys"), "Joint Local")
        node.added_mass = NodalMass(
            *(float(data.get(key, 0.0) or 0.0)
              for key in ("mass1", "mass2", "mass3", "mmi1", "mmi2", "mmi3"))
        )


# ============================================================================
# FRAME
# ============================================================================
def create_frames(
    builder, ctx: LoadContext, node_map: dict[str, Node],
) -> tuple[dict[str, Frame], int]:
    rows = _rows(ctx.df_frame_conn)
    if not rows:
        return {}, 0

    assign = _parse_frame_assign(ctx.df_frame_assign, ctx)
    releases = _parse_frame_release(ctx.df_frame_release)
    sections = _sections_dict(builder)
    fallback = _fallback_section_name(builder, ctx)

    out: dict[str, Frame] = {}
    for row in rows:
        fid = _clean_str(row.get("Frame"))
        ji = _clean_str(row.get("JointI"))
        jj = _clean_str(row.get("JointJ"))
        if not fid or ji not in node_map or jj not in node_map:
            continue
        sect, rot = assign.get(fid, ("", 0.0))
        if not sect or sect not in sections:
            logger.warning("[Frame] %s: kesit %r bulunamadi, fallback=%r atandi", fid, sect, fallback)
            sect = fallback
        frame = builder.create_frame(
            node_map[ji], node_map[jj], sect,
            rotation_deg=rot, label=fid,
        )
        if fid in releases:
            frame.release_i = releases[fid]["i"]
            frame.release_j = releases[fid]["j"]
        out[fid] = frame

    _apply_frame_insertion_points(ctx, out)
    _apply_frame_end_offsets(ctx, out)
    _apply_frame_output_stations(ctx, out)
    _apply_frame_auto_mesh(ctx, out)
    _apply_frame_modifiers(ctx, out)
    _apply_frame_design_procs(ctx, out)
    _apply_frame_time_dependent(ctx, out)
    _apply_frame_load_transfer(ctx, out)
    _apply_frame_local_axes(ctx, out)

    return out, len(out)


def _apply_frame_insertion_points(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for fid, data in ctx.frame_insertion_points.items():
        frame = frame_map.get(fid)
        if frame is None:
            continue
        frame.cardinal_pt = _clean_str(data.get("cardinal_pt"), "10 (centroid)")
        frame.mirror2 = bool(data.get("mirror2"))
        frame.mirror3 = bool(data.get("mirror3"))
        frame.transform = bool(data.get("transform", True))
        frame.insertion_coord_sys = _clean_str(data.get("coord_sys"), "Local")
        frame.jt_offset_i = (
            float(data.get("jt_offset_xi", 0.0) or 0.0),
            float(data.get("jt_offset_yi", 0.0) or 0.0),
            float(data.get("jt_offset_zi", 0.0) or 0.0),
        )
        frame.jt_offset_j = (
            float(data.get("jt_offset_xj", 0.0) or 0.0),
            float(data.get("jt_offset_yj", 0.0) or 0.0),
            float(data.get("jt_offset_zj", 0.0) or 0.0),
        )


def _apply_frame_end_offsets(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for fid, data in ctx.frame_end_offsets.items():
        frame = frame_map.get(fid)
        if frame is None:
            continue
        frame.offset_type = _clean_str(data.get("type"), "User")
        frame.offset_length_i = float(data.get("length_i", 0.0) or 0.0)
        frame.offset_length_j = float(data.get("length_j", 0.0) or 0.0)
        frame.rigid_factor = float(data.get("rigid_factor", 0.0) or 0.0)


def _apply_frame_output_stations(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for r in _rows(getattr(ctx, "df_frame_output_stations", None)):
        frame = frame_map.get(_clean_str(r.get("Frame")))
        if frame is None:
            continue
        frame.station_type = _clean_str(r.get("StationType"), "MinNumSta")
        frame.min_num_sta = int(_safe_float(r, "MinNumSta", 3.0))
        frame.add_at_elm_int = _to_bool(r.get("AddAtElmInt"), True)
        frame.add_at_pt_load = _to_bool(r.get("AddAtPtLoad"), True)
        frame.max_sta_spcg = _opt_float(r.get("MaxStaSpcg"))


def _apply_frame_load_transfer(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for fid, transfer in ctx.frame_load_transfer.items():
        frame = frame_map.get(fid)
        if frame is not None:
            frame.load_transfer = bool(transfer)


def _apply_frame_local_axes(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for fid, data in ctx.frame_local_axes.items():
        frame = frame_map.get(fid)
        if frame is None:
            continue
        frame.rotation_deg = float(data.get("angle", 0.0) or 0.0)
        frame.mirror_abt2 = bool(data.get("mirror_abt2", False))
        frame.mirror_abt3 = bool(data.get("mirror_abt3", False))


def _apply_frame_auto_mesh(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for fid, data in ctx.frame_auto_mesh.items():
        frame = frame_map.get(fid)
        if frame is None:
            continue
        frame.auto_mesh = _to_bool(data.get("auto_mesh", data.get("auto_divide")), False)
        frame.mesh_at_joints = _to_bool(data.get("at_joints"), False)
        frame.mesh_at_frames = _to_bool(data.get("at_frames"), False)
        try:
            frame.mesh_num_segments = int(float(data.get("num_segments", 0) or 0))
        except (TypeError, ValueError):
            frame.mesh_num_segments = 0
        frame.mesh_max_length = float(data.get("max_length", 0.0) or 0.0)
        frame.mesh_max_degrees = float(data.get("max_degrees", 0.0) or 0.0)


def _apply_frame_modifiers(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for fid, mods in ctx.frame_modifiers.items():
        frame = frame_map.get(fid)
        if frame is not None:
            frame.modifiers = dict(mods)


def _apply_frame_design_procs(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for fid, proc in ctx.frame_design_procs.items():
        frame = frame_map.get(fid)
        if frame is not None:
            frame.design_proc = proc


def _apply_frame_time_dependent(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    rows = _rows(getattr(ctx, "df_frame_time_dependent", None))
    if not rows:
        return

    # SAP2000 bu tabloyu SectionName veya Frame bazlı verebilir
    by_section: dict[str, list[Frame]] = defaultdict(list)
    for fr in frame_map.values():
        sec_name = getattr(getattr(fr, "section", None), "name", "")
        if sec_name:
            by_section[sec_name].append(fr)

    for r in rows:
        td_payload = {
            "type_size": _clean_str(r.get("TypeSize"), "Auto"),
            "auto_sf_size": _safe_float(r, "AutoSFSize", 1.0),
        }
        fid = _clean_str(r.get("Frame"))
        if fid and fid in frame_map:
            frame_map[fid].time_dependent = dict(td_payload)
            continue

        sec_name = _clean_str(r.get("SectionName"))
        for fr in by_section.get(sec_name, ()):
            fr.time_dependent = dict(td_payload)


# ============================================================================
# AREA
# ============================================================================
def create_areas(
    builder, ctx: LoadContext, node_map: dict[str, Node],
) -> tuple[dict[str, Area], int]:
    rows = _rows(ctx.df_area_conn)
    if not rows:
        return {}, 0

    assign = _parse_area_assign(ctx.df_area_assign)
    out: dict[str, Area] = {}

    for row in rows:
        aid = _clean_str(row.get("Area"))
        if not aid:
            continue

        joints: list[Node] = []
        for i in range(1, 5):
            jid = _clean_str(row.get(f"Joint{i}"))
            node = node_map.get(jid)
            if node is not None:
                joints.append(node)
        if len(joints) < 3:
            continue

        joints = _order_polygon_nodes(joints)

        adata = assign.get(aid, {})
        sname = adata.get("section", "")
        sec_obj: AreaSection | None = ctx.area_section_objects.get(sname)

        if sec_obj is not None:
            thickness = float(sec_obj.thickness)
            material = sec_obj.material
        else:
            sdata = ctx.area_sections.get(sname, {})
            thickness = float(sdata.get("thickness", 0.2) or 0.2)
            material = sdata.get("material")

        if adata.get("thick_over") is not None:
            thickness = float(adata["thick_over"])

        try:
            area = builder.create_area(joints, thickness=thickness, label=f"A{aid}")
        except Exception as e:
            logger.error("[Area] %s: %s", aid, e, exc_info=True)
            continue

        area.section_name = sname
        area.area_section = sec_obj
        area.material = material
        area.mat_prop = adata.get("mat_prop", "")
        area.thick_over = adata.get("thick_over")
        area.offset_over = adata.get("offset_over")

        out[aid] = area

    return out, len(out)


# ============================================================================
# LINK
# ============================================================================
def create_links(builder, ctx: LoadContext, node_map: dict[str, Node]) -> int:
    rows = _rows(ctx.df_link_conn)
    if not rows:
        return 0

    prop_map = _parse_link_assign(ctx.df_link_assign)
    default_prop = next(iter(ctx.link_props), "LINK1")

    count = 0
    for row in rows:
        lid = _clean_str(row.get("Link"))
        ji = _clean_str(row.get("JointI"))
        jj = _clean_str(row.get("JointJ"))
        if not lid or ji not in node_map or jj not in node_map:
            continue
        builder.create_link(
            node_map[ji],
            node_map[jj],
            prop_name=prop_map.get(lid, default_prop),
            label=lid,
        )
        count += 1
    return count


# ============================================================================
# LOAD ASSIGNMENTS
# ============================================================================
def assign_loads(ctx: LoadContext, node_map, frame_map, area_map) -> None:
    _load_frame_loads(ctx, frame_map)
    _load_area_loads(ctx, area_map)


def assign_joint_loads(ctx: LoadContext, node_map: dict[str, Node]) -> int:
    if not ctx.joint_loads:
        return 0
    count = 0
    for joint_name, loads in ctx.joint_loads.items():
        node = node_map.get(joint_name)
        if node is None:
            continue
        node.loads.extend(loads)
        count += 1
    return count


def _load_frame_loads(ctx: LoadContext, frame_map: dict[str, Frame]) -> None:
    for r in _rows(ctx.df_frame_gravity):
        frame = frame_map.get(_clean_str(r.get("Frame")))
        if frame:
            frame.gravity_loads.append(FrameGravityLoad(
                pattern_name=_clean_str(r.get("LoadPat"), "DEFAULT"),
                multiplier_x=_safe_float(r, "MultiplierX"),
                multiplier_y=_safe_float(r, "MultiplierY"),
                multiplier_z=_safe_float(r, "MultiplierZ"),
            ))

    dist_rows = _rows(ctx.df_frame_distributed)
    if not dist_rows:
        return

    per_frame: dict[str, list[dict]] = defaultdict(list)
    for r in dist_rows:
        fid = _clean_str(r.get("Frame"))
        if not fid or fid not in frame_map:
            continue

        pat = _clean_str(r.get("LoadPat"), "DEFAULT")
        csys_raw = _clean_str(r.get("CoordSys"), "Local")
        csys_norm = "Global" if csys_raw.lower().startswith("g") else "Local"
        load_dir = _sap_frame_dir_code(_clean_str(r.get("Dir"), "Gravity"))
        force_or_moment = _clean_str(r.get("Type"), "Force")
        mode = _clean_str(r.get("Mode"), "REPLACE")
        dist_type = _clean_str(r.get("DistType"), "RelDist")

        is_rel = "REL" in dist_type.upper()
        if is_rel:
            x1 = _safe_float(r, "RelDistA", 0.0)
            x2 = _safe_float(r, "RelDistB", 1.0)
        else:
            length = frame_map[fid].get_length()
            abs_a = _opt_float(r.get("AbsDistA"))
            if abs_a is None:
                abs_a = _safe_float(r, "DistA", 0.0)
            abs_b = _opt_float(r.get("AbsDistB"))
            if abs_b is None:
                abs_b = _safe_float(r, "DistB", length)
            x1 = abs_a / length if length > 0.0 else 0.0
            x2 = abs_b / length if length > 0.0 else 1.0

        v1 = _safe_float(r, "FOverLA", 0.0)
        v2_opt = _opt_float(r.get("FOverLB"))
        v2 = v1 if v2_opt is None else v2_opt

        per_frame[fid].append({
            "pattern": pat,
            "csys": csys_norm,
            "load_dir": load_dir,
            "force_or_moment": force_or_moment,
            "mode": mode,
            "dist_type": dist_type,
            "is_rel": is_rel,
            "x1": x1, "x2": x2, "v1": v1, "v2": v2,
        })

    for fid, items_list in per_frame.items():
        frame = frame_map[fid]
        grouped: dict[tuple[str, str, str, str], list[dict]] = defaultdict(list)
        for row in items_list:
            grouped[(row["pattern"], row["load_dir"], row["csys"], row["force_or_moment"])].append(row)

        for (pattern, load_dir, csys_norm, force_or_moment), items in grouped.items():
            first = items[0]
            load_set = FrameDistributedLoad(
                pattern_name=pattern,
                coord_sys=csys_norm,
                load_dir=load_dir,
                mode=first["mode"],
                force_or_moment=force_or_moment,
                is_relative=first["is_rel"],
                coordinate_system=csys_norm.upper(),
                dist_type=first["dist_type"],
                segments=[],
            )
            for it in items:
                load_set.add_segment(x1=it["x1"], x2=it["x2"], q1=it["v1"], q2=it["v2"])
            frame.dist_load_sets[load_set.key] = load_set

def _load_area_loads(ctx: LoadContext, area_map: dict[str, Area], project=None) -> None:
    loads_mgr = getattr(project, "loads", None) if project is not None else None

    for r in _rows(ctx.df_area_uniform):
        area = area_map.get(_clean_str(r.get("Area")))
        if area:
            ul = AreaUniformLoad(
                pattern_name=_clean_str(r.get("LoadPat"), "DEFAULT"),
                direction=_sap_area_dir(_clean_str(r.get("Dir"), "Gravity")),
                value=_safe_float(r, "UnifLoad"),
            )
            area.uniform_loads.append(ul)
            if loads_mgr is not None and area.polygon is not None:
                loads_mgr.add_area_load_transfer(
                    area.polygon,
                    ul,
                    analysis_data=project.polygon_analysis_data(area.polygon),
                    transfer_target="areas",
                )

    for r in _rows(ctx.df_area_uniform_to_frame):
        area = area_map.get(_clean_str(r.get("Area")))
        if area:
            dt = DistType.from_input(_clean_str(r.get("DistType"), "One way"))
            utf = AreaUniformToFrameLoad(
                pattern_name=_clean_str(r.get("LoadPat"), "DEFAULT"),
                direction=_sap_area_dir(_clean_str(r.get("Dir"), "Gravity")),
                value=_safe_float(r, "UnifLoad"),
                dist_type=dt,
                coordinate_system=_clean_str(r.get("CoordSys"), "GLOBAL"),
            )
            area.uniform_to_frame_loads.append(utf)
            if loads_mgr is not None and area.polygon is not None:
                loads_mgr.add_area_load_transfer(
                    area.polygon,
                    AreaUniformLoad(
                        pattern_name=utf.pattern_name,
                        direction=utf.direction,
                        value=utf.value,
                        coordinate_system=utf.coordinate_system,
                    ),
                    analysis_data=project.polygon_analysis_data(area.polygon),
                    transfer_target="frames",
                    dist_type=dt,
                )