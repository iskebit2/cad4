# domain/ucs.py
from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np


def _v3(x, y=None, z=None) -> np.ndarray:
    """(3,) float ndarray üretir; dizi de kabul eder."""
    if y is None and z is None:
        arr = np.asarray(x, dtype=float).reshape(3)
    else:
        arr = np.array([float(x), float(y), float(z)], dtype=float)
    return arr


def _normalize(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        raise ValueError("Sıfır uzunluklu vektör normalize edilemez")
    return v / n


@dataclass
class UCS:
    """Yerel koordinat sistemi (AutoCAD UCS yaklaşımı).

    Geometri global koordinatlarda kalır; UCS yalnızca kullanıcının
    koordinatları nasıl yorumlayacağını ve yeni geometriyi hangi
    referansa göre oluşturacağını belirler.

    Eksenler ortonormaldir: x_axis, y_axis, z_axis (sağ el kuralı).
    """

    origin: np.ndarray = field(default_factory=lambda: _v3(0.0, 0.0, 0.0))
    x_axis: np.ndarray = field(default_factory=lambda: _v3(1.0, 0.0, 0.0))
    y_axis: np.ndarray = field(default_factory=lambda: _v3(0.0, 1.0, 0.0))
    z_axis: np.ndarray = field(default_factory=lambda: _v3(0.0, 0.0, 1.0))

    def __post_init__(self) -> None:
        self.origin = _v3(self.origin)
        self.x_axis = _normalize(_v3(self.x_axis))
        y_raw = _v3(self.y_axis)
        z = np.cross(self.x_axis, y_raw)
        if float(np.linalg.norm(z)) < 1e-12:
            raise ValueError("x_axis ve y_axis paralel olamaz")
        self.z_axis = _normalize(z)
        self.y_axis = np.cross(self.z_axis, self.x_axis)

    # ------------------------------------------------------------------
    # Kurucular
    # ------------------------------------------------------------------
    @classmethod
    def global_xy(cls, z: float = 0.0) -> "UCS":
        return cls(
            origin=_v3(0.0, 0.0, float(z)),
            x_axis=_v3(1.0, 0.0, 0.0),
            y_axis=_v3(0.0, 1.0, 0.0),
        )

    @classmethod
    def from_axes(cls, origin, x_axis, y_axis) -> "UCS":
        return cls(origin=_v3(origin), x_axis=_v3(x_axis), y_axis=_v3(y_axis))

    @classmethod
    def from_3_points(cls, p0, p1, p2) -> "UCS":
        o = _v3(p0)
        x = _v3(p1) - o
        y = _v3(p2) - o
        return cls.from_axes(o, x, y)

    @classmethod
    def from_2_points_z_up(cls, p0, p1) -> "UCS":
        o = _v3(p0)
        x = _v3(p1) - o
        z_up = _v3(0.0, 0.0, 1.0)
        return cls.from_axes(o, x, z_up)

    @classmethod
    def from_preset(cls, preset: str) -> "UCS":
        p = (preset or "").strip().lower()
        if p in ("xy", "top", "plan", ""):
            return cls.global_xy(0.0)
        if p in ("xz", "front"):
            # XZ düzlemi: yerel x = global X, yerel y = global Z
            return cls.from_axes(
                _v3(0.0, 0.0, 0.0),
                _v3(1.0, 0.0, 0.0),
                _v3(0.0, 0.0, 1.0),
            )
        if p in ("yz", "right", "side"):
            return cls.from_axes(
                _v3(0.0, 0.0, 0.0),
                _v3(0.0, 1.0, 0.0),
                _v3(0.0, 0.0, 1.0),
            )
        # iso ve bilinmeyen: XY düzlemi (kamera yönü ayrıca set_view_preset ile)
        return cls.global_xy(0.0)

    # ------------------------------------------------------------------
    # Dönüşümler
    # ------------------------------------------------------------------
    def _rotation(self) -> np.ndarray:
        return np.column_stack([self.x_axis, self.y_axis, self.z_axis])

    def to_local(self, point) -> np.ndarray:
        p = _v3(point) - self.origin
        return self._rotation().T @ p

    def to_global(self, point) -> np.ndarray:
        local = _v3(point)
        return self._rotation() @ local + self.origin

    def vector_to_local(self, vector) -> np.ndarray:
        return self._rotation().T @ _v3(vector)

    def vector_to_global(self, vector) -> np.ndarray:
        return self._rotation() @ _v3(vector)

    # ------------------------------------------------------------------
    # ViewUCS uyumluluğu (Viewport/ViewVolume bu adları kullanıyor)
    # ------------------------------------------------------------------
    @property
    def u(self) -> np.ndarray:
        return self.x_axis

    @property
    def v(self) -> np.ndarray:
        return self.y_axis

    @property
    def normal(self) -> np.ndarray:
        return self.z_axis

    def world_to_local(self, point) -> np.ndarray:
        return self.to_local(point)

    def local_to_world(self, uvw) -> np.ndarray:
        return self.to_global(uvw)

    def matrix_4x4(self) -> np.ndarray:
        m = np.eye(4, dtype=float)
        m[:3, 0] = self.x_axis
        m[:3, 1] = self.y_axis
        m[:3, 2] = self.z_axis
        m[:3, 3] = self.origin
        return m