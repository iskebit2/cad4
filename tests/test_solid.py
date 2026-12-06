# tests/test_solid.py
import numpy as np
from domain.element import Point, Polygon, Solid, Node, SolidElement
from domain.definition import Material, Restraint
from app.analysis.solid_h8 import hexa8_stiffness_3d, hexa8_gauss_stresses

# 1) Yığma duvar malzemesi (N, mm, ton)
masonry = Material(name="YigmaDuvar", E1=3000.0, nu12=0.20, density=1.9e-9)

# 2) Alt (z=0) ve üst (z=2000) köşe noktaları (saat yönünün tersi!)
pts = [
    Point(0.0,    0.0,   0.0),   # 0
    Point(1000.0, 0.0,   0.0),   # 1
    Point(1000.0, 400.0, 0.0),   # 2
    Point(0.0,    400.0, 0.0),   # 3
    Point(0.0,    0.0,   2000.0),# 4
    Point(1000.0, 0.0,   2000.0),# 5
    Point(1000.0, 400.0, 2000.0),# 6
    Point(0.0,    400.0, 2000.0),# 7
]

# 3) Stok Solid + Yapısal SolidElement
sld = Solid(points=pts, label="DuvarBlok1")
nodes = [Node(point=p, label=f"N{i}") for i, p in enumerate(pts)]
for i in range(4):
    nodes[i].restraint = Restraint(ux=True, uy=True, uz=True)

selem = SolidElement(solid=sld, nodes=nodes, material=masonry, label="SE1")

# 4) Hızlı birim test: Tepe düğümlerine toplam 40 kN yatay (Y yönü) yük
coords = np.array([n.coords for n in nodes], dtype=float)
Ke = hexa8_stiffness_3d(coords, E=masonry.E1, nu=masonry.nu12)

F = np.zeros(24)
for top_idx in (4, 5, 6, 7):
    F[top_idx * 3 + 1] = 10_000.0  # 10 kN / düğüm -> toplam 40 kN

free = list(range(12, 24))
u = np.zeros(24)
u[free] = np.linalg.solve(Ke[np.ix_(free, free)], F[free])

res = hexa8_gauss_stresses(coords, u, E=masonry.E1, nu=masonry.nu12)
print("Tepe Y deplasmanı (mm):", u[4 * 3 + 1])
print("Merkez gerilmeler [sxx, syy, szz, txy, tyz, tzx] (MPa):", np.round(res["centroid_stress"], 4))
print("Gauss noktaları max çekme sigma_1 (MPa):", np.round(res["principal"][:, 0], 4))
print("Gauss noktaları max basınç sigma_3 (MPa):", np.round(res["principal"][:, 2], 4))