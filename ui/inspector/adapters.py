# ui/inspector/adapters.py
from __future__ import annotations
import math
from typing import Any

from data.enums import PolygonType

MIXED = "__MIXED__"


def _apply_color(obj, v: dict) -> None:
    c = v.get("color")
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        if isinstance(getattr(obj, "color", None), tuple):
            obj.color = tuple(float(x) for x in c[:3])
        else:
            obj.color = list(c)


def _resolve_geom_and_struct(obj):
    t = type(obj).__name__
    if t == "Point":
        return obj, getattr(obj, "structural_node", None)
    if t == "Node":
        return getattr(obj, "point", obj), obj
    if t in ("Line", "Polygon", "Solid"):
        return obj, getattr(obj, "structural_elem", None)
    if t in ("Frame", "Link"):
        return getattr(obj, "line", obj), obj
    if t == "Area":
        return getattr(obj, "polygon", obj), obj
    if t == "SolidElement":
        return getattr(obj, "solid", obj), obj
    return obj, None


def _sync_common_fields(geom, st, v: dict) -> None:
    if "label" in v:
        lbl = str(v["label"])
        geom.label = lbl
        if st is not None:
            st.label = lbl
    if "is_visible" in v:
        vis = bool(v["is_visible"])
        if hasattr(geom, "is_visible"):
            geom.is_visible = vis
        if hasattr(geom, "visible"):
            geom.visible = vis
        if st is not None and hasattr(st, "is_visible"):
            st.is_visible = vis
    if v.get("color") is not None:
        _apply_color(geom, v)
        if st is not None:
            _apply_color(st, v)


def point_to_values(obj) -> dict[str, Any]:
    geom, st = _resolve_geom_and_struct(obj)
    r = getattr(st, "restraint", None) if st is not None else None
    return {
        "label": getattr(geom, "label", ""),
        "is_visible": bool(getattr(geom, "is_visible", True)),
        "color": list(geom.color[:3]) if getattr(geom, "color", None) else [0.75, 0.85, 1.0],
        "x": float(geom.x),
        "y": float(geom.y),
        "z": float(geom.z),
        "constraint_name": getattr(st, "constraint_name", None) or "" if st is not None else "",
        "restraint": (
            r.as_dict() if r is not None
            else {"ux": False, "uy": False, "uz": False, "rx": False, "ry": False, "rz": False}
        ),
    }


def values_to_point(obj, v: dict[str, Any]) -> None:
    geom, st = _resolve_geom_and_struct(obj)
    _sync_common_fields(geom, st, v)

    nx = float(v.get("x", geom.x))
    ny = float(v.get("y", geom.y))
    nz = float(v.get("z", geom.z))
    if hasattr(geom, "set_coords"):
        geom.set_coords(nx, ny, nz)
    else:
        geom.x, geom.y, geom.z = nx, ny, nz

    if st is not None:
        if "constraint_name" in v:
            st.constraint_name = str(v["constraint_name"]) or None
        r = v.get("restraint")
        if isinstance(r, dict):
            from domain.definition import Restraint
            overrides = {
                k: bool(r.get(k, False))
                for k in ("ux", "uy", "uz", "rx", "ry", "rz")
            }
            if st.restraint is None and any(overrides.values()):
                st.restraint = Restraint()
            if st.restraint is not None:
                for k, value in overrides.items():
                    setattr(st.restraint, k, value)
        if hasattr(st, "mark_dirty"):
            st.mark_dirty()

    if hasattr(geom, "mark_dirty"):
        geom.mark_dirty()


