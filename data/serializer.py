# data/serializer.py
import dataclasses
import json
import weakref
import zipfile
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np

from core.units import UnitSystem
from data.enums import ENUM_REGISTRY, PolygonType
from domain.grid import Grid, ObliqueAxis, Axis
from domain.definition import (
    AreaLoadTransfer, AreaSection, AnalysisManager, AreaGravityLoad,
    AreaRefTemperatureLoad, AreaStrainLoad, AreaSurfacePressureLoad,
    AreaTemperatureLoad, AreaUniformLoad, AreaUniformToFrameLoad,
    AreaWindPressureLoad, AutoSeismicTSC2018, ComboItem, FrameBaseLoadRecord,
    FrameDistributedLoad, FrameGravityLoad, FrameTemperatureLoad,
    FrameTransferRecord, GeneralProjectInfo, LinkProp, LinkPropLinear,
    LoadCase, LoadCombination, LoadManager, LoadPattern, LoadSegment,
    Material, ModalCase, NodalMass, PointLoad, ProjectConfig, ProjectInfo,
    QuadDefinition, ReportManager, ResponseSpectrumCase,
    ResponseSpectrumLoadAssignment, Restraint, Section, SectionCut, SnowLoadSpec,
    Spring, SeismicConfig, SiteInformation, SnowConfig, SpectrumFunction,
    StaticLoadAssignment, SteelConfig, TimberConfig, WindConfig,
    WindDirectionResult, WindLoadSpec, WindResult, WindZone, WindZoneSpec,
    ConstraintDefinition, MassAssembly, MassContribution,
    SDPolygonPoint, SDShape, SDSection,
)
from domain.element import Area, Frame, Link, Node, Solid, SolidElement
from domain.lighting import Light, LightingSettings
from domain.math_model import MathModel, PolygonAnalysisData
from domain.element import Point, Line, Polygon
from domain.scene import Scene

from logging_config import CadLogger

logger = CadLogger.get(__name__)


DATACLASS_REGISTRY: dict[str, type] = {
    cls.__name__: cls for cls in (
        Grid, ObliqueAxis, Axis, Point, Line, Polygon, Solid, SolidElement,
        Light, LightingSettings,
        PolygonAnalysisData,
        ProjectInfo, GeneralProjectInfo, SiteInformation, ProjectConfig,
        WindConfig, SnowConfig, SeismicConfig, TimberConfig, SteelConfig,
        LoadPattern,
        StaticLoadAssignment, LoadCase, ModalCase, ComboItem,
        LoadCombination, SpectrumFunction, ResponseSpectrumLoadAssignment,
        ResponseSpectrumCase, AutoSeismicTSC2018, PointLoad,
        FrameDistributedLoad, FrameGravityLoad, FrameTemperatureLoad,
        AreaGravityLoad, AreaRefTemperatureLoad, AreaStrainLoad,
        AreaSurfacePressureLoad, AreaTemperatureLoad, AreaUniformLoad,
        AreaUniformToFrameLoad, AreaWindPressureLoad,
        AreaLoadTransfer, SnowLoadSpec, WindZoneSpec, WindLoadSpec,
        FrameTransferRecord, FrameBaseLoadRecord,
        Material, Section,
        AreaSection, LinkProp, LinkPropLinear, Restraint, AnalysisManager,
        LoadManager, WindResult, ReportManager, SectionCut, QuadDefinition,
        ConstraintDefinition, LoadSegment, MassAssembly, MassContribution,
        NodalMass, Spring,
        SDPolygonPoint, SDShape, SDSection, WindDirectionResult, WindZone,
    )
}

CLASS_REGISTRY: dict[str, type] = {
    "Point": Point, "Line": Line, "Polygon": Polygon, "Solid": Solid,
    "SolidElement": SolidElement, "Node": Node, "Frame": Frame,
    "Area": Area, "Link": Link,
}
DATACLASS_REGISTRY["Vertex"] = Point
POLYGON_ANALYSIS_FIELDS = (
    "windplane", "uniform_to_frame_loads", "associated_frame_ids",
    "assigned_loads", "transfer_target", "transfer_dist_type",
    "is_load_area",
)

_EXTRA_ENUMS: dict[str, type[Enum]] = {
    "UnitSystem": UnitSystem,
}

