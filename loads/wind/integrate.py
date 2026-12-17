# loads/wind/integrate.py
"""
ZoneBundle → LoadManager köprüsü.
"""
import numpy as np

from domain.definition import WindResult, WindZone

from loads.wind.analyzer import ZoneBundle, analyze


def bundle_to_wind_zones(bundle: ZoneBundle, dkey: str = "X+") -> list:
    """ZoneBundle'daki zone'ları WindZone listesine çevirir."""

    if not bundle.results:
        return []

    result = bundle.results[0]
    wind_zones = []
    for surf in result.all_surfaces.values():
        for z in getattr(surf, "zones", []) or []:
            wind_zones.append(WindZone(
                label=z.label,
                surface=z.surface,
                table_type=z.table_type,
                table_type_dir=str(z.table_type_dir),
                pitch=float(z.pitch),
                coords=np.asarray(z.coords, dtype=float).tolist(),
                cpe10=tuple(float(v) for v in z.cpe10),
                cpe1=tuple(float(v) for v in z.cpe1),
            ))
    return wind_zones


def bundle_to_wind_result(bundle: ZoneBundle, dkey: str = "X+"):
    """ZoneBundle'dan WindResult üretir."""

    if not bundle.results:
        return None

    result = bundle.results[0]
    engine = result.engine

    zones_cpe10 = []
    zones_cpe1 = []
    for surf in result.all_surfaces.values():
        for z in getattr(surf, "zones", []) or []:
            zones_cpe10.append({
                "label": z.label,
                "surface": z.surface,
                "cpe10": list(z.cpe10),
            })
            zones_cpe1.append({
                "label": z.label,
                "surface": z.surface,
                "cpe1": list(z.cpe1),
            })

    return WindResult(
        direction=tuple(float(v) for v in result.w_dir),
        q_p=float(engine.q_p),
        q_b=float(engine.q_b),
        z_ref=float(engine.z_ref),
        e=float(engine.e) if engine.e else 0.0,
        zones_cpe10=zones_cpe10,
        zones_cpe1=zones_cpe1,
        unit_system=None,  # projeye göre doldurulur
    )


def run_wind_analysis(loads, points, polygons, w_dir=(1, 0, 0), **engine_kwargs):
    """
    Tek yön için analiz çalıştırır ve LoadManager'a yazar.

    Returns
    -------
    ZoneBundle
    """
    bundle = analyze(points, polygons, **engine_kwargs)
    dkey = _dir_key(w_dir)
    loads.wind_zones[dkey] = bundle_to_wind_zones(bundle, dkey)
    loads.wind_results[dkey] = bundle_to_wind_result(bundle, dkey)
    return bundle


def _dir_key(w_dir) -> str:
    """Rüzgar yönünü anahtara çevirir: (1,0,0) -> 'X+'."""
    w = np.asarray(w_dir, dtype=float)
    if abs(w[0]) > abs(w[1]):
        return "X+" if w[0] > 0 else "X-"
    return "Y+" if w[1] > 0 else "Y-"