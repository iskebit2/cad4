# data/wind_data.py
"""
Rüzgar yükü sabitleri, CPE tabloları ve enum'lar.
TS EN 1991-1-4.
"""
from enum import Enum, auto
import numpy as np


# ============================================================================
# 1. SABİTLER & VERİ
# ============================================================================

ARAZI_KATEGORILERI = {
    "Kategori 0": {
        "Arazi kategorisi": "Açık deniz etkisine maruz deniz veya kıyı alanı",
        "z0": 0.003,
        "zmin": 1.0
    },
    "Kategori I": {
        "Arazi kategorisi": "Göl, düz ve açık arazi: Göller veya ihmal edilebilecek seviyede bitki örtüsü olan ve engebeli olmayan düz ve yatay alan",
        "z0": 0.01,
        "zmin": 1.0
    },
    "Kategori II": {
        "Arazi kategorisi": "Bitki örtüsü ve/veya binalarla kaplı arazi: Çayır gibi az seviyede bitki örtüsü olan ve aralarında en az engel yüksekliğinin 20 katı kadar mesafe bulunan engellere (ağaçlar, binalar) sahip alan",
        "z0": 0.05,
        "zmin": 2.0
    },
    "Kategori III": {
        "Arazi kategorisi": "Orman, sanayi veya kentsel bölge: Düzgün yayılı şekilde bir bitki örtüsüne veya binalara veya aralarında en az engel yüksekliğinin 20 katı kadar mesafe bulunan engellere sahip alan (kasabalar, yörekent, ormanlık alan gibi",
        "z0": 0.3,
        "zmin": 5.0
    },
    "Kategori IV": {
        "Arazi kategorisi": "Yoğun şehir merkezi: Yüzeyinin en az % 15’i, yükseklik ortalaması 15 m’yi aşan binalarla kaplı alan",
        "z0": 1.0,
        "zmin": 10.0
    }
}

WALL_CPE_TABLE = {
    0: {
        'cpe10': {
            5.0: {'A': -1.2, 'B': -0.8, 'C': -0.5, 'D': 0.8, 'E': -0.7},
            1.0: {'A': -1.2, 'B': -0.8, 'C': -0.5, 'D': 0.8, 'E': -0.5},
            0.25: {'A': -1.2, 'B': -0.8, 'C': -0.5, 'D': 0.7, 'E': -0.3}
        },
        'cpe1': {
            5.0: {'A': -1.4, 'B': -1.1, 'C': -0.5, 'D': 1.0, 'E': -0.7},
            1.0: {'A': -1.4, 'B': -1.1, 'C': -0.5, 'D': 1.0, 'E': -0.5},
            0.25: {'A': -1.4, 'B': -1.1, 'C': -0.5, 'D': 1.0, 'E': -0.3}
        }
    }
}

