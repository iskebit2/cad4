from __future__ import annotations
from utils.geometry_utils import calculate_normal

from collections import defaultdict

import numpy as np

from domain.element import Polygon
from tools.sap_frame_load_export import s2k_frame_distributed_lines

_TOLERANCE = 0.02

_GLOBAL_UNIT = {
    "4": np.array([1.0, 0.0, 0.0]),
    "5": np.array([0.0, 1.0, 0.0]),
    "6": np.array([0.0, 0.0, 1.0]),
    "7": np.array([0.0, 0.0, -1.0]),
}


def _polygon_area_3d(coords) -> float:
    points = np.asarray(coords, dtype=float)
    total = np.zeros(3)
    for a, b in zip(points[1:-1], points[2:]):
        total += np.cross(a - points[0], b - points[0])
    return float(np.linalg.norm(total)) / 2.0


def _frame_length(frame) -> float:
    return float(np.linalg.norm(np.subtract(frame.node_j.coords, frame.node_i.coords)))


def _zone_report(fields, poly) -> str:
    if not fields:
        return "zone yok"
    polygon_area = _polygon_area_3d([(n.x, n.y, n.z) for n in poly.nodes])
    first = fields[0][1].pattern_name
    zones = [coords for coords, load in fields if load.pattern_name == first]
    total = sum(_polygon_area_3d(coords) for coords in zones)
    closed = sum(1 for coords in zones if np.allclose(coords[0], coords[-1]))
    return (
        f"zone sayısı={len(zones)} Σalan/polygon={total / polygon_area:.3f} "
        f"kapalı halka={closed}"
    )


def _pattern_names(staged_loads) -> list[str]:
    return sorted({ls.pattern_name for sets in staged_loads.values() for ls in sets.values()})


def _resultant_along(mm, staged_loads, pattern_name: str, normal: np.ndarray) -> float:
    total = 0.0
    for frame_id, load_sets in staged_loads.items():
        frame = mm.frames[frame_id]
        length = _frame_length(frame)
        axes = np.asarray(frame.get_transformation_matrix(), dtype=float)
        for load_set in load_sets.values():
            if load_set.pattern_name != pattern_name:
                continue
            integral = length * sum(
                (s.x2 - s.x1) * (s.q1 + s.q2) / 2.0 for s in load_set.segments
            )
            if load_set.coord_sys == "Local":
                vector = axes[:, int(load_set.load_dir) - 1] * integral
            else:
                vector = _GLOBAL_UNIT[str(load_set.load_dir)] * integral
            total += float(vector @ normal)
    return total


def _profile_summary(staged_loads, pattern_name: str, limit: int) -> list[str]:
    lines = []
    for frame_id, load_sets in sorted(staged_loads.items()):
        for load_set in load_sets.values():
            if load_set.pattern_name != pattern_name:
                continue
            values = [v for s in load_set.segments for v in (s.q1, s.q2)]
            lines.append(
                f"    frame {frame_id}: dir={load_set.coord_sys}/{load_set.load_dir} "
                f"seg={len(load_set.segments)} q=[{min(values):.4g} .. {max(values):.4g}]"
            )
    return lines[:limit]


def check_wind(
    service,
    poly,
    *,
    cpe_kind: str = "cpe10",
    cpi_pos: float = 0.2,
    cpi_neg: float = -0.3,
    direction_keys: list[str] | None = None,
    dist_types: tuple = (None,),
    show_frames: int = 3,
    commit: bool = False,
) -> None:
    batch = None
    mm = service.math_model
    available = sorted(service.project.loads.wind_results)
    zone_keys = sorted(poly.zone_children_by_direction or {})
    keys = direction_keys or [key for key in available if key in zone_keys]
    print("wind_results:", available)
    print("zone yönleri:", zone_keys)
    if not keys:
        raise RuntimeError("Hem basınç sonucu hem zone listesi olan yön yok.")

    normal = np.asarray(calculate_normal(list(poly.nodes)), dtype=float)
    normal /= np.linalg.norm(normal)

    analysis = service.analysis_data(poly)
    original = analysis.transfer_dist_type
    failures: list[tuple] = []
    all_staged: dict[int, dict] = {}
    try:
        for dist in dist_types:
            if dist is not None:
                analysis.transfer_dist_type = dist
            for key in keys:
                fields = service.build_wind_zone_fields(
                    poly, key, cpe_kind=cpe_kind, cpi_pos=cpi_pos, cpi_neg=cpi_neg
                )
                expected: dict[str, float] = defaultdict(float)
                for coords, load in fields:
                    expected[load.pattern_name] += _polygon_area_3d(coords) * load.value

                print(f"\n{key}: {_zone_report(fields, poly)}")
                batch = service.stage_wind_direction(
                    poly, key, cpe_kind=cpe_kind, cpi_pos=cpi_pos, cpi_neg=cpi_neg
                )
                for fid, fsets in batch.staged_loads.items():
                    all_staged.setdefault(fid, {}).update(fsets)
                patterns = _pattern_names(batch.staged_loads)
                print(
                    f"\n== yön={key} dağıtım={analysis.transfer_dist_type} "
                    f"frame={batch.frame_count} segment={batch.segment_count} "
                    f"pattern={len(patterns)}"
                )

                for pattern in patterns:
                    got = _resultant_along(mm, batch.staged_loads, pattern, normal)
                    want = expected.get(pattern, 0.0)
                    error = abs(got - want) / max(abs(want), 1e-9)
                    status = "OK " if error <= _TOLERANCE else "HATA"
                    print(
                        f"  {status} {pattern:36s} beklenen={want:14.2f} "
                        f"bulunan={got:14.2f} hata={error * 100:5.2f}%"
                    )
                    if error > _TOLERANCE:
                        failures.append((key, pattern, error))

                missing = [
                    name for name, value in expected.items()
                    if abs(value) > 1e-9 and name not in patterns
                ]
                if missing:
                    print("  EKSİK pattern:", missing)
                    failures.extend((key, name, 1.0) for name in missing)

                if patterns:
                    print("  örnek profiller:", patterns[0])
                    for line in _profile_summary(batch.staged_loads, patterns[0], show_frames):
                        print(line)

                lines = s2k_frame_distributed_lines(
                    batch.staged_loads,
                    name_of=lambda i: getattr(mm.frames[i], "label", None) or str(i),
                    length_of=lambda i: _frame_length(mm.frames[i]),
                )
                print(f"  s2k satır sayısı: {len(lines) - 1}")
                for line in lines[1:3]:
                    print(" ", line)

                if commit:
                    service.commit_batch(batch)
    finally:
        analysis.transfer_dist_type = original

    if failures:
        raise AssertionError(f"{len(failures)} pattern toleransı aştı: {failures[:5]}")
    print("\nTüm rüzgar pattern'leri dengede.")

    return all_staged
