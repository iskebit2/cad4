# tests/test_area_to_frame_transfer.py
"""
AreaToFrame + polygon_loads_to_frame_transfer entegrasyon testi.

Pytest ile çalıştırılabilir veya doğrudan python ile.
"""
from __future__ import annotations

import numpy as np
import pytest

from data.enums import DistType, LoadDirection
from domain.definition import AreaUniformLoad
from domain.element import Point, Polygon
from domain.grid import Grid
from domain.math_model import MathModel
from domain.project import Project
from domain.story import StoryDefinition
from tools.area_to_frame import AreaToFrame, TransferBatch


# ============================================================================
# Test Fixture — Basit 4x4 m döşeme + 2 kiriş
# ============================================================================

def _make_project():
    """4x4 m döşeme, 4 kenarında kiriş, ortada 1 kiriş."""
    proj = Project()
    mm = proj.math_model

    # 4 köşe + 2 orta nokta
    pts = {
        "P1": Point(label="P1", x=0.0, y=0.0, z=0.0),
        "P2": Point(label="P2", x=4000.0, y=0.0, z=0.0),
        "P3": Point(label="P3", x=4000.0, y=4000.0, z=0.0),
        "P4": Point(label="P4", x=0.0, y=4000.0, z=0.0),
    }
    for k, p in pts.items():
        mm.points[k] = p

    # Kirişler — 4 kenar + 1 orta (X yönünde)
    from domain.element import Frame

    def add_frame(uid, p1, p2):
        f = Frame(
            label=f"F{uid}",
            unique_id=uid,
            node_i=p1,
            node_j=p2,
        )
        mm.frames[uid] = f
        return f

    add_frame(1, pts["P1"], pts["P2"])  # alt kenar
    add_frame(2, pts["P2"], pts["P3"])  # sağ kenar
    add_frame(3, pts["P3"], pts["P4"])  # üst kenar
    add_frame(4, pts["P4"], pts["P1"])  # sol kenar

    # Polygon — 4 köşe
    poly = Polygon(
        label="DÖŞEME_1",
        unique_id=100,
        points=[pts["P1"], pts["P2"], pts["P3"], pts["P4"]],
        poly_type=None,
    )
    poly.associated = {1, 2, 3, 4}
    poly.excluded = set()
    poly.association_revision = 1
    mm.polygons[100] = poly

    # PolygonAnalysisData
    ad = proj.polygon_analysis_data(poly)
    ad.associated_frame_ids = [1, 2, 3, 4]
    ad.transfer_dist_type = DistType.ONE_WAY_U2.value  # X yönünde tek yönlü

    return proj, poly, ad


# ============================================================================
# Test 1 — Build polygon frame loads (alan yükü)
# ============================================================================

def test_build_area_load_transfer():
    proj, poly, ad = _make_project()

    # Alan yükü: DEAD pattern, Z yönünde, 1.0 kN/m²
    ad.assigned_loads = [
        AreaUniformLoad(
            pattern_name="DEAD",
            direction=LoadDirection.GLOBAL_Z,
            value=1.0,
            coordinate_system="Global",
            source_name="test",
        )
    ]

    a2f = AreaToFrame(proj)
    batch = a2f.stage_area_loads(poly)

    assert batch.polygon_id == 100
    assert batch.frame_count > 0, "En az bir frame'e yük aktarılmalı"
    assert "DEAD" in batch.pattern_names
    assert batch.segment_count > 0

    print(f"Frame sayısı: {batch.frame_count}")
    print(f"Segment sayısı: {batch.segment_count}")
    print(f"Pattern'ler: {batch.pattern_names}")


# ============================================================================
# Test 2 — Tek yönlü (U2) transfer
# ============================================================================

def test_one_way_u2():
    proj, poly, ad = _make_project()
    ad.transfer_dist_type = DistType.ONE_WAY_U2.value  # X yönü
    ad.assigned_loads = [
        AreaUniformLoad(
            pattern_name="DEAD",
            direction=LoadDirection.GLOBAL_Z,
            value=1.0,
            coordinate_system="Global",
            source_name="test",
        )
    ]

    a2f = AreaToFrame(proj)
    batch = a2f.stage_area_loads(poly)

    # X yönünde taşıyıcı kirişler: F1 (alt), F3 (üst)
    # F2 ve F4 (dikey) taşıyıcı olmamalı
    frame_ids = set(batch.staged_loads.keys())
    assert 1 in frame_ids or 3 in frame_ids, "X yönü kirişleri yük almalı"
    print(f"Yük alan frame'ler: {sorted(frame_ids)}")


