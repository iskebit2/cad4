from utils.geometry_utils import calculate_normal, calculate_plane_axes, get_plane_frame
from utils.assoc_utils import build_assoc_plane, refresh_polygon_assoc
import re
from pathlib import Path

ROOT = Path(".")
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "utils"}

GEOM_FUNCS = {"calculate_normal", "calculate_plane_axes", "get_plane_frame"}
ASSOC_FUNCS = {"build_assoc_plane", "refresh_polygon_assoc"}

for path in ROOT.rglob("*.py"):
    if any(part in SKIP_DIRS for part in path.parts):
        continue

    text = path.read_text(encoding="utf-8")
    orig = text

    used_geom = set()
    used_assoc = set()

    if "calculate_normal(" in text:
        text = text.replace("calculate_normal(", "calculate_normal(")
        used_geom.add("calculate_normal")

    if "calculate_plane_axes(" in text:
        text = text.replace("calculate_plane_axes(", "calculate_plane_axes(")
        used_geom.add("calculate_plane_axes")

    # get_plane_frame(obj) -> get_plane_frame(obj)
    text, n1 = re.subn(r"\b([A-Za-z_][\w\.]*)\.get_plane_frame\(\)", r"get_plane_frame(\1)", text)
    if n1:
        used_geom.add("get_plane_frame")

    # build_assoc_plane(obj, ...) -> build_assoc_plane(obj, ...)
    text, n2 = re.subn(r"\b([A-Za-z_][\w\.]*)\.assoc_plane\(([^)]*)\)", r"build_assoc_plane(\1, \2)", text)
    text = text.replace(")", ")")
    if n2:
        used_assoc.add("build_assoc_plane")

    # refresh_polygon_assoc(obj, ...) -> refresh_polygon_assoc(obj, ...)
    text, n3 = re.subn(r"\b([A-Za-z_][\w\.]*)\.refresh_assoc\(([^)]*)\)", r"refresh_polygon_assoc(\1, \2)", text)
    text = text.replace(")", ")")
    if n3:
        used_assoc.add("refresh_polygon_assoc")

    if text != orig:
        imports = []
        if used_geom:
            imports.append(f"from utils.geometry_utils import {', '.join(sorted(used_geom))}")
        if used_assoc:
            imports.append(f"from utils.assoc_utils import {', '.join(sorted(used_assoc))}")

        lines = text.splitlines()
        insert_idx = 0
        for i, line in enumerate(lines):
            if line.startswith("from __future__"):
                insert_idx = i + 1
                break
        lines[insert_idx:insert_idx] = imports
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Güncellendi: {path}")