def _encode(obj: Any) -> Any:
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, np.ndarray):
        return {"__ndarray__": obj.tolist()}
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, Enum):
        return {"__enum__": type(obj).__name__, "value": obj.value}
    if isinstance(obj, tuple):
        return {"__tuple__": [_encode(v) for v in obj]}
    if isinstance(obj, (set, frozenset)):
        return {"__set__": [_encode(v) for v in obj]}
    if (
        dataclasses.is_dataclass(obj)
        and type(obj) not in CLASS_REGISTRY.values()
    ):
        data = {"__dataclass__": type(obj).__name__}
        for f in dataclasses.fields(obj):
            data[f.name] = _encode(getattr(obj, f.name))
        return data
    if isinstance(obj, dict):
        return {"__dict__": {str(k): _encode(v) for k, v in obj.items()}}
    if isinstance(obj, list):
        return {"__list__": [_encode(v) for v in obj]}
    if hasattr(obj, "__dict__"):
        data = {"__object__": type(obj).__name__}
        for k, v in obj.__dict__.items():
            if k in (
                "project", "_plane_associations_dirty", "is_selected",
                "_dependents", "structural_node", "structural_elem",
            ):
                continue
            data[k] = _encode(v)
        return data
    return str(obj)

def _hydrate_node(instance: Node, decoded: dict[str, Any]) -> Node:
    pt = decoded.get("point")
    if pt is None:
        x = decoded.pop("_x", decoded.pop("x", None))
        y = decoded.pop("_y", decoded.pop("y", None))
        z = decoded.pop("_z", decoded.pop("z", None))
        if x is None or y is None or z is None:
            raise ValueError("Node kaydında 'point' veya (x, y, z) koordinatları eksik.")
        decoded["point"] = Point(float(x), float(y), float(z))
    elif isinstance(pt, dict):
        decoded["point"] = _to_point(pt)
    elif isinstance(pt, (list, tuple)) and len(pt) >= 3:
        decoded["point"] = Point(float(pt[0]), float(pt[1]), float(pt[2]))
    else:
        # Vertex veya Point benzeri bir nesne geldiyse Point'e normalize et
        if not isinstance(pt, Point) and hasattr(pt, "x"):
            decoded["point"] = Point(float(pt.x), float(pt.y), float(pt.z))

    # Eski kalıntı anahtarları temizle
    for k in ("_x", "_y", "_z", "x", "y", "z"):
        decoded.pop(k, None)

    restraint = decoded.get("restraint")
    if restraint is None:
        decoded["restraint"] = Restraint()
    elif isinstance(restraint, dict):
        decoded["restraint"] = Restraint(**{
            dof: (
                restraint.get(dof, False).strip().upper() in ("YES", "TRUE", "1")
                if isinstance(restraint.get(dof, False), str)
                else bool(restraint.get(dof, False))
            )
            for dof in Restraint.DOF_ORDER
        })

    spring = decoded.get("spring")
    if not isinstance(spring, Spring):
        values = spring if isinstance(spring, dict) else {}
        decoded["spring"] = Spring(*(
            float(values.get(dof, decoded.pop(f"spring_{dof}", 0.0)) or 0.0)
            for dof in ("u1", "u2", "u3", "r1", "r2", "r3")
        ))
    else:
        for dof in ("u1", "u2", "u3", "r1", "r2", "r3"):
            decoded.pop(f"spring_{dof}", None)

    for field_name, legacy_names in (
        ("mass", ("mass_1", "mass_2", "mass_3", "mmi_1", "mmi_2", "mmi_3")),
        (
            "added_mass",
            (
                "added_mass_1", "added_mass_2", "added_mass_3",
                "added_mmi_1", "added_mmi_2", "added_mmi_3",
            ),
        ),
    ):
        mass = decoded.get(field_name)
        if isinstance(mass, NodalMass):
            for name in legacy_names:
                decoded.pop(name, None)
            continue
        values = mass if isinstance(mass, dict) else {}
        value_names = ("m1", "m2", "m3", "i1", "i2", "i3")
        decoded[field_name] = NodalMass(*(
            float(values.get(value_name, decoded.pop(legacy_name, 0.0)) or 0.0)
            for value_name, legacy_name in zip(value_names, legacy_names)
        ))

    instance.__dict__.update(decoded)
    if isinstance(instance.point, Point):
        instance.point.structural_node = instance
    return instance