def line_to_values(obj) -> dict[str, Any]:
    geom, st = _resolve_geom_and_struct(obj)
    p1 = getattr(geom, "p1", None) or getattr(geom, "v1", None) or getattr(geom, "node_i", None)
    p2 = getattr(geom, "p2", None) or getattr(geom, "v2", None) or getattr(geom, "node_j", None)

    if p1 is not None and p2 is not None:
        length = math.dist((p1.x, p1.y, p1.z), (p2.x, p2.y, p2.z))
        p1_text = f"({p1.x:.2f}, {p1.y:.2f}, {p1.z:.2f})"
        p2_text = f"({p2.x:.2f}, {p2.y:.2f}, {p2.z:.2f})"
    else:
        length = 0.0
        p1_text = "—"
        p2_text = "—"

    vals: dict[str, Any] = {
        "label": getattr(geom, "label", "") or "",
        "is_visible": bool(getattr(geom, "is_visible", True)),
        "color": list(geom.color[:3]) if getattr(geom, "color", None) else [1.0, 1.0, 1.0],
        "p1_text": p1_text,
        "p2_text": p2_text,
        "length": f"{length:.3f}",
        "width": float(getattr(geom, "width", 1.0)),
        "style": str(getattr(geom, "style", "solid")),
        "is_column": bool(getattr(geom, "is_column", False)),
    }

    st_name = type(st).__name__ if st is not None else ""
    if st_name == "Frame":
        vals.update({
            "section": getattr(st, "section", None),
            "rotation_deg": float(getattr(st, "rotation_deg", 0.0)),
            "cardinal_pt": getattr(st, "cardinal_pt", "10 (centroid)"),
            "load_transfer": bool(getattr(st, "load_transfer", True)),
        })
    elif st_name == "Link":
        vals["propname"] = getattr(st, "propname", "")

    return vals


def values_to_line(obj, v: dict[str, Any]) -> None:
    geom, st = _resolve_geom_and_struct(obj)
    _sync_common_fields(geom, st, v)

    if "width" in v and hasattr(geom, "width"):
        geom.width = float(v["width"])
    if "style" in v and hasattr(geom, "style"):
        geom.style = str(v["style"])
    if "is_column" in v and hasattr(geom, "is_column"):
        geom.is_column = bool(v["is_column"])

    st_name = type(st).__name__ if st is not None else ""
    if st_name == "Frame":
        if "rotation_deg" in v:
            st.rotation_deg = float(v["rotation_deg"])
        sec = v.get("section")
        if sec is not None and hasattr(sec, "name"):
            st.section = sec
        if "cardinal_pt" in v:
            st.cardinal_pt = str(v["cardinal_pt"])
        if "load_transfer" in v:
            st.load_transfer = bool(v["load_transfer"])
        if hasattr(st, "mark_dirty"):
            st.mark_dirty()
    elif st_name == "Link":
        if "propname" in v:
            prop = v["propname"]
            st.propname = getattr(prop, "name", prop)
        if hasattr(st, "mark_dirty"):
            st.mark_dirty()

    if hasattr(geom, "mark_dirty"):
        geom.mark_dirty()


def polygon_to_values(obj, analysis_data=None, catalog=None) -> dict[str, Any]:
    geom, st = _resolve_geom_and_struct(obj)
    pt = getattr(geom, "poly_type", None)
    dt = getattr(geom, "dist_type", None)
    pts = getattr(geom, "points", None) or getattr(geom, "nodes", [])
    assoc_ids = (
        analysis_data.associated_frame_ids
        if analysis_data is not None
        else getattr(geom, "associated", [])
    )
    assigned_loads = getattr(analysis_data, "assigned_loads", []) if analysis_data is not None else []
    zones_by_dir = getattr(geom, "zone_children_by_direction", None) or {}

    vals: dict[str, Any] = {
        "label": getattr(geom, "label", ""),
        "is_visible": bool(getattr(geom, "is_visible", True)),
        "color": list(geom.color[:3]) if getattr(geom, "color", None) else [0.8, 0.3, 0.8],
        "poly_type": pt.name if hasattr(pt, "name") else str(pt or "GENERIC"),
        "dist_type": dt.name if hasattr(dt, "name") else str(dt or "TWO_WAY"),
        "vertex_count": len(pts),
        "assoc_count": len(assoc_ids),
        "load_count": len(assigned_loads),
        "zone_dirs": ", ".join(sorted(zones_by_dir.keys())) or "—",
        "show_zones_direction": getattr(geom, "show_zones_direction", None) or "",
    }
    if st is not None:
        sec = getattr(st, "area_section", None)
        sec_name = getattr(sec, "name", "") or getattr(st, "section_name", "") or ""
        mat = getattr(sec, "material", None) if sec is not None else getattr(st, "material", None)
        mat_name = getattr(mat, "name", "—") if mat is not None else "—"
        if sec is not None:
            sec_info = f"{sec.name} ({sec.area_type}, t={sec.thickness:g})"
        elif sec_name:
            sec_info = f"{sec_name} (tanımsız)"
        else:
            sec_info = "—"
        vals.update({
            "section_name": sec_name,
            "area_section": sec_info,
            "material_info": mat_name,
            "thickness": float(getattr(st, "thickness", 0.0) or 0.0),
        })
    return vals


