# geometry/math_utils.py
from __future__ import annotations
import numpy as np

UNIT_X = np.array([1.0, 0.0, 0.0], dtype=np.float32)
UNIT_Y = np.array([0.0, 1.0, 0.0], dtype=np.float32)
UNIT_Z = np.array([0.0, 0.0, 1.0], dtype=np.float32)


def normalize(v: np.ndarray, fallback: np.ndarray = UNIT_Z) -> np.ndarray:
    arr = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(arr))
    if n < 1e-10:
        return fallback.copy()
    return arr / n


def compute_plane_axes(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """3+ noktadan düzlem (u, v, normal) ortonormal baz vektörlerini float32 olarak döner."""
    if len(points) < 3:
        return UNIT_X.copy(), UNIT_Y.copy(), UNIT_Z.copy()

    normal = normalize(np.cross(points[1] - points[0], points[2] - points[0]))

    if abs(normal[2]) > 0.9:
        u, v = UNIT_X.copy(), UNIT_Y.copy()
    elif abs(normal[1]) > 0.9:
        u, v = UNIT_X.copy(), UNIT_Z.copy()
    elif abs(normal[0]) > 0.9:
        u, v = UNIT_Y.copy(), UNIT_Z.copy()
    else:
        u = normalize(np.cross(normal, UNIT_Z), fallback=UNIT_X)
        v = normalize(np.cross(normal, u), fallback=UNIT_Y)

    return u, v, normal