MONOPITCH_CPE_DATA = {
    0: {
        'cpe10': {
            5:  {'F': [-1.7, 0.0], 'G': [-1.2, 0.0], 'H': [-0.6, 0.0]},
            10: {'F': [-0.9, 0.2], 'G': [-0.8, 0.2], 'H': [-0.3, 0.2]},
            30: {'F': [-0.5, 0.7], 'G': [-0.5, 0.7], 'H': [-0.2, 0.4]},
            45: {'F': [0.0, 0.7],  'G': [0.0, 0.7],  'H': [0.0, 0.6]},
            60: {'F': [0.0, 0.7],  'G': [0.0, 0.7],  'H': [0.0, 0.7]},
            75: {'F': [0.0, 0.8],  'G': [0.0, 0.8],  'H': [0.0, 0.8]}
        },
        'cpe1': {
            5:  {'F': [-2.5, 0.0], 'G': [-2.0, 0.0], 'H': [-1.2, 0.0]},
            10: {'F': [-2.0, 0.2], 'G': [-1.5, 0.2], 'H': [-0.3, 0.2]},
            30: {'F': [-1.5, 0.7], 'G': [-1.5, 0.7], 'H': [-0.2, 0.4]},
            45: {'F': [0.0, 0.7],  'G': [0.0, 0.7],  'H': [0.0, 0.6]},
            60: {'F': [0.0, 0.7],  'G': [0.0, 0.7],  'H': [0.0, 0.7]},
            75: {'F': [0.0, 0.8],  'G': [0.0, 0.8],  'H': [0.0, 0.8]}
        }
    },
    180: {
        'cpe10': {
            5:  {'F': [-2.3, 0.0], 'G': [-1.3, 0.0], 'H': [-0.8, 0.0]},
            10: {'F': [-2.5, 0.0], 'G': [-1.3, 0.0], 'H': [-0.9, 0.0]},
            30: {'F': [-1.1, 0.0], 'G': [-0.8, 0.0], 'H': [-0.8, 0.0]},
            45: {'F': [-0.6, 0.0], 'G': [-0.5, 0.0], 'H': [-0.7, 0.0]},
            60: {'F': [-0.5, 0.0], 'G': [-0.5, 0.0], 'H': [-0.5, 0.0]},
            75: {'F': [-0.5, 0.0], 'G': [-0.5, 0.0], 'H': [-0.5, 0.0]}
        },
        'cpe1': {
            5:  {'F': [-2.5, 0.0], 'G': [-2.0, 0.0], 'H': [-1.2, 0.0]},
            10: {'F': [-2.8, 0.0], 'G': [-2.0, 0.0], 'H': [-1.2, 0.0]},
            30: {'F': [-2.3, 0.0], 'G': [-1.5, 0.0], 'H': [-0.8, 0.0]},
            45: {'F': [-1.3, 0.0], 'G': [-0.5, 0.0], 'H': [-0.7, 0.0]},
            60: {'F': [-1.0, 0.0], 'G': [-0.5, 0.0], 'H': [-0.5, 0.0]},
            75: {'F': [-1.0, 0.0], 'G': [-0.5, 0.0], 'H': [-0.5, 0.0]}
        }
    },
    90: {
        'cpe10': {
            5:  {'Fu': [-2.1, 0.0], 'Fl': [-2.1, 0.0], 'G': [-1.8, 0.0], 'H': [-0.6, 0.0], 'I': [-0.5, 0.0]},
            15: {'Fu': [-2.4, 0.0], 'Fl': [-1.6, 0.0], 'G': [-1.9, 0.0], 'H': [-0.8, 0.0], 'I': [-0.7, 0.0]},
            30: {'Fu': [-2.1, 0.0], 'Fl': [-1.3, 0.0], 'G': [-1.5, 0.0], 'H': [-1.0, 0.0], 'I': [-0.8, 0.0]},
            45: {'Fu': [-1.5, 0.0], 'Fl': [-1.3, 0.0], 'G': [-1.4, 0.0], 'H': [-1.0, 0.0], 'I': [-0.9, 0.0]},
            60: {'Fu': [-1.2, 0.0], 'Fl': [-1.2, 0.0], 'G': [-1.2, 0.0], 'H': [-1.0, 0.0], 'I': [-0.7, 0.0]},
            75: {'Fu': [-1.2, 0.0], 'Fl': [-1.2, 0.0], 'G': [-1.2, 0.0], 'H': [-1.0, 0.0], 'I': [-0.5, 0.0]}
        },
        'cpe1': {
            5:  {'Fu': [-2.6, 0.0], 'Fl': [-2.1, 0.0], 'G': [-2.0, 0.0], 'H': [-1.2, 0.0], 'I': [-0.5, 0.0]},
            15: {'Fu': [-2.9, 0.0], 'Fl': [-1.6, 0.0], 'G': [-2.5, 0.0], 'H': [-1.2, 0.0], 'I': [-1.2, 0.0]},
            30: {'Fu': [-2.9, 0.0], 'Fl': [-1.3, 0.0], 'G': [-2.0, 0.0], 'H': [-1.3, 0.0], 'I': [-1.2, 0.0]},
            45: {'Fu': [-2.4, 0.0], 'Fl': [-1.3, 0.0], 'G': [-2.0, 0.0], 'H': [-1.3, 0.0], 'I': [-1.2, 0.0]},
            60: {'Fu': [-2.0, 0.0], 'Fl': [-1.2, 0.0], 'G': [-2.0, 0.0], 'H': [-1.3, 0.0], 'I': [-1.2, 0.0]},
            75: {'Fu': [-2.0, 0.0], 'Fl': [-1.2, 0.0], 'G': [-2.0, 0.0], 'H': [-1.3, 0.0], 'I': [-0.5, 0.0]}
        }
    }
}

