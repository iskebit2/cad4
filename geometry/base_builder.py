# geometry/base_builder.py
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Generic, TypeVar
import numpy as np

T = TypeVar("T")

MESH_STRIDE = 6    # x, y, z, nx, ny, nz
POINT_STRIDE = 9   # x, y, z, nx, ny, nz, cx, cy, cz


class BaseGeometryBuilder(ABC, Generic[T]):
    @staticmethod
    def empty_mesh() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return (
            np.empty(0, dtype=np.float32),
            np.empty((0, 3), dtype=np.float32),
            np.empty(0, dtype=np.uint32),
        )

    @staticmethod
    def empty_verts() -> np.ndarray:
        return np.empty(0, dtype=np.float32)

    @staticmethod
    def empty_indices() -> np.ndarray:
        return np.empty(0, dtype=np.uint32)

    @abstractmethod
    def build(self, element: T) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        raise NotImplementedError

    def build_all(self, elements: list[T]) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
        return [self.build(e) for e in elements]