# ============================================================================
# Test 3 — İki yönlü (U1) transfer
# ============================================================================

def test_two_way_u1():
    proj, poly, ad = _make_project()
    ad.transfer_dist_type = DistType.TWO_WAY.value
    ad.assigned_loads = [
        AreaUniformLoad(
            pattern_name="DEAD",
            direction=LoadDirection.GLOBAL_Z,
            value=1.0,
            coordinate_system="Global",
            source_name="test",
        )
    ]

    a2f = AreaToFrame(proj)
    batch = a2f.stage_area_loads(poly)

    # Tüm kenar kirişleri yük almalı
    frame_ids = set(batch.staged_loads.keys())
    assert len(frame_ids) >= 2, "İki yönlü transferde birden fazla kiriş yük almalı"
    print(f"Yük alan frame'ler: {sorted(frame_ids)}")


# ============================================================================
# Test 4 — Toplam yük korunumu
# ============================================================================

def test_total_load_conservation():
    proj, poly, ad = _make_project()
    ad.transfer_dist_type = DistType.ONE_WAY_U2.value
    ad.assigned_loads = [
        AreaUniformLoad(
            pattern_name="DEAD",
            direction=LoadDirection.GLOBAL_Z,
            value=1.0,  # kN/m²
            coordinate_system="Global",
            source_name="test",
        )
    ]

    a2f = AreaToFrame(proj)
    batch = a2f.stage_area_loads(poly)

    # Toplam kuvvet = alan × basınç
    # Alan = 4m × 4m = 16 m²
    # Toplam kuvvet = 16 kN
    total_force = 0.0
    for fid, load_sets in batch.staged_loads.items():
        frame = proj.math_model.frames[fid]
        L = frame.get_length()  # mm
        for key, ls in load_sets.items():
            for seg in ls.segments:
                # seg: (x1, x2, q1, q2) — x relatif (0..1), q kN/mm
                seg_len = (seg[1] - seg[0]) * L  # mm
                q_avg = 0.5 * (seg[2] + seg[3])  # kN/mm
                total_force += q_avg * seg_len  # kN

    expected = 16.0  # kN
    ratio = total_force / expected
    print(f"Toplam kuvvet: {total_force:.4f} kN (beklenen: {expected} kN, oran: {ratio:.4f})")
    assert 0.95 <= ratio <= 1.05, f"Yük korunumu bozuk: {ratio}"


# ============================================================================
# Test 5 — Commit batch (merge)
# ============================================================================

def test_commit_batch():
    proj, poly, ad = _make_project()
    ad.assigned_loads = [
        AreaUniformLoad(
            pattern_name="DEAD",
            direction=LoadDirection.GLOBAL_Z,
            value=1.0,
            coordinate_system="Global",
            source_name="test",
        )
    ]

    a2f = AreaToFrame(proj)
    batch = a2f.stage_area_loads(poly)
    batch.mode = "replace"

    touched = a2f.commit_batch(batch)
    assert len(touched) > 0, "En az bir frame güncellenmeli"

    # Frame'lerin dist_load_sets'inde yük var mı?
    for fid in touched:
        frame = proj.math_model.frames[fid]
        assert len(frame.dist_load_sets) > 0, f"Frame {fid} yük seti boş"
    print(f"Güncellenen frame'ler: {touched}")


# ============================================================================
# Test 6 — Assoc draft işlemleri
# ============================================================================

def test_assoc_draft():
    proj, poly, ad = _make_project()
    a2f = AreaToFrame(proj)

    draft = a2f.new_draft(poly)
    assert draft.polygon_id == 100
    assert draft.associated == {1, 2, 3, 4}

    # Toggle off
    a2f.toggle(draft, 2, False)
    assert 2 not in draft.associated
    assert 2 in draft.excluded

    # Toggle on
    a2f.toggle(draft, 2, True)
    assert 2 in draft.associated
    assert 2 not in draft.excluded

    # Apply
    a2f.apply_assoc(poly, draft)
    assert poly.associated == {1, 2, 3, 4}
    assert ad.associated_frame_ids == [1, 2, 3, 4]


# ============================================================================
# Test 7 — Rüzgar zone → area load
# ============================================================================

