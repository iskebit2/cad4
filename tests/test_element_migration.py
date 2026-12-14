# test_element_migration.py
import pickle
from domain.element import (
    Point, Line, Polygon, Solid,
    Node, Frame, Link, Area, SolidElement,
    _ensure_structural_node,
)
from domain import definition as D


def run_element_verification() -> None:
    print("1. Point & Node (0B) Testi...")
    p1 = Point(0.0, 0.0, 0.0, label="P1")
    p2 = Point(5000.0, 0.0, 0.0, label="P2")
    p3 = Point(5000.0, 4000.0, 0.0, label="P3")
    p4 = Point(0.0, 4000.0, 0.0, label="P4")

    assert not p1.is_structural
    n1 = _ensure_structural_node(p1)
    n2 = _ensure_structural_node(p2)
    assert p1.is_structural and p1.structural_node is n1
    assert _ensure_structural_node(p1) is n1  # Çift Node oluşmamalı

    print("2. Line & Frame / Link (1B) Testi...")
    ln1 = Line(p1=p1, p2=p2, label="L1")
    assert not ln1.is_structural
    fr1 = Frame(line=ln1, rotation_deg=90.0, label="B1")
    assert ln1.is_structural and ln1.structural_elem is fr1
    assert fr1.node_i is n1 and fr1.node_j is n2
    assert fr1.get_length() == 5000.0

    # Node üzerinden Frame oluşturulduğunda otomatik Line üretimi
    n3 = _ensure_structural_node(p3)
    fr2 = Frame(node_i=n2, node_j=n3, label="B2")
    assert fr2.line is not None and fr2.line.structural_elem is fr2

    # Link testi
    ln_link = Line(p1=p3, p2=p4, label="L_LINK")
    lnk = Link(line=ln_link, propname="DAMP1")
    assert ln_link.structural_elem is lnk and lnk.node_i is n3

    print("3. Polygon & Area (2B) Testi...")
    poly = Polygon(points=[p1, p2, p3, p4], label="SLAB1")
    sec = D.AreaSection(name="SLAB150", thickness=150.0)
    area = Area(polygon=poly, area_section=sec, label="A1")
    assert poly.is_structural and poly.structural_elem is area
    assert len(area.nodes) == 4
    assert area.nodes[0] is n1 and area.nodes[3] is p4.structural_node
    assert area.thickness == 150.0

    print("4. Dirty Yayılımı (Koordinat Değişikliği) Testi...")
    for obj in (p1, n1, ln1, fr1, poly, area):
        obj.needs_update = False

    # Node üzerinden koordinat değişince Point, Line, Frame, Polygon, Area kirlenmeli
    n1.z = 3000.0
    assert p1.z == 3000.0
    assert p1.needs_update is True
    assert n1.needs_update is True
    assert ln1.needs_update is True
    assert fr1.needs_update is True
    assert poly.needs_update is True
    assert area.needs_update is True

    print("5. Solid & SolidElement (3B) Testi...")
    solid = Solid(points=[p1, p2, p3, p4], faces=[(0, 1, 2, 3)], label="S1")
    se = SolidElement(solid=solid, solid_prop="CONC_SOLID")
    assert solid.is_structural and solid.structural_elem is se
    assert len(se.nodes) == 4

    print("6. Pickle (WeakSet & Referans Bütünlüğü) Testi...")
    bundle = {
        "points": [p1, p2, p3, p4],
        "nodes": [n1, n2, n3, p4.structural_node],
        "lines": [ln1, fr2.line, ln_link],
        "frames": [fr1, fr2],
        "links": [lnk],
        "polygons": [poly],
        "areas": [area],
        "solids": [solid],
        "solid_elems": [se],
    }
    raw = pickle.dumps(bundle)
    restored = pickle.loads(raw)

    rp1 = restored["points"][0]
    rn1 = restored["nodes"][0]
    rln1 = restored["lines"][0]
    rfr1 = restored["frames"][0]
    assert rp1.structural_node is rn1
    assert rn1.point is rp1
    assert rln1.p1 is rp1
    # Pickle sonrası WeakSet yeniden bağlanmazsa Point hareketi Line'ı kirletmez:
    rln1._bind_points()
    rln1.needs_update = False
    rfr1.needs_update = False
    rn1.x = 125.0
    assert rp1.x == 125.0
    assert rln1.needs_update is True
    assert rfr1.needs_update is True

    print("TÜM ELEMENT TESTLERİ BAŞARIYLA GEÇTİ!")


if __name__ == "__main__":
    run_element_verification()