def _to_point(raw: Any) -> Point:
    if isinstance(raw, Point):
        return raw
    if isinstance(raw, Node):
        return raw.point
    if isinstance(raw, dict):
        x = raw.get("_x", raw.get("x", 0.0))
        y = raw.get("_y", raw.get("y", 0.0))
        z = raw.get("_z", raw.get("z", 0.0))
        data = {
            key: raw[key]
            for key in (
                "is_visible", "needs_update", "color", "show_axes_override",
                "unique_id", "pick_id", "element_type",
            )
            if key in raw
        }
        return Point(
            float(x), float(y), float(z),
            label=str(raw.get("label", "")),
            **data,
        )
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        return Point(float(raw[0]), float(raw[1]), float(raw[2]))
    if hasattr(raw, "x"):
        return Point(float(raw.x), float(raw.y), float(raw.z))
    raise ValueError(f"Point'e dönüştürülemeyen veri: {raw!r}")

def _hydrate_point(instance: Point, decoded: dict[str, Any]) -> Point:
    x = decoded.pop("_x", decoded.pop("x", 0.0))
    y = decoded.pop("_y", decoded.pop("y", 0.0))
    z = decoded.pop("_z", decoded.pop("z", 0.0))
    decoded.pop("_dependents", None)
    decoded.pop("structural_node", None)
    label = decoded.pop("label", "")
    allowed = {
        "is_visible", "needs_update", "color", "show_axes_override",
        "unique_id", "pick_id", "element_type",
    }
    point = Point(
        float(x), float(y), float(z),
        label=label,
        **{k: v for k, v in decoded.items() if k in allowed},
    )
    point._dependents = weakref.WeakSet()
    point.structural_node = None
    return point


def _hydrate_polygon(instance: Polygon, decoded: dict[str, Any]) -> Polygon:
    pts = decoded.pop("points", None)
    if pts is None:
        pts = decoded.pop("nodes", None)
    else:
        decoded.pop("nodes", None)

    decoded["points"] = [_to_point(point) for point in (pts or [])]
    decoded.setdefault("zone_children_by_direction", {})
    decoded.setdefault("associated", set())
    decoded.setdefault("excluded", set())
    decoded.setdefault("structural_elem", None)

    instance.__dict__.update(decoded)
    if hasattr(instance, "_bind_points"):
        instance._bind_points()
    return instance


def _hydrate_line(instance: Line, decoded: dict[str, Any]) -> Line:
    if "p1" not in decoded and "v1" in decoded:
        decoded["p1"] = decoded.pop("v1")
    else:
        decoded.pop("v1", None)

    if "p2" not in decoded and "v2" in decoded:
        decoded["p2"] = decoded.pop("v2")
    else:
        decoded.pop("v2", None)

    decoded["p1"] = _to_point(decoded.get("p1", (0.0, 0.0, 0.0)))
    decoded["p2"] = _to_point(decoded.get("p2", (0.0, 0.0, 0.0)))
    decoded.setdefault("structural_elem", None)
    instance.__dict__.update(decoded)
    if hasattr(instance, "_bind_points"):
        instance._bind_points()
    return instance

def _hydrate_solid(instance: Solid, decoded: dict[str, Any]) -> Solid:
    decoded["points"] = [_to_point(point) for point in decoded.get("points", ())]
    decoded.setdefault("faces", [])
    decoded.setdefault("structural_elem", None)
    instance.__dict__.update(decoded)
    for point in instance.points:
        point.register_dependent(instance)
    return instance


def _hydrate_object(cls, instance, decoded: dict[str, Any]):
    if cls is Point:
        return _hydrate_point(instance, decoded)
    if cls is Node:
        return _hydrate_node(instance, decoded)
    if cls is Polygon:
        return _hydrate_polygon(instance, decoded)
    if cls is Line:
        return _hydrate_line(instance, decoded)
    if cls is Solid:
        return _hydrate_solid(instance, decoded)
    instance.__dict__.update(decoded)
    return instance