DUOPITCH_CPE_DATA = {
    0: {
        'cpe10': {
            -45: {'F': [-0.6, 0], 'G': [-0.6, 0], 'H': [-0.8, 0], 'I': [-0.7, 0], 'J': [-1.0, 0]},
            -30: {'F': [-1.1, 0], 'G': [-0.8, 0], 'H': [-0.8, 0], 'I': [-0.6, 0], 'J': [-0.8, 0]},
            -15: {'F': [-2.5, 0], 'G': [-1.3, 0], 'H': [-0.9, 0], 'I': [-0.5, 0], 'J': [-0.7, 0]},
            -5: {'F': [-2.3, 0], 'G': [-1.2, 0], 'H': [-0.8, 0], 'I': [-0.6, 0.2], 'J': [-0.6, 0.2]},
            5: {'F': [-1.7, 0.0], 'G': [-1.2, 0.0], 'H': [-0.6, 0.0], 'I': [-0.6, 0], 'J': [-0.6, 0.2]},
            15: {'F': [-0.9, 0.2], 'G': [-0.8, 0.2], 'H': [-0.3, 0.2], 'I': [-0.4, 0.0], 'J': [-1.0, 0.0]},
            30: {'F': [-0.5, 0.7], 'G': [-0.5, 0.7], 'H': [-0.2, 0.4], 'I': [-0.4, 0.0], 'J': [-0.5, 0.0]},
            45: {'F': [-0.0, 0.7], 'G': [-0.0, 0.7], 'H': [-0.0, 0.6], 'I': [-0.2, 0.0], 'J': [-0.3, 0.0]},
            60: {'F': [0, 0.7], 'G': [0, 0.7], 'H': [0, 0.7], 'I': [-0.2, 0], 'J': [-0.3, 0]},
            75: {'F': [0, 0.8], 'G': [0, 0.8], 'H': [0, 0.8], 'I': [-0.2, 0], 'J': [-0.3, 0]}
        },
        'cpe1': {
            -45: {'F': [-0.6, 0], 'G': [-0.6, 0], 'H': [-0.8, 0], 'I': [-0.7, 0], 'J': [-1.5, 0]},
            -30: {'F': [-2.0, 0], 'G': [-1.5, 0], 'H': [-0.8, 0], 'I': [-0.6, 0], 'J': [-1.4, 0]},
            -15: {'F': [-2.8, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-0.5, 0], 'J': [-1.2, 0]},
            -5: {'F': [-2.5, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-0.6, 0.2], 'J': [-0.6, 0.2]},
            5: {'F': [-2.5, 0.0], 'G': [-2.0, 0.0], 'H': [-1.2, 0.0], 'I': [-0.6, 0], 'J': [-0.6, 0.2]},
            15: {'F': [-2.0, 0.2], 'G': [-1.5, 0.2], 'H': [-0.3, 0.2], 'I': [-0.4, 0.0], 'J': [-1.5, 0.0]},
            30: {'F': [-1.5, 0.7], 'G': [-1.5, 0.7], 'H': [-0.2, 0.4], 'I': [-0.4, 0.0], 'J': [-0.5, 0.0]},
            45: {'F': [0, 0.7], 'G': [0, 0.7], 'H': [0, 0.6], 'I': [-0.2, 0.0], 'J': [-0.3, 0.0]},
            60: {'F': [0, 0.7], 'G': [0, 0.7], 'H': [0, 0.7], 'I': [-0.2, 0], 'J': [-0.3, 0]},
            75: {'F': [0, 0.8], 'G': [0, 0.8], 'H': [0, 0.8], 'I': [-0.2, 0], 'J': [-0.3, 0]}
        }
    },
    90: {
        'cpe10': {
            -45: {'F': [-1.4, 0], 'G': [-1.2, 0], 'H': [-1.0, 0], 'I': [-0.9, 0]},
            -30: {'F': [-1.5, 0], 'G': [-1.2, 0], 'H': [-1.0, 0], 'I': [-0.9, 0]},
            -15: {'F': [-1.9, 0], 'G': [-1.2, 0], 'H': [-0.8, 0], 'I': [-0.8, 0]},
            -5: {'F': [-1.8, 0], 'G': [-1.2, 0], 'H': [-0.7, 0], 'I': [-0.6, 0]},
            5: {'F': [-1.6, 0], 'G': [-1.3, 0], 'H': [-0.7, 0], 'I': [-0.6, 0]},
            15: {'F': [-1.3, 0], 'G': [-1.3, 0], 'H': [-0.6, 0], 'I': [-0.5, 0]},
            30: {'F': [-1.1, 0], 'G': [-1.4, 0], 'H': [-0.8, 0], 'I': [-0.5, 0]},
            45: {'F': [-1.1, 0], 'G': [-1.4, 0], 'H': [-0.9, 0], 'I': [-0.5, 0]},
            60: {'F': [-1.1, 0], 'G': [-1.2, 0], 'H': [-0.8, 0], 'I': [-0.5, 0]},
            75: {'F': [-1.1, 0], 'G': [-1.2, 0], 'H': [-0.8, 0], 'I': [-0.5, 0]}
        },
        'cpe1': {
            -45: {'F': [-2.0, 0], 'G': [-2.0, 0], 'H': [-1.3, 0], 'I': [-1.2, 0]},
            -30: {'F': [-2.1, 0], 'G': [-2.0, 0], 'H': [-1.3, 0], 'I': [-1.2, 0]},
            -15: {'F': [-2.5, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-1.2, 0]},
            -5: {'F': [-2.5, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-1.2, 0]},
            5: {'F': [-2.2, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-0.6, 0]},
            15: {'F': [-2.0, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-0.5, 0]},
            30: {'F': [-1.5, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-0.5, 0]},
            45: {'F': [-1.5, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-0.5, 0]},
            60: {'F': [-1.5, 0], 'G': [-2.0, 0], 'H': [-1.0, 0], 'I': [-0.5, 0]},
            75: {'F': [-1.5, 0], 'G': [-2.0, 0], 'H': [-1.0, 0], 'I': [-0.5, 0]}
        }
    }
}