def values_to_polygon(obj, v: dict[str, Any], analysis_data=None, catalog=None) -> None:
    from data.enums import DistType
    geom, st = _resolve_geom_and_struct(obj)
    _sync_common_fields(geom, st, v)
    pt = v.get("poly_type")
    if pt and hasattr(geom, "poly_type"):
        try:
            geom.poly_type = PolygonType[pt]
        except KeyError:
            pass
    dt = v.get("dist_type")
    if dt and hasattr(geom, "dist_type"):
        try:
            new_dt = DistType[dt]
            geom.dist_type = new_dt
            if analysis_data is not None:
                analysis_data.transfer_dist_type = new_dt
        except KeyError:
            pass
    if "show_zones_direction" in v and hasattr(geom, "show_zones_direction"):
        geom.show_zones_direction = str(v["show_zones_direction"]) or None
    if st is not None:
        if "section_name" in v:
            section_name = str(v["section_name"] or "")
            st.section_name = section_name
            section = (
                catalog.get_area_section(section_name)
                if catalog is not None and section_name
                else None
            )
            st.area_section = section
            st.material = getattr(section, "material", None) if section is not None else None
        if "thickness" in v:
            st.thickness = float(v["thickness"])
        if hasattr(st, "mark_dirty"):
            st.mark_dirty()
    if hasattr(geom, "mark_dirty"):
        geom.mark_dirty()


def solid_to_values(obj) -> dict[str, Any]:
    geom, st = _resolve_geom_and_struct(obj)
    mat = getattr(st, "material", None) if st is not None else None
    return {
        "label": getattr(geom, "label", ""),
        "is_visible": bool(getattr(geom, "is_visible", True)),
        "color": list(geom.color[:3]) if getattr(geom, "color", None) else [0.45, 0.75, 0.85],
        "vertex_count": len(getattr(geom, "points", [])),
        "face_count": len(getattr(geom, "faces", [])),
        "material_name": getattr(mat, "name", "—") if mat is not None else "—",
        "solid_prop": getattr(st, "solid_prop", "") if st is not None else "",
    }


def values_to_solid(obj, v: dict[str, Any]) -> None:
    geom, st = _resolve_geom_and_struct(obj)
    _sync_common_fields(geom, st, v)
    if st is not None:
        if "solid_prop" in v:
            st.solid_prop = str(v["solid_prop"])
        if hasattr(st, "mark_dirty"):
            st.mark_dirty()
    if hasattr(geom, "mark_dirty"):
        geom.mark_dirty()


def grid_to_values(grid) -> dict[str, Any]:
    return {
        "x_summary": ", ".join(f"{float(v):g}" for v in getattr(grid, "x_coords", [])),
        "y_summary": ", ".join(f"{float(v):g}" for v in getattr(grid, "y_coords", [])),
        "z_summary": ", ".join(f"{float(v):g}" for v in getattr(grid, "z_coords", [])),
        "show_labels": bool(getattr(grid, "show_labels", True)),
    }


def values_to_grid(grid, v: dict[str, Any]) -> None:
    if "show_labels" in v and hasattr(grid, "show_labels"):
        grid.show_labels = bool(v["show_labels"])
    if hasattr(grid, "mark_dirty"):
        grid.mark_dirty()


def element_to_values(obj, *, analysis_data=None, catalog=None) -> dict:
    name = type(obj).__name__
    if name in ("Point", "Node"):
        return point_to_values(obj)
    if name in ("Line", "Frame", "Link"):
        return line_to_values(obj)
    if name in ("Polygon", "Area"):
        return polygon_to_values(obj, analysis_data=analysis_data, catalog=catalog)
    if name in ("Solid", "SolidElement"):
        return solid_to_values(obj)
    if name == "Grid":
        return grid_to_values(obj)
    return {
        "label": getattr(obj, "label", ""),
        "is_visible": bool(getattr(obj, "is_visible", True)),
    }


def values_to_element(obj, values: dict, *, analysis_data=None, catalog=None) -> None:
    name = type(obj).__name__
    if name in ("Point", "Node"):
        values_to_point(obj, values)
    elif name in ("Line", "Frame", "Link"):
        values_to_line(obj, values)
    elif name in ("Polygon", "Area"):
        values_to_polygon(obj, values, analysis_data=analysis_data, catalog=catalog)
    elif name in ("Solid", "SolidElement"):
        values_to_solid(obj, values)
    elif name == "Grid":
        values_to_grid(obj, values)