def _decode(obj: Any) -> Any:
    if isinstance(obj, list):
        return [_decode(v) for v in obj]
    if not isinstance(obj, dict):
        return obj
    if "__ndarray__" in obj:
        return np.array(obj["__ndarray__"], dtype=float)
    if "__enum__" in obj:
        enum_name = obj["__enum__"]
        enum_cls = ENUM_REGISTRY.get(enum_name) or _EXTRA_ENUMS.get(enum_name)
        if enum_cls is None:
            raise KeyError(f"Bilinmeyen enum türü: {enum_name}")
        val = obj["value"]
        if enum_cls is UnitSystem and isinstance(val, str):
            return UnitSystem.from_sap(val)
        return enum_cls(val)
    if "__tuple__" in obj:
        return tuple(_decode(v) for v in obj["__tuple__"])
    if "__set__" in obj:
        return set(_decode(v) for v in obj["__set__"])
    if "__list__" in obj:
        return [_decode(v) for v in obj["__list__"]]
    if "__dict__" in obj:
        return {k: _decode(v) for k, v in obj["__dict__"].items()}

    if "__dataclass__" in obj:
        class_name = obj["__dataclass__"]
        cls = DATACLASS_REGISTRY.get(class_name) or CLASS_REGISTRY.get(class_name)
        if cls is None:
            return obj
        decoded = {
            key: _decode(value)
            for key, value in obj.items()
            if key not in ("__dataclass__", "is_selected")
        }
        if cls in CLASS_REGISTRY.values():
            instance = cls.__new__(cls)
            instance.is_selected = False
            return _hydrate_object(cls, instance, decoded)
        fields = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in decoded.items() if k in fields})

    if "__object__" in obj:
        cls = CLASS_REGISTRY.get(obj["__object__"])
        if not cls:
            return obj
        instance = cls.__new__(cls)
        instance.is_selected = False
        decoded = {}
        for k, v in obj.items():
            if k in ("__object__", "is_selected"):
                continue
            if k == "poly_type":
                decoded_value = _decode(v)
                decoded[k] = (
                    decoded_value if isinstance(decoded_value, PolygonType)
                    else PolygonType(decoded_value)
                ) if cls is Polygon else decoded_value
            else:
                decoded[k] = _decode(v)
        return _hydrate_object(cls, instance, decoded)
    return obj


class DomainJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Enum):
            return obj.name
        if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
            return dataclasses.asdict(obj)
        if isinstance(obj, (set, frozenset, tuple)):
            return list(obj)
        if isinstance(obj, bytes):
            return obj.decode("utf-8", errors="replace")
        return super().default(obj)


def save_project_file(project, path: Path) -> None:
    scene = project.scene
    math_model = project.math_model
    scene_payload = {
        "grid": _encode(scene.grid),
        "lighting": _encode(scene.lighting),
        "show_local_axes": scene.show_local_axes,
        "show_local_axes_for_selected": scene.show_local_axes_for_selected,
        "show_local_axes_scale": scene.show_local_axes_scale,
    }
    math_model_payload = {
        "units": math_model.units,
        "points": {str(k): _encode(v) for k, v in math_model.points.items()},
        "nodes": [_encode(n) for n in math_model.nodes.values()],
        "frames": [_encode(f) for f in math_model.frames.values()],
        "areas": [_encode(a) for a in math_model.areas.values()],
        "links": [_encode(l) for l in math_model.links.values()],
        "polygons": {str(k): _encode(v) for k, v in math_model.polygons.items()},
        "lines": {str(k): _encode(v) for k, v in math_model.lines.items()},
        "solids": {str(k): _encode(v) for k, v in math_model.solids.items()},
        "polygon_analysis": {
            str(k): _encode(v)
            for k, v in math_model.polygon_analysis.items()
        },
    }
    u_sys = project.unit_system
    payload = {
        "version": 9,
        "info": _encode(project.info),
        "general_info": _encode(project.general_info),
        "site_info": _encode(project.site_info),
        "config": _encode(project.config),
        "scene": scene_payload,
        "math_model": math_model_payload,
        "loads": _encode(project.loads),
        "analysis": _encode(project.analysis),
        "report": _encode(project.report),
        "analysis_results_path": getattr(project, "analysis_results_path", None),
        "unit_system": u_sys.value if isinstance(u_sys, Enum) else u_sys,
        "materials": {k: _encode(v) for k, v in project.materials.items()},
        "sections": {k: _encode(v) for k, v in project.sections.items()},
        "area_sections": {k: _encode(v) for k, v in project.area_sections.items()},
        "link_props": {k: _encode(v) for k, v in project.link_props.items()},
        "load_patterns": {k: _encode(v) for k, v in project.load_patterns.items()},
        "load_cases": {k: _encode(v) for k, v in project.load_cases.items()},
        "modal_cases": {k: _encode(v) for k, v in project.modal_cases.items()},
        "combinations": {k: _encode(v) for k, v in project.combinations.items()},
        "spectrum_functions": {k: _encode(v) for k, v in project.spectrum_functions.items()},
        "response_spectrum_cases": {k: _encode(v) for k, v in project.response_spectrum_cases.items()},
        "auto_seismics": {k: _encode(v) for k, v in project.auto_seismics.items()},
        "mass_source_map": project.mass_source_map,
        "section_cuts": {k: _encode(v) for k, v in project.section_cuts.items()},
        "constraint_definitions": {
            k: _encode(v)
            for k, v in getattr(
                project, "constraint_definitions",
                getattr(project, "constraints", {}),
            ).items()
        },
        "diaphragms": getattr(project, "diaphragms", {}),
        "joint_constraints": project.joint_constraints,
        "frame_modifiers": getattr(project, "frame_modifiers", {}),
        "frame_design_procs": getattr(project, "frame_design_procs", {}),
        "frame_auto_mesh": getattr(project, "frame_auto_mesh", {}),
        "transfer_grid_step": float(getattr(project, "transfer_grid_step", 0.0)),
        "transfer_grid_bins": int(getattr(project, "transfer_grid_bins", 12)),
    }
    content = json.dumps(payload, cls=DomainJSONEncoder, indent=2, ensure_ascii=False)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.json", content)