HIPPED_CPE_DATA = {
    0: {
        'cpe10': {
            5: {'F': [-1.7, 0], 'G': [-1.2, 0], 'H': [-0.6, 0], 'I': [-0.3, 0], 'J': [-0.6, 0], 'K': [-0.6, 0], 'L': [-1.2, 0], 'M': [-0.6, 0], 'N': [-0.4, 0]},
            15: {'F': [-0.9, 0.2], 'G': [-0.8, 0.2], 'H': [-0.3, 0.2], 'I': [-0.5, 0], 'J': [-1.0, 0], 'K': [-1.2, 0], 'L': [-1.4, 0], 'M': [-0.6, 0], 'N': [-0.3, 0]},
            30: {'F': [-0.5, 0.5], 'G': [-0.5, 0.7], 'H': [-0.2, 0.4], 'I': [-0.4, 0], 'J': [-0.7, 0], 'K': [-0.5, 0], 'L': [-1.4, 0], 'M': [-0.8, 0], 'N': [-0.2, 0]},
            45: {'F': [0, 0.7], 'G': [0, 0.7], 'H': [0, 0.6], 'I': [-0.3, 0], 'J': [-0.6, 0], 'K': [-0.3, 0], 'L': [-1.3, 0], 'M': [-0.8, 0], 'N': [-0.2, 0]},
            60: {'F': [0, 0.7], 'G': [0, 0.7], 'H': [0, 0.7], 'I': [-0.3, 0], 'J': [-0.6, 0], 'K': [-0.3, 0], 'L': [-1.2, 0], 'M': [-0.4, 0], 'N': [-0.2, 0]},
            75: {'F': [0, 0.8], 'G': [0, 0.8], 'H': [0, 0.8], 'I': [-0.3, 0], 'J': [-0.6, 0], 'K': [-0.3, 0], 'L': [-1.2, 0], 'M': [-0.4, 0], 'N': [-0.2, 0]}
        },
        'cpe1': {
            5: {'F': [-2.5, 0], 'G': [-2.0, 0], 'H': [-1.2, 0], 'I': [-0.3, 0], 'J': [-0.6, 0], 'K': [-0.6, 0], 'L': [-2.0, 0], 'M': [-1.2, 0], 'N': [-0.4, 0]},
            15: {'F': [-2.0, 0.2], 'G': [-1.5, 0.2], 'H': [-0.3, 0.2], 'I': [-0.5, 0], 'J': [-1.5, 0], 'K': [-2.0, 0], 'L': [-2.0, 0], 'M': [-1.2, 0], 'N': [-0.3, 0]},
            30: {'F': [-1.5, 0.5], 'G': [-1.5, 0.7], 'H': [-0.2, 0.4], 'I': [-0.4, 0], 'J': [-1.2, 0], 'K': [-0.5, 0], 'L': [-2.0, 0], 'M': [-1.2, 0], 'N': [-0.2, 0]},
            45: {'F': [0, 0.7], 'G': [0, 0.7], 'H': [0, 0.6], 'I': [-0.3, 0], 'J': [-0.6, 0], 'K': [-0.3, 0], 'L': [-2.0, 0], 'M': [-1.2, 0], 'N': [-0.2, 0]},
            60: {'F': [0, 0.7], 'G': [0, 0.7], 'H': [0, 0.7], 'I': [-0.3, 0], 'J': [-0.6, 0], 'K': [-0.3, 0], 'L': [-2.0, 0], 'M': [-0.4, 0], 'N': [-0.2, 0]},
            75: {'F': [0, 0.8], 'G': [0, 0.8], 'H': [0, 0.8], 'I': [-0.3, 0], 'J': [-0.6, 0], 'K': [-0.3, 0], 'L': [-2.0, 0], 'M': [-0.4, 0], 'N': [-0.2, 0]}
        }
    }
}

