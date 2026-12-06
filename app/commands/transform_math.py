"""Dönüşüm matematiği ve eleman toplama. Hiçbir app/engine bağımlılığı yok (test edilebilir)."""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from typing import Any

Vec3 = tuple[float, float, float]
Xform = Callable[[Vec3], Vec3]

_EPS = 1e-12


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a: Vec3) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a: Vec3) -> Vec3:
    n = _norm(a)
    if not math.isfinite(n) or n < _EPS:
        raise ValueError("Eksen sıfır uzunlukta veya geçersiz.")
    return (a[0] / n, a[1] / n, a[2] / n)


def translation(dx: float, dy: float, dz: float) -> Xform:
    def fn(p: Vec3) -> Vec3:
        return (p[0] + dx, p[1] + dy, p[2] + dz)

    return fn


def rotation(center: Vec3, axis: Vec3, angle_deg: float) -> Xform:
    """Rodrigues: center noktasından geçen axis etrafında angle_deg (sağ el kuralı)."""
    k = _unit(axis)
    th = math.radians(angle_deg)
    c, s = math.cos(th), math.sin(th)
    cx, cy, cz = center

    def fn(p: Vec3) -> Vec3:
        v = (p[0] - cx, p[1] - cy, p[2] - cz)
        kxv = _cross(k, v)
        kdv = _dot(k, v) * (1.0 - c)
        return (
            cx + v[0] * c + kxv[0] * s + k[0] * kdv,
            cy + v[1] * c + kxv[1] * s + k[1] * kdv,
            cz + v[2] * c + kxv[2] * s + k[2] * kdv,
        )

    return fn


def signed_angle_deg(center: Vec3, a: Vec3, b: Vec3, axis: Vec3) -> float:
    """center'dan a'ya ve b'ye giden vektörlerin axis'e dik düzlemdeki işaretli açısı (derece)."""
    k = _unit(axis)
    va, vb = _sub(a, center), _sub(b, center)
    va = (va[0] - k[0] * _dot(va, k), va[1] - k[1] * _dot(va, k), va[2] - k[2] * _dot(va, k))
    vb = (vb[0] - k[0] * _dot(vb, k), vb[1] - k[1] * _dot(vb, k), vb[2] - k[2] * _dot(vb, k))
    if _norm(va) < _EPS or _norm(vb) < _EPS:
        raise ValueError("Referans noktası dönme merkeziyle çakışık.")
    return math.degrees(math.atan2(_dot(k, _cross(va, vb)), _dot(va, vb)))


def ucs_normal(ucs: Any) -> Vec3:
    """UCS'in düzlem normali (u × v). UCS yoksa veya bozuksa dünya Z."""
    try:
        n = _cross(
            (float(ucs.u[0]), float(ucs.u[1]), float(ucs.u[2])),
            (float(ucs.v[0]), float(ucs.v[1]), float(ucs.v[2])),
        )
        return _unit(n)
    except (AttributeError, TypeError, ValueError, IndexError):
        return (0.0, 0.0, 1.0)


def _has_xyz(obj: Any) -> bool:
    return all(hasattr(obj, a) for a in ("x", "y", "z"))


def _children(el: Any) -> list[Any]:
    out: list[Any] = []
    for name in ("node_i", "node_j", "p1", "p2"):
        child = getattr(el, name, None)
        if child is not None:
            out.append(child)
    for name in ("nodes", "points"):
        seq = getattr(el, name, None)
        if isinstance(seq, (list, tuple)):
            out.extend(c for c in seq if c is not None)
    return out


def collect_movables(elements: Iterable[Any]) -> list[Any]:
    """Seçimdeki elemanların taşınabilir noktalarını (x,y,z olan nesneler) tekrarsız toplar.

    Node/Point -> kendisi; Frame/Link -> uç node'ları; Area/Polygon -> köşeleri; Line -> p1,p2.
    Paylaşılan node bir kez döner.
    """
    seen: set[int] = set()
    out: list[Any] = []
    for el in elements:
        if el is None:
            continue
        candidates = [el] if _has_xyz(el) else [c for c in _children(el) if _has_xyz(c)]
        for obj in candidates:
            if id(obj) not in seen:
                seen.add(id(obj))
                out.append(obj)
    return out
