# ui/helpers/path_access.py
from __future__ import annotations

from typing import Any


def read_path(obj: Any, path: str, default: Any = None) -> Any:
    """Noktalı yol üzerinden (örn. 'restraint.ux') güvenli okuma yapar."""
    if obj is None or not path:
        return default
    cur = obj
    for part in path.split("."):
        if cur is None:
            return default
        if isinstance(cur, dict):
            cur = cur.get(part, default)
        else:
            cur = getattr(cur, part, default)
    return cur


def write_path(obj: Any, path: str, value: Any) -> bool:
    """Noktalı yol üzerinden güvenli yazma yapar; Node/Point koordinatlarını set_coords ile günceller."""
    if obj is None or not path:
        return False

    parts = path.split(".")
    cur = obj
    for part in parts[:-1]:
        if cur is None:
            return False
        cur = cur.get(part) if isinstance(cur, dict) else getattr(cur, part, None)

    if cur is None:
        return False

    leaf = parts[-1]
    tname = type(cur).__name__

    # Node veya Point koordinatı değişiyorsa set_coords() tetikle (bağlı Frame/Area güncellensin)
    if tname in ("Node", "Point") and leaf in ("x", "y", "z"):
        pt = cur if tname == "Point" else getattr(cur, "point", None)
        if pt is not None and hasattr(pt, "set_coords"):
            nx = float(value) if leaf == "x" else pt.x
            ny = float(value) if leaf == "y" else pt.y
            nz = float(value) if leaf == "z" else pt.z
            pt.set_coords(nx, ny, nz)
            if hasattr(cur, "mark_dirty"):
                cur.mark_dirty()
            return True

    if isinstance(cur, dict):
        cur[leaf] = value
    else:
        setattr(cur, leaf, value)

    if hasattr(cur, "mark_dirty"):
        cur.mark_dirty()
    if cur is not obj and hasattr(obj, "mark_dirty"):
        obj.mark_dirty()
    return True