CPE_DATA = {
    "WALL": WALL_CPE_TABLE,
    "MONOPITCH": MONOPITCH_CPE_DATA,
    "DUOPITCH": DUOPITCH_CPE_DATA,
    "HIPPED": HIPPED_CPE_DATA,
}

# ============================================================================
# SABİTLER
# ============================================================================

CPI_POSITIVE = 0.2
CPI_NEGATIVE = -0.3
# kg/m³ birim
RHO = 1.25
#
K_I = 1.0
C0 = 1.0
TOL = 1e-8
EPS = 1.0e-9

# ============================================================================
# ENUM'LAR
# ============================================================================

class SurfaceType(Enum):
    WALL = "WALL"
    ROOF = "ROOF"
    nodata = ""


class WindRelation(Enum):
    WINDWARD = "WINDWARD"
    LEEWARD = "LEEWARD"
    PARALLEL = "PARALLEL"
    nodata = ""


class ZoneKind(Enum):
    ORDINARY = auto()
    WEAK = auto()
    TURBULENCE = auto()
    TURBULENCE_CORNER_HIGH = auto()
    TURBULENCE_CORNER_LOW = auto()
    TURBULENCE_REMAIN = auto()
    TURBULENCE_STRA = auto()
    TURBULENCE_SLOP = auto()


# ============================================================================
# ZONE LABEL TABLOSU
# ============================================================================

