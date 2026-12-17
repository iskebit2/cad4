# data/snow_data.py
"""
Kar Yükü Verileri - TS EN 1991-1-3
birimler kN m2
"""

# Karakteristik kar yükü Sk değerleri çizelgesi
# [rakım, bölge1, bölge2, ..., bölge9]
SNOW_LOAD_TABLE = [
    [0,    0.75, 0.75, 0.75, 0.75, 0.75, 0.75, 0.75, 0.80, 0.85],
    [200,  0.75, 0.75, 0.75, 0.75, 0.75, 0.75, 0.75, 0.80, 0.85],
    [300,  0.75, 0.75, 0.75, 0.75, 0.75, 0.75, 0.75, 0.85, 0.90],
    [400,  0.75, 0.75, 0.75, 0.75, 0.75, 0.75, 0.80, 0.90, 0.95],
    [500,  0.75, 0.75, 0.75, 0.80, 0.80, 0.80, 0.85, 0.95, 1.00],
    [600,  0.75, 0.75, 0.80, 0.85, 0.85, 0.85, 0.90, 1.00, 1.10],
    [700,  0.75, 0.80, 0.85, 0.90, 0.90, 0.90, 0.95, 1.10, 1.20],
    [800,  0.80, 0.90, 0.95, 0.95, 0.95, 0.95, 1.10, 1.20, 1.30],
    [900,  0.80, 0.95, 1.05, 1.10, 1.10, 1.10, 1.25, 1.30, 1.40],
    [1000, 0.80, 1.05, 1.10, 1.20, 1.30, 1.35, 1.40, 1.50, 1.60],
]

# Yükseklik artış faktörleri (1000m üzeri)
ALTITUDE_FACTORS = {
    (1000, 1500): 1.10,  # 1000-1500m arası %10 artış
    (1500, float('inf')): 1.15  # 1500m üzeri %15 artış
}

# Kar bölgesi açıklamaları
SNOW_REGIONS = {
    1: "Bölge 1 - Düşük kar yükü",
    2: "Bölge 2 - Düşük kar yükü",
    3: "Bölge 3 - Orta kar yükü",
    4: "Bölge 4 - Orta kar yükü",
    5: "Bölge 5 - Orta kar yükü",
    6: "Bölge 6 - Yüksek kar yükü",
    7: "Bölge 7 - Yüksek kar yükü",
    8: "Bölge 8 - Çok yüksek kar yükü",
    9: "Bölge 9 - Çok yüksek kar yükü"
}