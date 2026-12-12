# geometry/node_builder.py
from __future__ import annotations
import math
import numpy as np
from domain.element import Node
from geometry.base_builder import BaseGeometryBuilder, POINT_STRIDE
from geometry.math_utils import UNIT_X, UNIT_Y, UNIT_Z


def _make_unit_icosphere() -> tuple[np.ndarray, np.ndarray]:
    t = (1.0 + math.sqrt(5.0)) * 0.5
    raw = np.array([
        [-1,  t,  0], [ 1,  t,  0], [-1, -t,  0], [ 1, -t,  0],
        [ 0, -1,  t], [ 0,  1,  t], [ 0, -1, -t], [ 0,  1, -t],
        [ t,  0, -1], [ t,  0,  1], [-t,  0, -1], [-t,  0,  1],
    ], dtype=np.float32)
    norms = raw / np.linalg.norm(raw, axis=1, keepdims=True)
    faces = np.array([
        [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
        [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
        [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
        [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1],
    ], dtype=np.uint32)
    return norms, faces.reshape(-1)


_UNIT_SPHERE_POS, _UNIT_SPHERE_IDX = _make_unit_icosphere()

_UNIT_BOX_CORNERS = np.array([
    [-0.5, -0.5, -0.5], [0.5, -0.5, -0.5], [0.5, 0.5, -0.5], [-0.5, 0.5, -0.5],
    [-0.5, -0.5,  0.5], [0.5, -0.5,  0.5], [0.5, 0.5,  0.5], [-0.5, 0.5,  0.5],
], dtype=np.float32)

_BOX_FACES = (
    (0, 1, 2, 3, (0.0, 0.0, -1.0)),
    (4, 5, 6, 7, (0.0, 0.0, 1.0)),
    (0, 4, 7, 3, (-1.0, 0.0, 0.0)),
    (1, 5, 6, 2, (1.0, 0.0, 0.0)),
    (0, 1, 5, 4, (0.0, -1.0, 0.0)),
    (3, 2, 6, 7, (0.0, 1.0, 0.0)),
)


class NodeBuilder(BaseGeometryBuilder[Node]):
    COLOR_NODE       = (0.65, 0.68, 0.70)  # Silver
    COLOR_CONSTRAINT = (0.72, 0.55, 0.88)  # Soft violet
    COLOR_RESTRAINT  = (0.90, 0.55, 0.35)  # Warm copper
    COLOR_SPRING     = (0.35, 0.75, 0.65)  # Muted turquoise

    AXIS = {"x": UNIT_X, "y": UNIT_Y, "z": UNIT_Z}
    PERP = {
        "x": (UNIT_Y, UNIT_Z),
        "y": (UNIT_Z, UNIT_X),
        "z": (UNIT_X, UNIT_Y),
    }

    def __init__(self):
        self.size: float = 5
        self.show_restraints: bool = True
        self.show_springs: bool = True
        self.show_constraints: bool = True

    def set_size(self, size: float) -> bool:
        size = float(size)
        if size <= 0.0 or abs(self.size - size) < 1e-6:
            return False
        self.size = size
        return True

    def set_restraint_size(self, size: float) -> bool:
        return self.set_size(size)

    def build(self, node: Node) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if node is None:
            return self.empty_mesh()

        center = np.array([node.x, node.y, node.z], dtype=np.float32)
        vchunks: list[np.ndarray] = []
        cchunks: list[np.ndarray] = []
        ichunks: list[np.ndarray] = []
        v_offset = 0

        def _push(v_arr: np.ndarray, i_arr: np.ndarray, color: tuple[float, float, float]) -> None:
            nonlocal v_offset
            if len(v_arr) == 0:
                return
            vchunks.append(v_arr)
            cchunks.append(np.tile(np.array(color, dtype=np.float32), (len(v_arr), 1)))
            ichunks.append(i_arr + v_offset)
            v_offset += len(v_arr)

        has_constraint = bool(self.show_constraints and getattr(node, "constraint_name", None))
        has_restraint = False
        has_spring = False

        if self.show_restraints:
            rv, ri = self._build_restraint(node, center)
            if len(rv) > 0:
                has_restraint = True
                _push(rv, ri, self.COLOR_RESTRAINT)

        if self.show_springs:
            sv, si = self._build_springs(node, center)
            if len(sv) > 0:
                has_spring = True
                _push(sv, si, self.COLOR_SPRING)

        if has_constraint:
            sp_v, sp_i = self._make_sphere(center, self.size * 0.34)
            _push(sp_v, sp_i, self.COLOR_CONSTRAINT)
        elif not (has_restraint or has_spring):
            sp_v, sp_i = self._make_sphere(center, self.size * 0.22)
            _push(sp_v, sp_i, self.COLOR_NODE)
        else:
            sp_v, sp_i = self._make_sphere(center, self.size * 0.16)
            _push(sp_v, sp_i, self.COLOR_NODE)

        if not vchunks:
            return self.empty_mesh()

        vertices = np.vstack(vchunks)
        colors = np.vstack(cchunks)
        indices = np.concatenate(ichunks).astype(np.uint32)
        return vertices.reshape(-1), colors, indices

    def is_plain_node(self, node: Node) -> bool:
        if node is None:
            return False
        if self.show_constraints and getattr(node, "constraint_name", None):
            return False
        r = getattr(node, "restraint", None)
        if self.show_restraints and r is not None and not r.is_free():
            return False
        spring = getattr(node, "spring", None)
        if self.show_springs and spring is not None:
            vals = (
                getattr(spring, "u1", 0.0),
                getattr(spring, "u2", 0.0),
                getattr(spring, "u3", 0.0),
                getattr(spring, "r1", 0.0),
                getattr(spring, "r2", 0.0),
                getattr(spring, "r3", 0.0),
            )
            if any(abs(float(v or 0.0)) > 1e-12 for v in vals):
                return False
        return True

    def build_simple(self, node: Node) -> tuple[np.ndarray, np.ndarray]:
        # Serbest düğümler simple modda üçgen küre yerine GL_POINTS ile çizilir
        if self.is_plain_node(node):
            return self.empty_verts(), np.empty((0, 3), dtype=np.float32)
        v, c, i = self.build(node)
        if len(v) == 0 or len(i) == 0:
            return self.empty_verts(), np.empty((0, 3), dtype=np.float32)
        verts = v.reshape(-1, POINT_STRIDE)[i].reshape(-1)
        cols = c[i].reshape(-1, 3)
        return verts.astype(np.float32), cols.astype(np.float32)

    def build_simple_point(self, node: Node) -> tuple[np.ndarray, np.ndarray]:
        if not self.is_plain_node(node):
            return self.empty_verts(), np.empty((0, 3), dtype=np.float32)
        vert = np.array([
            node.x, node.y, node.z,
            0.0, 0.0, 1.0,
            node.x, node.y, node.z,
        ], dtype=np.float32)
        col = np.array([self.COLOR_NODE], dtype=np.float32)
        return vert, col

    def _build_restraint(self, node: Node, center: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        r = getattr(node, "restraint", None)
        if r is None or r.is_free():
            return np.empty((0, POINT_STRIDE), dtype=np.float32), np.empty(0, dtype=np.uint32)

        ux, uy, uz = bool(r.ux), bool(r.uy), bool(r.uz)
        rx, ry, rz = bool(r.rx), bool(r.ry), bool(r.rz)
        base = self.size * 2.2

        if ux and uy and uz and rx and ry and rz:
            return self._make_box(
                center,
                np.array([0.0, 0.0, -base * 0.45], dtype=np.float32),
                base * 0.9,
                scale=(1.0, 1.0, 0.65),
            )
        if ux and uy and uz and not (rx or ry or rz):
            return self._make_pyramid(center, np.array([0.0, 0.0, -1.0], dtype=np.float32), base)

        segs: list[list[float]] = []
        for axis, t_lock, r_lock in (("x", ux, rx), ("y", uy, ry), ("z", uz, rz)):
            if t_lock:
                self._emit_arrow(segs, axis, base * 1.4)
            if r_lock:
                self._emit_ring(segs, axis, base * 0.65, n=12)

        if not segs:
            return np.empty((0, POINT_STRIDE), dtype=np.float32), np.empty(0, dtype=np.uint32)
        return self._segments_to_ribbon(np.asarray(segs, dtype=np.float32), self.size * 0.16, center)

    def _build_springs(
        self, node: Node, center: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:

        spring = getattr(node, "spring", None)
        if spring is None:
            return (
                np.empty((0, POINT_STRIDE), dtype=np.float32),
                np.empty(0, dtype=np.uint32),
            )

        translations = (
            ("x", float(getattr(spring, "u1", 0) or 0)),
            ("y", float(getattr(spring, "u2", 0) or 0)),
            ("z", float(getattr(spring, "u3", 0) or 0)),
        )

        rotations = (
            ("x", float(getattr(spring, "r1", 0) or 0)),
            ("y", float(getattr(spring, "r2", 0) or 0)),
            ("z", float(getattr(spring, "r3", 0) or 0)),
        )

        segs = []
        length = self.size * 2.8

        for axis, k in translations:
            if abs(k) > 1e-12:
                self._emit_spring_coil(
                    segs, axis, length,
                    turns=4.5,
                    radius=length * 0.13,
                )

        for axis, k in rotations:
            if abs(k) > 1e-12:
                self._emit_rotation_arc(
                    segs, axis,
                    radius=length * 0.55,
                )

        if not segs:
            return (
                np.empty((0, POINT_STRIDE), dtype=np.float32),
                np.empty(0, dtype=np.uint32),
            )

        return self._segments_to_ribbon(
            np.asarray(segs, dtype=np.float32),
            self.size * 0.14,
            center,
        )

    def _emit_arrow(self, segs: list, axis: str, length: float) -> None:
        a = self.AXIS[axis]
        p1, p2 = self.PERP[axis]
        tip = np.zeros(3, dtype=np.float32)
        tail = -a * length
        head_base = -a * (length * 0.35)
        w = length * 0.18
        segs.append([*tail.tolist(), *tip.tolist()])
        for s in (p1, p2):
            segs.append([*(head_base + s * w).tolist(), *tip.tolist()])
            segs.append([*(head_base - s * w).tolist(), *tip.tolist()])

    def _emit_ring(self, segs: list, axis: str, radius: float, n: int = 12) -> None:
        p1, p2 = self.PERP[axis]
        angles = np.linspace(0.0, 2.0 * math.pi, n + 1, dtype=np.float32)
        pts = np.outer(radius * np.cos(angles), p1) + np.outer(radius * np.sin(angles), p2)
        segs.extend(np.hstack((pts[:-1], pts[1:])).tolist())

    def _emit_spring_coil(
        self,
        segs: list,
        axis: str,
        length: float,
        turns: float = 4.5,
        radius: float = 0.0,
        steps_per_turn: int = 12,
    ) -> None:

        a = self.AXIS[axis]
        p1, p2 = self.PERP[axis]

        radius = radius or length * 0.13

        start = length * 0.12
        end = length * 1.15

        n = max(8, int(turns * steps_per_turn))

        t = np.linspace(0.0, 1.0, n + 1, dtype=np.float32)

        distance = start + (end - start) * t
        angle = 2.0 * math.pi * turns * t

        pts = (
            -np.outer(distance, a)
            + np.outer(radius * np.cos(angle), p1)
            + np.outer(radius * np.sin(angle), p2)
        )

        # Yay başlangıç bağlantısı
        segs.append([
            *(-a * start).tolist(),
            *pts[0].tolist(),
        ])

        # Helis gövdesi
        segs.extend(
            np.hstack((pts[:-1], pts[1:])).tolist()
        )

        # Yay bitiş bağlantısı
        segs.append([
            *pts[-1].tolist(),
            *(-a * end).tolist(),
        ])

    def _emit_rotation_arc(
        self,
        segs: list,
        axis: str,
        radius: float,
        n: int = 28,
    ) -> None:

        p1, p2 = self.PERP[axis]

        # 270 derecelik yay
        start_angle = math.radians(35)
        end_angle = math.radians(305)

        angles = np.linspace(
            start_angle,
            end_angle,
            n + 1,
            dtype=np.float32,
        )

        pts = (
            np.outer(radius * np.cos(angles), p1)
            + np.outer(radius * np.sin(angles), p2)
        )

        # Dairesel yay
        segs.extend(
            np.hstack((pts[:-1], pts[1:])).tolist()
        )

        # Ok ucu
        tip = pts[-1]

        tangent = (
            -math.sin(end_angle) * p1
            + math.cos(end_angle) * p2
        )

        radial = (
            math.cos(end_angle) * p1
            + math.sin(end_angle) * p2
        )

        arrow_length = radius * 0.24
        arrow_width = radius * 0.12

        base = tip - tangent * arrow_length

        left = base + radial * arrow_width
        right = base - radial * arrow_width

        segs.append([*left.tolist(), *tip.tolist()])
        segs.append([*right.tolist(), *tip.tolist()])

    @staticmethod
    def _make_sphere(center: np.ndarray, radius: float) -> tuple[np.ndarray, np.ndarray]:
        n = len(_UNIT_SPHERE_POS)
        verts = np.empty((n, POINT_STRIDE), dtype=np.float32)
        verts[:, :3] = _UNIT_SPHERE_POS * float(radius)
        verts[:, 3:6] = _UNIT_SPHERE_POS
        verts[:, 6:9] = center
        return verts, _UNIT_SPHERE_IDX

    @staticmethod
    def _segments_to_ribbon(segs: np.ndarray, width: float, center: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        vlist: list[float] = []
        ilist: list[int] = []
        cx, cy, cz = float(center[0]), float(center[1]), float(center[2])

        for s in segs.reshape(-1, 6):
            p0, p1 = s[:3], s[3:]
            d = p1 - p0
            ln = float(np.linalg.norm(d))
            if ln < 1e-9:
                continue
            d = d / ln
            ref = UNIT_Z if abs(float(d[2])) < 0.90 else UNIT_Y

            perp = np.cross(d, ref)
            perp /= float(np.linalg.norm(perp))

            perp *= width * 0.5

            corners = (p0 - perp, p0 + perp, p1 + perp, p1 - perp)
            normal = np.cross(corners[1] - corners[0], corners[2] - corners[0])
            nl = float(np.linalg.norm(normal))
            normal = normal / nl if nl > 1e-9 else UNIT_Z

            base = len(vlist) // POINT_STRIDE
            for c in corners:
                vlist.extend((
                    float(c[0]), float(c[1]), float(c[2]),
                    float(normal[0]), float(normal[1]), float(normal[2]),
                    cx, cy, cz,
                ))
            ilist.extend([base, base + 1, base + 2, base, base + 2, base + 3])

        if not vlist:
            return np.empty((0, POINT_STRIDE), dtype=np.float32), np.empty(0, dtype=np.uint32)
        return np.asarray(vlist, dtype=np.float32).reshape(-1, POINT_STRIDE), np.asarray(ilist, dtype=np.uint32)

    @staticmethod
    def _make_pyramid(center: np.ndarray, direction: np.ndarray, size: float) -> tuple[np.ndarray, np.ndarray]:
        tip = np.zeros(3, dtype=np.float32)
        h, w = size * 0.85, size * 0.5
        base_c = direction * h
        b0 = base_c + np.array([-w, -w, 0.0], dtype=np.float32)
        b1 = base_c + np.array([w, -w, 0.0], dtype=np.float32)
        b2 = base_c + np.array([w, w, 0.0], dtype=np.float32)
        b3 = base_c + np.array([-w, w, 0.0], dtype=np.float32)

        tris = ((tip, b0, b1), (tip, b1, b2), (tip, b2, b3), (tip, b3, b0), (b0, b3, b2), (b0, b2, b1))
        verts = np.empty((len(tris) * 3, POINT_STRIDE), dtype=np.float32)
        for idx, (p0, p1, p2) in enumerate(tris):
            n = np.cross(p1 - p0, p2 - p0)
            nl = float(np.linalg.norm(n))
            n = n / nl if nl > 1e-9 else UNIT_Z
            row = idx * 3
            verts[row, :3] = p0
            verts[row + 1, :3] = p1
            verts[row + 2, :3] = p2
            verts[row:row + 3, 3:6] = n
            verts[row:row + 3, 6:9] = center
        return verts, np.arange(len(tris) * 3, dtype=np.uint32)

    @staticmethod
    def _make_box(
        center: np.ndarray,
        offset: np.ndarray,
        size: float,
        scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    ) -> tuple[np.ndarray, np.ndarray]:
        corners = _UNIT_BOX_CORNERS * (np.asarray(scale, dtype=np.float32) * size) + offset
        verts = np.empty((24, POINT_STRIDE), dtype=np.float32)
        idxs = np.empty(36, dtype=np.uint32)

        for f_idx, (a, b, c, d, normal) in enumerate(_BOX_FACES):
            v_base = f_idx * 4
            i_base = f_idx * 6
            verts[v_base:v_base + 4, :3] = corners[[a, b, c, d]]
            verts[v_base:v_base + 4, 3:6] = normal
            verts[v_base:v_base + 4, 6:9] = center
            idxs[i_base:i_base + 6] = [v_base, v_base + 1, v_base + 2, v_base, v_base + 2, v_base + 3]
        return verts, idxs