ZONE_LABELS = {
    # WALL
    ("WALL", "WINDWARD", ZoneKind.ORDINARY): "D",
    ("WALL", "LEEWARD",  ZoneKind.ORDINARY): "E",
    ("WALL", "PARALLEL", ZoneKind.TURBULENCE): "A",
    ("WALL", "PARALLEL", ZoneKind.ORDINARY): "B",
    ("WALL", "PARALLEL", ZoneKind.WEAK): "C",
    # MONOPITCH
    ("MONOPITCH", "WINDWARD", ZoneKind.TURBULENCE_CORNER_HIGH): "F",
    ("MONOPITCH", "WINDWARD", ZoneKind.TURBULENCE_CORNER_LOW):  "F",
    ("MONOPITCH", "WINDWARD", ZoneKind.TURBULENCE_REMAIN):       "G",
    ("MONOPITCH", "WINDWARD", ZoneKind.TURBULENCE_SLOP):        "G",
    ("MONOPITCH", "WINDWARD", ZoneKind.ORDINARY):               "H",
    ("MONOPITCH", "LEEWARD", ZoneKind.TURBULENCE_CORNER_HIGH): "F",
    ("MONOPITCH", "LEEWARD", ZoneKind.TURBULENCE_CORNER_LOW):  "F",
    ("MONOPITCH", "LEEWARD", ZoneKind.TURBULENCE_REMAIN):       "G",
    ("MONOPITCH", "LEEWARD", ZoneKind.ORDINARY):               "H",
    ("MONOPITCH", "PARALLEL", ZoneKind.TURBULENCE_CORNER_HIGH): "Fu",
    ("MONOPITCH", "PARALLEL", ZoneKind.TURBULENCE_CORNER_LOW):  "Fl",
    ("MONOPITCH", "PARALLEL", ZoneKind.TURBULENCE_REMAIN):      "G",
    ("MONOPITCH", "PARALLEL", ZoneKind.ORDINARY):               "H",
    ("MONOPITCH", "PARALLEL", ZoneKind.WEAK):                   "I",
    # DUOPITCH
    ("DUOPITCH", "WINDWARD", ZoneKind.TURBULENCE_CORNER_HIGH): "F",
    ("DUOPITCH", "WINDWARD", ZoneKind.TURBULENCE_CORNER_LOW):  "F",
    ("DUOPITCH", "WINDWARD", ZoneKind.TURBULENCE_REMAIN):      "G",
    ("DUOPITCH", "WINDWARD", ZoneKind.TURBULENCE_SLOP):       "G",
    ("DUOPITCH", "WINDWARD", ZoneKind.ORDINARY):               "H",
    ("DUOPITCH", "LEEWARD", ZoneKind.TURBULENCE_STRA): "J",
    ("DUOPITCH", "LEEWARD", ZoneKind.TURBULENCE_SLOP): "J",
    ("DUOPITCH", "LEEWARD", ZoneKind.ORDINARY):         "I",
    ("DUOPITCH", "PARALLEL", ZoneKind.TURBULENCE_CORNER_HIGH): "G",
    ("DUOPITCH", "PARALLEL", ZoneKind.TURBULENCE_CORNER_LOW):  "F",
    ("DUOPITCH", "PARALLEL", ZoneKind.TURBULENCE_REMAIN):      "G",
    ("DUOPITCH", "PARALLEL", ZoneKind.ORDINARY):               "H",
    ("DUOPITCH", "PARALLEL", ZoneKind.WEAK):                   "I",
    # HIPPED
    ("HIPPED", "WINDWARD", ZoneKind.TURBULENCE_CORNER_HIGH): "F",
    ("HIPPED", "WINDWARD", ZoneKind.TURBULENCE_CORNER_LOW):  "F",
    ("HIPPED", "WINDWARD", ZoneKind.TURBULENCE_REMAIN):      "G",
    ("HIPPED", "WINDWARD", ZoneKind.TURBULENCE_SLOP):        "G",
    ("HIPPED", "WINDWARD", ZoneKind.ORDINARY):               "H",
    ("HIPPED", "LEEWARD", ZoneKind.TURBULENCE_STRA): "K",
    ("HIPPED", "LEEWARD", ZoneKind.TURBULENCE_SLOP): "J",
    ("HIPPED", "LEEWARD", ZoneKind.ORDINARY):         "I",
    ("HIPPED", "PARALLEL", ZoneKind.TURBULENCE_SLOP): "L",
    ("HIPPED", "PARALLEL", ZoneKind.ORDINARY):        "M",
    ("HIPPED", "PARALLEL", ZoneKind.WEAK):            "N",
}

TABLE_ANGLE = {
    "MONOPITCH": {"WINDWARD": 0, "LEEWARD": 180, "PARALLEL": 90},
    "DUOPITCH":  {"WINDWARD": 0, "LEEWARD": 0,   "PARALLEL": 90},
    "HIPPED":    {"WINDWARD": 0, "LEEWARD": 0,   "PARALLEL": 0},
    "WALL":      {"WINDWARD": 0, "LEEWARD": 0,   "PARALLEL": 0},
}


def zone_label(table_type: str, wind_relation: str, kind: ZoneKind) -> str:
    """Zone'un geometrik anlamından CPE tablo etiketini üretir."""
    return ZONE_LABELS.get((table_type, wind_relation, kind), "UNDEFINED")
