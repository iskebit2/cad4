from typing import Any, Callable

from ui.helpers.schemas.base_schema import (
    Action, Field, Group, Table, Section, DEFAULT_PALETTE, PICKER_SCHEMAS,
)
from ui.helpers.schemas import element_schema, story_schema, viewport_schema

_SCHEMAS: dict[str, Callable[[Any], list[Group | Table]]] = {
    "Point": element_schema.point_schema,
    "Node": element_schema.point_schema,
    "Line": element_schema.line_schema,
    "Frame": element_schema.line_schema,
    "Link": element_schema.line_schema,
    "Polygon": element_schema.polygon_schema,
    "Area": element_schema.polygon_schema,
    "Solid": element_schema.solid_schema,
    "Grid": story_schema.grid_schema,
    "Plane": story_schema.plane_schema,
    "StoryDefinition": story_schema.story_schema,
    "Viewport": viewport_schema.viewport_schema,
    "ViewportFilterProxy": viewport_schema.filter_proxy_schema,
    # "ViewportVolumeProxy": viewport_schema.volume_proxy_schema,
}

__all__ = ["_SCHEMAS", "Action", "Field", "Group", "Table", "Section",
           "DEFAULT_PALETTE", "PICKER_SCHEMAS"]


def schema_for_object(obj):
    from ui.helpers.schemas import _SCHEMAS
    fn = _SCHEMAS.get(type(obj).__name__) if obj is not None else None
    return fn(obj) if fn is not None else []

def schema_for(type_name: str, obj=None):
    fn = _SCHEMAS.get(type_name)
    return fn(obj) if fn is not None else []

def get_path(obj, path: str):
    """'a.b.c' yolundan değer okur."""
    cur = obj
    for part in path.split("."):
        if cur is None:
            return None
        cur = getattr(cur, part, None)
    return cur


def set_path(obj, path: str, value) -> None:
    """'a.b.c' yoluna değer yazar."""
    parts = path.split(".")
    cur = obj
    for part in parts[:-1]:
        cur = getattr(cur, part, None)
        if cur is None:
            return
    setattr(cur, parts[-1], value)