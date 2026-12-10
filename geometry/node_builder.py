# geometry/node_builder.py
from __future__ import annotations

import math
import numpy as np

from domain.element import Node

_STRIDE = 9


def _make_unit_icosphere() -> tuple[np.ndarray, np.ndarray]:
    """12 köşeli, 20 üçgenli birim küre (smooth normal = normalize(pos))."""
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


class NodeBuilder:
    # Sembol renkleri (R, G, B)
    COLOR_NODE = (0.25, 0.72, 0.95)
    COLOR_CONSTRAINT = (0.85, 0.35, 0.95)
    COLOR_RESTRAINT = (0.95, 0.42, 0.22)
    COLOR_SPRING = (0.22, 0.88, 0.55)

    AXIS = {
        "x": np.array([1.0, 0.0, 0.0], dtype=np.float32),
        "y": np.array([0.0, 1.0, 0.0], dtype=np.float32),
        "z": np.array([0.0, 0.0, 1.0], dtype=np.float32),
    }
    PERP = {
        "x": (
            np.array([0.0, 1.0, 0.0], dtype=np.float32),
            np.array([0.0, 0.0, 1.0], dtype=np.float32),
        ),
        "y": (
            np.array([0.0, 0.0, 1.0], dtype=np.float32),
            np.array([1.0, 0.0, 0.0], dtype=np.float32),
        ),
        "z": (
            np.array([1.0, 0.0, 0.0], dtype=np.float32),
            np.array([0.0, 1.0, 0.0], dtype=np.float32),
        ),
    }

    def __init__(self):
        self.size: float = 200.0
        self.show_restraints: bool = True
        self.show_springs: bool = True
        self.show_constraints: bool = True

    def set_size(self, size: float) -> bool:
        size = float(size)
        if size <= 0 or abs(self.size - size) < 1e-6:
            return False
        self.size = size
        return True

    def set_restraint_size(self, size: float) -> bool:
        return self.set_size(size)

    def build(self, node: Node) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        center = np.array([node.x, node.y, node.z], dtype=np.float32)
        vlist: list[float] = []
        clist: list[tuple[float, float, float]] = []
        ilist: list[int] = []

        has_constraint = bool(self.show_constraints and getattr(node, "constraint_name", None))
        has_restraint = False
        has_spring = False

        # 1) Restraint sembolleri
        if self.show_restraints:
            before = len(ilist)
            has_restraint = self._build_restraint(node, center, vlist, ilist)
            clist.extend([self.COLOR_RESTRAINT] * ((len(vlist) // _STRIDE) - len(clist)))

        # 2) Spring sembolleri
        if self.show_springs:
            has_spring = self._build_springs(node, center, vlist, ilist)
            clist.extend([self.COLOR_SPRING] * ((len(vlist) // _STRIDE) - len(clist)))

        # 3) Düğüm küresi (Constraint varsa daha belirgin ve mor/eflatun; yoksa standart küre)
        if has_constraint:
            self._add_sphere(center, self.size * 0.34, vlist, ilist)
            clist.extend([self.COLOR_CONSTRAINT] * ((len(vlist) // _STRIDE) - len(clist)))
        elif not (has_restraint or has_spring):
            self._add_sphere(center, self.size * 0.22, vlist, ilist)
            clist.extend([self.COLOR_NODE] * ((len(vlist) // _STRIDE) - len(clist)))
        else:
            # Mesnet veya yay varsa merkezde küçük bir çekirdek küre
            self._add_sphere(center, self.size * 0.16, vlist, ilist)
            clist.extend([self.COLOR_NODE] * ((len(vlist) // _STRIDE) - len(clist)))

        if not vlist:
            return (
                np.array([], dtype=np.float32),
                np.array([], dtype=np.float32),
                np.array([], dtype=np.uint32),
            )

        vertices = np.asarray(vlist, dtype=np.float32).reshape(-1, _STRIDE)
        vertices[:, :3] += center
        colors = np.asarray(clist, dtype=np.float32).reshape(-1, 3)
        return (
            vertices.reshape(-1),
            colors,
            np.asarray(ilist, dtype=np.uint32),
        )

    def _add_sphere(self, center: np.ndarray, radius: float, vlist: list, ilist: list) -> None:
        base = len(vlist) // _STRIDE
        cx, cy, cz = float(center[0]), float(center[1]), float(center[2])
        scaled = _UNIT_SPHERE_POS * float(radius)
        for p, n in zip(scaled, _UNIT_SPHERE_POS):
            vlist.extend((
                float(p[0]), float(p[1]), float(p[2]),
                float(n[0]), float(n[1]), float(n[2]),
                cx, cy, cz,
            ))
        ilist.extend((_UNIT_SPHERE_IDX + base).tolist())

    def build_simple(self, node: Node) -> tuple[np.ndarray, np.ndarray]:
        """Simple ve Shaded için aynı üçgen sembolü (non-indexed triangle list)."""
        v, c, i = self.build(node)
        if len(v) == 0 or len(i) == 0:
            return np.array([], dtype=np.float32), np.array([], dtype=np.float32)
        verts = v.reshape(-1, _STRIDE)[i].reshape(-1)
        cols = c[i].reshape(-1, 3)
        return verts.astype(np.float32), cols.astype(np.float32)

    # ------------------------------------------------------------------
    # RESTRAINT SEMBOLLERİ
    # ------------------------------------------------------------------
    def _build_restraint(self, node: Node, center: np.ndarray, vlist: list, ilist: list) -> bool:
        r = getattr(node, "restraint", None)
        if r is None or r.is_free():
            return False

        ux, uy, uz = bool(r.ux), bool(r.uy), bool(r.uz)
        rx, ry, rz = bool(r.rx), bool(r.ry), bool(r.rz)
        base = self.size * 2.2

        # Tam Ankastre (6 DOF tutulu): Düğüm altında sağlam blok
        if ux and uy and uz and rx and ry and rz:
            self._add_box(
                center,
                np.array([0.0, 0.0, -base * 0.45], dtype=np.float32),
                base * 0.9,
                vlist,
                ilist,
                scale=(1.0, 1.0, 0.65),
            )
            return True

        # Mafsallı Mesnet (Sadece ötelemeler tutulu, dönmeler serbest): Piramit
        if ux and uy and uz and not (rx or ry or rz):
            self._add_pyramid(center, np.array([0.0, 0.0, -1.0], dtype=np.float32), base, vlist, ilist)
            return True

        # Kısmi / Tekil DOF Mesnetler: Eksen bazlı ok + dönme halkası
        segs: list[list[float]] = []
        axes = (("x", ux, rx), ("y", uy, ry), ("z", uz, rz))
        for axis, t_lock, r_lock in axes:
            if t_lock:
                self._emit_arrow(segs, axis, base * 1.4)
            if r_lock:
                self._emit_ring(segs, axis, base * 0.65, n=12)

        if segs:
            self._segments_to_ribbon(np.asarray(segs, dtype=np.float32), self.size * 0.16, center, vlist, ilist)
            return True
        return False

    # ------------------------------------------------------------------
    # SPRING SEMBOLLERİ (spring_u1..u3, spring_r1..r3)
    # ------------------------------------------------------------------
    def _build_springs(self, node: Node, center: np.ndarray, vlist: list, ilist: list) -> bool:
        spring = getattr(node, "spring", None)
        su = (
            ("x", float(getattr(spring, "u1", 0.0) or 0.0)),
            ("y", float(getattr(spring, "u2", 0.0) or 0.0)),
            ("z", float(getattr(spring, "u3", 0.0) or 0.0)),
        )
        sr = (
            ("x", float(getattr(spring, "r1", 0.0) or 0.0)),
            ("y", float(getattr(spring, "r2", 0.0) or 0.0)),
            ("z", float(getattr(spring, "r3", 0.0) or 0.0)),
        )

        segs: list[list[float]] = []
        base = self.size * 2.8

        for axis, k in su:
            if abs(k) > 1e-12:
                self._emit_zigzag(segs, axis, base, teeth=5)

        for axis, k in sr:
            if abs(k) > 1e-12:
                self._emit_spiral_arc(segs, axis, base * 0.55)

        if not segs:
            return False

        self._segments_to_ribbon(np.asarray(segs, dtype=np.float32), self.size * 0.14, center, vlist, ilist)
        return True

    # ------------------------------------------------------------------
    # CONSTRAINT SEMBOLÜ (Diyafram / Master-Slave)
    # ------------------------------------------------------------------
    def _build_constraint_ring(self, center: np.ndarray, vlist: list, ilist: list) -> None:
        r = self.size * 1.15
        segs: list[list[float]] = []
        pts = [
            np.array([r, 0.0, 0.0], dtype=np.float32),
            np.array([0.0, r, 0.0], dtype=np.float32),
            np.array([-r, 0.0, 0.0], dtype=np.float32),
            np.array([0.0, -r, 0.0], dtype=np.float32),
        ]
        for k in range(4):
            p0, p1 = pts[k], pts[(k + 1) % 4]
            segs.append([float(p0[0]), float(p0[1]), float(p0[2]), float(p1[0]), float(p1[1]), float(p1[2])])
        self._segments_to_ribbon(np.asarray(segs, dtype=np.float32), self.size * 0.14, center, vlist, ilist)

    # ------------------------------------------------------------------
    # SEGMENT & PRİMİTİF YARDIMCILARI (Local Offset Uzayında)
    # ------------------------------------------------------------------
    def _emit_arrow(self, segs: list, axis: str, length: float) -> None:
        a = self.AXIS[axis]
        p1, p2 = self.PERP[axis]
        tip = np.zeros(3, dtype=np.float32)
        tail = -a * length
        head_base = -a * (length * 0.35)
        w = length * 0.18
        segs.append([*tail.tolist(), *tip.tolist()])
        for s in (p1, p2):
            b1 = head_base + s * w
            b2 = head_base - s * w
            segs.append([*b1.tolist(), *tip.tolist()])
            segs.append([*b2.tolist(), *tip.tolist()])

    def _emit_ring(self, segs: list, axis: str, radius: float, n: int = 12) -> None:
        p1, p2 = self.PERP[axis]
        prev = None
        for i in range(n + 1):
            ang = 2.0 * math.pi * i / n
            p = p1 * (radius * math.cos(ang)) + p2 * (radius * math.sin(ang))
            if prev is not None:
                segs.append([*prev.tolist(), *p.tolist()])
            prev = p

    def _emit_zigzag(self, segs: list, axis: str, length: float, teeth: int = 5) -> None:
        a = self.AXIS[axis]
        p1, _ = self.PERP[axis]
        amp = length * 0.14
        start = -a * (length * 0.15)
        end = -a * (length * 1.15)
        prev = start
        for i in range(teeth):
            t = (i + 0.5) / teeth
            pt = start * (1.0 - t) + end * t + p1 * (amp if i % 2 == 0 else -amp)
            segs.append([*prev.tolist(), *pt.tolist()])
            prev = pt
        segs.append([*prev.tolist(), *end.tolist()])

    def _emit_spiral_arc(self, segs: list, axis: str, radius: float, n: int = 14) -> None:
        a = self.AXIS[axis]
        p1, p2 = self.PERP[axis]
        prev = None
        for i in range(n + 1):
            t = i / n
            ang = 1.75 * math.pi * t
            r = radius * (0.45 + 0.55 * t)
            p = a * (radius * 0.25) + p1 * (r * math.cos(ang)) + p2 * (r * math.sin(ang))
            if prev is not None:
                segs.append([*prev.tolist(), *p.tolist()])
            prev = p

    def _segments_to_ribbon(self, segs: np.ndarray, width: float, center: np.ndarray, vlist: list, ilist: list) -> None:
        cam_hint = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        for s in segs.reshape(-1, 6):
            p0 = s[:3]
            p1 = s[3:]
            d = p1 - p0
            ln = float(np.linalg.norm(d))
            if ln < 1e-9:
                continue
            d = d / ln
            perp = np.cross(d, cam_hint)
            if np.linalg.norm(perp) < 1e-6:
                perp = np.cross(d, np.array([0.0, 1.0, 0.0], dtype=np.float32))
            perp = perp / np.linalg.norm(perp) * (width * 0.5)

            corners = (p0 - perp, p0 + perp, p1 + perp, p1 - perp)
            normal = np.cross(corners[1] - corners[0], corners[2] - corners[0])
            nl = float(np.linalg.norm(normal))
            normal = normal / nl if nl > 1e-9 else cam_hint

            base = len(vlist) // _STRIDE
            for c in corners:
                vlist.extend((
                    float(c[0]), float(c[1]), float(c[2]),
                    float(normal[0]), float(normal[1]), float(normal[2]),
                    float(center[0]), float(center[1]), float(center[2]),
                ))
            ilist.extend([base, base + 1, base + 2, base, base + 2, base + 3])

    def _add_pyramid(self, center: np.ndarray, direction: np.ndarray, size: float, vlist: list, ilist: list) -> None:
        tip = np.zeros(3, dtype=np.float32)
        h = size * 0.85
        w = size * 0.5
        base_c = direction * h
        b0 = base_c + np.array([-w, -w, 0.0], dtype=np.float32)
        b1 = base_c + np.array([w, -w, 0.0], dtype=np.float32)
        b2 = base_c + np.array([w, w, 0.0], dtype=np.float32)
        b3 = base_c + np.array([-w, w, 0.0], dtype=np.float32)

        tris = ((tip, b0, b1), (tip, b1, b2), (tip, b2, b3), (tip, b3, b0), (b0, b3, b2), (b0, b2, b1))
        cx, cy, cz = float(center[0]), float(center[1]), float(center[2])
        for p0, p1, p2 in tris:
            n = np.cross(p1 - p0, p2 - p0)
            nl = float(np.linalg.norm(n))
            n = n / nl if nl > 1e-9 else np.array([0.0, 0.0, 1.0], dtype=np.float32)
            base = len(vlist) // _STRIDE
            for p in (p0, p1, p2):
                vlist.extend((
                    float(p[0]), float(p[1]), float(p[2]),
                    float(n[0]), float(n[1]), float(n[2]),
                    cx, cy, cz,
                ))
            ilist.extend([base, base + 1, base + 2])

    def _add_box(
        self,
        center: np.ndarray,
        offset: np.ndarray,
        size: float,
        vlist: list,
        ilist: list,
        scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    ) -> None:
        hx, hy, hz = size * 0.5 * scale[0], size * 0.5 * scale[1], size * 0.5 * scale[2]
        corners = np.array([
            [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
            [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz],
        ], dtype=np.float32) + offset
        faces = (
            (0, 1, 2, 3, (0.0, 0.0, -1.0)),
            (4, 5, 6, 7, (0.0, 0.0, 1.0)),
            (0, 4, 7, 3, (-1.0, 0.0, 0.0)),
            (1, 5, 6, 2, (1.0, 0.0, 0.0)),
            (0, 1, 5, 4, (0.0, -1.0, 0.0)),
            (3, 2, 6, 7, (0.0, 1.0, 0.0)),
        )
        cx, cy, cz = float(center[0]), float(center[1]), float(center[2])
        for a, b, c, d, normal in faces:
            base = len(vlist) // _STRIDE
            for idx in (a, b, c, d):
                p = corners[idx]
                vlist.extend((
                    float(p[0]), float(p[1]), float(p[2]),
                    normal[0], normal[1], normal[2],
                    cx, cy, cz,
                ))
            ilist.extend([base, base + 1, base + 2, base, base + 2, base + 3])