def test_wind_zone_fields():
    proj, poly, ad = _make_project()

    # Sahte WindResult
    from domain.definition import WindResult

    wind_res = WindResult(
        direction=(1.0, 0.0, 0.0),
        q_p=1.0,   # kN/m²
        q_b=0.5,
        z_ref=10.0,
        e=5.0,
        zones_cpe10=[{"label": "D", "surface": "DÖŞEME_1", "cpe10": [0.8, 0.8]}],
        zones_cpe1=[],
        unit_system=proj.unit_system,
    )
    proj.loads.wind_results["X+"] = wind_res

    # Polygon'a zone_children_by_direction ekle
    poly.zone_children_by_direction = {
        "X+": [
            {
                "label": "D",
                "coords": [
                    (0.0, 0.0, 0.0),
                    (4000.0, 0.0, 0.0),
                    (4000.0, 4000.0, 0.0),
                    (0.0, 4000.0, 0.0),
                ],
                "cpe10": (0.8, 0.8),
            }
        ]
    }

    a2f = AreaToFrame(proj)
    zone_fields = a2f.build_wind_zone_fields(
        poly, "X+",
        cpe_kind="cpe10",
        cpi_pos=0.2,
        cpi_neg=-0.3,
    )
    assert len(zone_fields) > 0, "Zone field üretilmeli"

    # Pattern'ler oluşturulmalı
    for coords, load in zone_fields:
        assert load.pattern_name in proj.load_patterns
        print(f"  Pattern: {load.pattern_name} | value={load.value:.4f} kN/m²")


# ============================================================================
# Test 8 — Wind transfer
# ============================================================================

def test_stage_wind_direction():
    proj, poly, ad = _make_project()
    from domain.definition import WindResult

    wind_res = WindResult(
        direction=(1.0, 0.0, 0.0),
        q_p=1.0, q_b=0.5, z_ref=10.0, e=5.0,
        zones_cpe10=[], zones_cpe1=[],
        unit_system=proj.unit_system,
    )
    proj.loads.wind_results["X+"] = wind_res

    poly.zone_children_by_direction = {
        "X+": [
            {
                "label": "D",
                "coords": [
                    (0.0, 0.0, 0.0),
                    (4000.0, 0.0, 0.0),
                    (4000.0, 4000.0, 0.0),
                    (0.0, 4000.0, 0.0),
                ],
                "cpe10": (0.8, 0.8),
            }
        ]
    }

    a2f = AreaToFrame(proj)
    batch = a2f.stage_wind_direction(
        poly, "X+",
        cpe_kind="cpe10",
        cpi_pos=0.2,
        cpi_neg=-0.3,
    )
    assert batch.frame_count > 0
    assert any("WIND" in p for p in batch.pattern_names)
    print(f"Wind batch: {batch.source_label} | {batch.frame_count} frame")


# ============================================================================
# Test 9 — Grid settings
# ============================================================================

def test_grid_settings():
    proj, poly, ad = _make_project()
    a2f = AreaToFrame(proj)

    step, bins = a2f.get_grid_settings()
    assert step > 0
    assert bins >= 3
    print(f"Varsayılan grid: step={step:.1f} mm, bins={bins}")

    a2f.set_grid_settings(300.0, 15)
    step2, bins2 = a2f.get_grid_settings()
    print(f"Yeni grid: step={step2:.1f} mm, bins={bins2}")
    assert bins2 == 15


# ============================================================================
# Test 10 — Boş yük
# ============================================================================

def test_empty_loads():
    proj, poly, ad = _make_project()
    ad.assigned_loads = []

    a2f = AreaToFrame(proj)
    batch = a2f.stage_area_loads(poly)
    assert batch.frame_count == 0
    assert batch.segment_count == 0


# ============================================================================
# Runner
# ============================================================================

if __name__ == "__main__":
    import sys
    tests = [
        test_build_area_load_transfer,
        test_one_way_u2,
        test_two_way_u1,
        test_total_load_conservation,
        test_commit_batch,
        test_assoc_draft,
        test_wind_zone_fields,
        test_stage_wind_direction,
        test_grid_settings,
        test_empty_loads,
    ]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"✅ {t.__name__}")
        except Exception as e:
            print(f"❌ {t.__name__}: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
    print(f"\n{len(tests) - failed}/{len(tests)} test geçti")
    sys.exit(1 if failed else 0)