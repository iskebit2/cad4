# tests/test_proj.py
from __future__ import annotations
import numpy as np

from app.cad_app import CadApp
import app.commands as cmd
from data.enums import DistType
from tools.area_to_frame import AreaToFrame
from tools.polygon_load_transfer import build_polygon_frame_loads


# --------------------------------------------------
# Mock'lar (gerekirse)
# --------------------------------------------------
class MockObject:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
    def __getattr__(self, name):
        return None


import numpy as np
from tools.sap_frame_load_export import s2k_frame_distributed_lines
from tools.wind_checks import check_wind


# --------------------------------------------------
# Ana akış
# --------------------------------------------------
app = CadApp()
p = r"D:\Program\cad4\examples\model1.cd4"
app.put_command(cmd.OpenProject(path=p))
app.tick(0.016)

proj = app.current_project
print("Project:", proj)

mm= proj.math_model
service = AreaToFrame(proj)



if not proj.math_model.polygons:
    raise RuntimeError("Polygon yok — test verisi eksik")
else:
    poly = next(iter(mm.polygons.values()))
    poly.dist_type = DistType.ONE_WAY_U1
    print(poly.element_type, poly.unique_id, poly.dist_type, "coords:",[p.coords for p in poly.points])
    adata= service.analysis_data(poly)
    
    # loads = build_polygon_frame_loads(mm, poly, analysis_data=adata, dist_type=poly.dist_type)
    # wind_loads= check_wind(service, poly, cpe_kind="cpe10")

    
    
    
    from tools.sap_frame_load_export import save_s2k_frame_loads

    area_batch = service.stage_area_loads(poly)
    wind_batch = check_wind(service, poly, cpe_kind="cpe10")

    combined_loads: dict[int, dict] = {}
    for src in (area_batch, wind_batch):
        if src is None:
            continue
        loads_dict = getattr(src, "staged_loads", src)
        for fid, fsets in loads_dict.items():
            combined_loads.setdefault(fid, {}).update(fsets)

    save_s2k_frame_loads(
        r"D:\Program\cad4\exports\roof_loads.s2k",
        combined_loads,
        name_of=lambda fid: proj.math_model.frames[fid].label or str(fid),
        length_of=lambda fid: proj.math_model.frames[fid].get_length(),
        load_patterns=proj.load_patterns,
        curr_units=getattr(proj.unit_system, "value", "N, mm, C"),
        simplify_rel=0.01,
    )