def load_project_file(path: Path):
    from domain.project import Project

    with zipfile.ZipFile(path, "r") as zf:
        if "project.json" not in zf.namelist():
            raise ValueError(f"project.json arşivde yok: {zf.namelist()}")
        payload = json.loads(zf.read("project.json").decode("utf-8"))

    proj = Project()
    analysis_results_path = payload.get("analysis_results_path")
    if isinstance(analysis_results_path, str) and analysis_results_path.strip():
        result_path = Path(analysis_results_path).expanduser()
        if not result_path.is_absolute():
            result_path = Path(path).expanduser().resolve().parent / result_path
        proj.analysis_results_path = str(result_path.resolve())

    proj.info = _decode(payload.get("info", {}))
    proj.general_info = _decode(payload.get("general_info", {}))
    proj.site_info = _decode(payload.get("site_info", {}))
    proj.config = _decode(payload.get("config", {}))
    proj.loads = _decode(payload.get("loads", {}))
    proj.analysis = _decode(payload.get("analysis", {}))
    proj.report = _decode(payload.get("report", {}))
    scene_data = payload.get("scene", {})
    math_model_data = payload.get("math_model")
    if not isinstance(math_model_data, dict):
        math_model_data = scene_data if isinstance(scene_data, dict) else {}
    decoded_grid = _decode(
        scene_data.get("grid", payload.get("grid", {}))
        if isinstance(scene_data, dict) else payload.get("grid", {})
    )
    if decoded_grid:
        proj.scene.grid = decoded_grid
    decoded_lighting = _decode(
        scene_data.get("lighting", {})
        if isinstance(scene_data, dict) else {}
    )
    if isinstance(decoded_lighting, LightingSettings):
        proj.scene.lighting = decoded_lighting

    encoded_points = (
        math_model_data.get(
            "points",
            scene_data.get("points", payload.get("points", {})),
        )
        if isinstance(scene_data, dict) else payload.get("points", {})
    )
    encoded_polygons = (
        math_model_data.get(
            "polygons",
            scene_data.get("polygons", payload.get("polygons", {})),
        )
        if isinstance(scene_data, dict) else payload.get("polygons", {})
    )
    encoded_lines = (
        math_model_data.get(
            "lines",
            scene_data.get("lines", payload.get("lines", {})),
        )
        if isinstance(scene_data, dict) else payload.get("lines", {})
    )
    encoded_solids = (
        math_model_data.get(
            "solids",
            scene_data.get("solids", payload.get("solids", {})),
        )
        if isinstance(scene_data, dict) else payload.get("solids", {})
    )

    raw_unit = payload.get("unit_system", UnitSystem.N_MM)
    if isinstance(raw_unit, UnitSystem):
        proj.unit_system = raw_unit
    elif isinstance(raw_unit, str):
        proj.unit_system = UnitSystem.from_sap(raw_unit)
    elif isinstance(raw_unit, int):
        proj.unit_system = UnitSystem(raw_unit)

    for key, attr in (
        ("materials", "materials"), ("sections", "sections"),
        ("area_sections", "area_sections"), ("link_props", "link_props"),
        ("load_patterns", "load_patterns"), ("load_cases", "load_cases"),
        ("modal_cases", "modal_cases"), ("combinations", "combinations"),
        ("spectrum_functions", "spectrum_functions"),
        ("response_spectrum_cases", "response_spectrum_cases"),
        ("auto_seismics", "auto_seismics"), ("section_cuts", "section_cuts"),
    ):
        setattr(proj, attr, {k: _decode(v) for k, v in payload.get(key, {}).items()})

    if proj.auto_seismics:
        proj.loads.auto_seismic.update(proj.auto_seismics)
    proj.auto_seismics = proj.loads.auto_seismic
    
    decoded_constraints = {
        k: _decode(v) for k, v in payload.get("constraint_definitions", {}).items()
    }
    if hasattr(proj, "constraint_definitions"):
        proj.constraint_definitions = decoded_constraints
    else:
        proj.constraints = decoded_constraints

    proj.mass_source_map = payload.get("mass_source_map", {})
    proj.diaphragms = payload.get("diaphragms", {})
    proj.joint_constraints = payload.get("joint_constraints", {})
    proj.frame_modifiers = payload.get("frame_modifiers", {})
    proj.frame_design_procs = payload.get("frame_design_procs", {})
    proj.frame_auto_mesh = payload.get("frame_auto_mesh", {})

    math_model = MathModel()
    math_model.units = math_model_data.get("units", "N, mm, C")

    def _records(collection):
        if isinstance(collection, dict):
            return collection.values()
        if isinstance(collection, (list, tuple)):
            return collection
        return ()

    point_map: dict[int, Point] = {}

    def _resolve_point(raw, *, add_to_model: bool = True) -> Point:
        point = _to_point(raw)
        canonical = point_map.get(point.unique_id)
        if canonical is not None:
            return canonical
        point_map[point.unique_id] = point
        if add_to_model:
            math_model.add_point(point)
        return point

    for raw_point in _records(encoded_points):
        _resolve_point(_decode(raw_point))

    for key, value in math_model_data.get("polygon_analysis", {}).items():
        decoded = _decode(value)
        if isinstance(decoded, PolygonAnalysisData):
            math_model.polygon_analysis[int(key)] = decoded
    polygon_entries = (
        encoded_polygons.items()
        if isinstance(encoded_polygons, dict)
        else enumerate(_records(encoded_polygons))
    )
    for key, raw_polygon in polygon_entries:
        key_text = str(key)
        polygon_id = int(key_text) if key_text.isdigit() else key
        if polygon_id in math_model.polygon_analysis:
            continue
        if not isinstance(raw_polygon, dict):
            continue
        legacy = {
            name: _decode(raw_polygon[name])
            for name in POLYGON_ANALYSIS_FIELDS if name in raw_polygon
        }
        if legacy:
            math_model.polygon_analysis[int(polygon_id)] = PolygonAnalysisData(
                **legacy,
            )
    if isinstance(scene_data, dict):
        proj.scene.show_local_axes = bool(scene_data.get("show_local_axes", False))
        proj.scene.show_local_axes_for_selected = bool(
            scene_data.get("show_local_axes_for_selected", True)
        )
        proj.scene.show_local_axes_scale = float(
            scene_data.get("show_local_axes_scale", 1.0)
        )

    node_map: dict[int, Node] = {}
    for n_data in _records(math_model_data.get("nodes", [])):
        node = _decode(n_data)
        if isinstance(node, Node) and node.unique_id not in node_map:
            node.point = _resolve_point(node.point, add_to_model=False)
            node.point.structural_node = node
            node.connected = []
            math_model.add_node(node)
            node_map[node.unique_id] = node

    def _resolve(ref):
        if isinstance(ref, Node):
            return node_map.get(ref.unique_id, ref)
        uid = ref.get("unique_id") if isinstance(ref, dict) else ref
        return node_map.get(int(uid)) if uid is not None else None

    for f_data in _records(math_model_data.get("frames", [])):
        frame = _decode(f_data)
        if isinstance(frame, Frame):
            frame.node_i = _resolve(frame.node_i) or frame.node_i
            frame.node_j = _resolve(frame.node_j) or frame.node_j
            if frame.line is not None and frame.node_i and frame.node_j:
                frame.line.set_endpoints(frame.node_i.point, frame.node_j.point)
                frame.line.structural_elem = frame
            if isinstance(frame.section, str):
                frame.section = proj.get_section_by_name(frame.section)
            if frame.node_i and frame.node_j:
                math_model.add_frame(frame)

    for a_data in _records(math_model_data.get("areas", [])):
        area = _decode(a_data)
        if isinstance(area, Area):
            area.nodes = [n for n in (_resolve(x) for x in area.nodes) if n]
            if area.nodes:
                math_model.add_area(area)

    for l_data in _records(math_model_data.get("links", [])):
        link = _decode(l_data)
        if isinstance(link, Link):
            link.node_i = _resolve(link.node_i) or link.node_i
            link.node_j = _resolve(link.node_j) or link.node_j
            if link.node_i and link.node_j:
                math_model.add_link(link)

    polygon_map: dict[int, Polygon] = {}
    for raw_polygon in _records(encoded_polygons):
        polygon = _decode(raw_polygon)
        if isinstance(polygon, Polygon):
            polygon.set_points([_resolve_point(point) for point in polygon.points])
            math_model.add_polygon(polygon)
            polygon_map[polygon.unique_id] = polygon
            for name in POLYGON_ANALYSIS_FIELDS:
                polygon.__dict__.pop(name, None)

    for raw_line in _records(encoded_lines):
        line = _decode(raw_line)
        if isinstance(line, Line):
            line.set_endpoints(
                _resolve_point(line.p1),
                _resolve_point(line.p2),
            )
            math_model.add_line(line)

    decoded_solids = [
        _decode(raw_solid) for raw_solid in _records(encoded_solids)
    ]
    solid_map: dict[int, Solid] = {}

    def _register_solid(solid: Solid) -> Solid:
        for point in solid.points:
            point.unregister_dependent(solid)
        solid.points = [_resolve_point(point) for point in solid.points]
        for point in solid.points:
            point.register_dependent(solid)
        faces = []
        for face in solid.faces:
            if isinstance(face, Polygon):
                canonical = polygon_map.get(face.unique_id)
                if canonical is None:
                    face.set_points([_resolve_point(point) for point in face.points])
                    canonical = face
                    polygon_map[face.unique_id] = face
                faces.append(canonical)
            else:
                faces.append(face)
        solid.faces = faces
        existing = solid_map.get(solid.unique_id)
        if existing is not None:
            return existing
        solid_map[solid.unique_id] = solid
        math_model.add_solid(solid)
        return solid

    for element in decoded_solids:
        if isinstance(element, Solid):
            _register_solid(element)

    for element in decoded_solids:
        if type(element) is Solid:
            _register_solid(element)

    proj.transfer_grid_step = float(payload.get("transfer_grid_step", 0.0))
    proj.transfer_grid_bins = int(payload.get("transfer_grid_bins", 12))
    proj.math_model = math_model
    proj.math_model.mark_dirty()
    proj.math_model.refresh_bounds()
    proj.scene.mark_dirty()
    proj.scene.refresh_bounds()

    if proj.analysis_results_path:
        result_path = Path(proj.analysis_results_path)
        if not result_path.is_file():
            proj.analysis_results_warning = (
                f"Analiz sonuç dosyası bulunamadı: {result_path}"
            )
            logger.warning("[Serializer] %s", proj.analysis_results_warning)
        else:
            try:
                from analysis.force_recovery import load_report_analysis_results

                proj.analysis_results = load_report_analysis_results(result_path)
            except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile) as exc:
                proj.analysis_results_warning = (
                    f"Analiz sonuç dosyası okunamadı: {result_path} ({exc})"
                )
                logger.warning("[Serializer] %s", proj.analysis_results_warning)

    return proj