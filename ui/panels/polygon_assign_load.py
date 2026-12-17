# ui/panels/polygon_assign_load.py
from __future__ import annotations

from types import SimpleNamespace

import app.commands as cmd
from app.commands.base import BulkPlan
from data.enums import DistType, LoadDirection
from domain.definition import AreaUniformLoad, AreaUniformToFrameLoad
from ui.base.panel_base import PanelBase
from ui.panels.polygon_frame_transfer import _resolve_poly_and_area

POLY_LOAD_TYPES = ["Uniform (Polygon -> Frame)"]
AREA_LOAD_TYPES = ["Uniform", "ToFrame", "Surface", "Wind", "Gravity", "Temp"]
DIRECTIONS = ["GRAVITY", "GLOBAL_X", "GLOBAL_Y", "GLOBAL_Z", "LOCAL_1", "LOCAL_2", "LOCAL_3"]

_LOAD_ATTR = {
    "Uniform": "uniform_loads",
    "ToFrame": "uniform_to_frame_loads",
    "Surface": "surface_pressures",
    "Wind": "wind_pressures",
    "Gravity": "gravity_loads",
    "Temp": "temp_loads",
}


def _normalize_target_list(target) -> list:
    if target is None:
        return []
    if isinstance(target, (list, tuple, set)):
        return list(target)
    return [target]


class PolygonAssignLoadPanel(PanelBase):
    panel_name = "polygon_assign_load"
    title = "Polygon / Area Assign Load"
    context = ()
    desc = "Polygon veya Area üzerine alan yükü atar."
    width = 480
    height = 760

    def __init__(self, app=None, polygon_id: int = 0, area_id: int = 0, target=None, **kw):
        super().__init__(app=app, **kw)
        self.polygon_id = int(polygon_id or 0)
        self.area_id = int(area_id or 0)
        self.target = _normalize_target_list(target)
        self._pattern = ""
        self._load_type = "Uniform"
        self._direction = "GRAVITY"
        self._value = 1.0
        self._zone_dir = ""

    def open(self, polygon_id: int = 0, area_id: int = 0, target=None, **kw) -> None:
        self.polygon_id = int(polygon_id or 0)
        self.area_id = int(area_id or 0)
        self.target = _normalize_target_list(target)
        super().open(**kw)

    def _patterns(self) -> list[str]:
        project = self._resolve_project()
        pats = getattr(project, "load_patterns", None) or []
        if isinstance(pats, dict):
            pats = list(pats.values())
        return [getattr(p, "name", str(p)) for p in pats]

    def draw_content(self) -> None:
        project = self._resolve_project()
        if project is None:
            self._text("Aktif proje bulunamadı.")
            return

        poly, area = _resolve_poly_and_area(
            self.target, self.polygon_id, self.area_id, project
        )
        if poly is None and area is None:
            self._text("Polygon veya Area bulunamadı.")
            return

        if poly is not None and not self.polygon_id:
            self.polygon_id = int(getattr(poly, "unique_id", 0))
        if area is not None and not self.area_id:
            self.area_id = int(getattr(area, "unique_id", 0))

        has_area = area is not None
        target_label = (
            f"Area #{area.unique_id}" if has_area else f"Polygon #{poly.unique_id} (Yük Aktarım Alanı)"
        )
        self._info("Hedef", target_label)

        self.section_label("Yük Atama")
        patterns = self._patterns()
        if not patterns:
            self.status_line("Load pattern tanımlı değil.", "warn")
        if patterns and self._pattern not in patterns:
            self._pattern = patterns[0]

        load_types = AREA_LOAD_TYPES if has_area else POLY_LOAD_TYPES
        if self._load_type not in load_types:
            self._load_type = load_types[0]

        self._combo("Pattern", patterns, self._pattern,
                    on_change=lambda v: setattr(self, "_pattern", v))
        self._combo("Yük Tipi", load_types, self._load_type,
                    on_change=lambda v: setattr(self, "_load_type", v))
        self._combo("Yön", DIRECTIONS, self._direction,
                    on_change=lambda v: setattr(self, "_direction", v))
        self._float("Değer", self._value, step=0.1, fmt="%.3f",
                    on_change=lambda v: setattr(self, "_value", float(v)))

        if has_area and self._load_type == "Wind":
            zones = getattr(area, "zone_children_by_direction", None) or {}
            dirs = [""] + [d for d, items in zones.items() if items]
            self._combo("Zone Yönü", dirs, self._zone_dir,
                        on_change=lambda v: setattr(self, "_zone_dir", v))

        self._button_row([
            ("＋ Ata", lambda: self._on_assign(project, poly, area)),
            ("☰ Yönetim", self._open_manager),
        ])

        self._header("Mevcut Yükler")
        if has_area:
            rows = self._existing_area_rows(area)
            if rows:
                self._table(
                    columns=["Pattern", "Tip", "Yön", "Değer", "#", "Sil"],
                    rows=rows,
                    on_cell_click=lambda r, c: self._on_delete_area_click(area, r, c),
                    height=220.0,
                    action_col=5,
                )
            else:
                self._text("Atanmış yük yok.")
        else:
            ad = project.polygon_analysis_data(poly)
            rows = [
                [
                    ul.pattern_name,
                    "Polygon Uniform",
                    getattr(ul.direction, "name", str(ul.direction)),
                    f"{ul.value:.3f}",
                    str(idx),
                    "✕",
                ]
                for idx, ul in enumerate(ad.assigned_loads)
            ]
            if rows:
                self._table(
                    columns=["Pattern", "Tip", "Yön", "Değer", "#", "Sil"],
                    rows=rows,
                    on_cell_click=lambda r, c: self._on_delete_poly_click(poly, r, c),
                    height=220.0,
                    action_col=5,
                )
            else:
                self._text("Poligona atanmış alan yükü yok.")

    def _existing_area_rows(self, area) -> list[list]:
        rows = []
        for i, ul in enumerate(getattr(area, "uniform_loads", None) or []):
            rows.append([
                getattr(ul, "pattern_name", "-"),
                "Uniform",
                getattr(getattr(ul, "direction", None), "name", "-"),
                f"{getattr(ul, 'value', 0.0):.3f}",
                str(i),
                "✕",
            ])
        for i, ufl in enumerate(getattr(area, "uniform_to_frame_loads", None) or []):
            rows.append([
                getattr(ufl, "pattern_name", "-"),
                "ToFrame",
                getattr(getattr(ufl, "direction", None), "name", "-"),
                f"{getattr(ufl, 'value', 0.0):.3f}",
                str(i),
                "✕",
            ])
        for i, sp in enumerate(getattr(area, "surface_pressures", None) or []):
            rows.append([
                getattr(sp, "pattern_name", "-"),
                "Surface",
                f"Face {getattr(sp, 'face', '-')}",
                f"{getattr(sp, 'pressure', 0.0):.3f}",
                str(i),
                "✕",
            ])
        return rows

    def _on_assign(self, project, poly, area) -> None:
        if not self._pattern:
            return
        direction = LoadDirection[self._direction]

        if area is None and poly is not None:
            ad = project.polygon_analysis_data(poly)
            new_ul = AreaUniformLoad(
                pattern_name=self._pattern,
                direction=direction,
                value=float(self._value),
                source_name=getattr(poly, "label", "") or f"Polygon#{poly.unique_id}",
            )
            if hasattr(project, "loads") and hasattr(project.loads, "add_area_load_transfer"):
                project.loads.add_area_load_transfer(
                    poly,
                    new_ul,
                    analysis_data=ad,
                    transfer_target="frames",
                    dist_type=getattr(poly, "dist_type", DistType.ONE_WAY_U1),
                )
            else:
                ad.assigned_loads.append(new_ul)
            if hasattr(poly, "mark_dirty"):
                poly.mark_dirty()
            mm = getattr(project, "math_model", None)
            if mm is not None:
                mm.mark_dirty()
            return

        attr = _LOAD_ATTR.get(self._load_type)
        if attr is None:
            return
        if self._load_type == "Uniform":
            new_load = AreaUniformLoad(
                pattern_name=self._pattern,
                direction=direction,
                value=float(self._value),
            )
        elif self._load_type == "ToFrame":
            new_load = AreaUniformToFrameLoad(
                pattern_name=self._pattern,
                direction=direction,
                value=float(self._value),
                dist_type=getattr(poly, "dist_type", DistType.TWO_WAY),
            )
        else:
            new_load = SimpleNamespace(
                pattern_name=self._pattern,
                direction=direction,
                value=float(self._value),
                pressure=float(self._value),
                face=1,
                cp=float(self._value),
                z=float(self._value),
                temp_type="uniform",
            )

        current = list(getattr(area, attr, None) or [])
        before = {attr: current}
        after = {attr: current + [new_load]}
        setattr(area, attr, after[attr])
        if hasattr(area, "mark_dirty"):
            area.mark_dirty()

        # LoadManager senkronizasyonu (Uniform & ToFrame)
        target_poly = poly or getattr(area, "polygon", None)
        if (
            self._load_type in ("Uniform", "ToFrame")
            and target_poly is not None
            and hasattr(project, "loads")
            and hasattr(project.loads, "add_area_load_transfer")
        ):
            transfer_ul = (
                new_load
                if isinstance(new_load, AreaUniformLoad)
                else AreaUniformLoad(
                    pattern_name=new_load.pattern_name,
                    direction=new_load.direction,
                    value=new_load.value,
                    coordinate_system=getattr(new_load, "coordinate_system", "GLOBAL"),
                    source_name=getattr(target_poly, "label", "") or f"Area#{area.unique_id}",
                )
            )
            project.loads.add_area_load_transfer(
                target_poly,
                transfer_ul,
                analysis_data=project.polygon_analysis_data(target_poly),
                transfer_target="frames" if self._load_type == "ToFrame" else "areas",
                dist_type=getattr(new_load, "dist_type", getattr(target_poly, "dist_type", DistType.ONE_WAY_U1)),
            )

        self._put(cmd.BulkUpdate(plans=[BulkPlan(element=area, before=before, after=after)]))

    def _on_delete_poly_click(self, poly, row, col) -> None:
        if col != 5:
            return
        idx = int(row[4])
        self._put(cmd.RemovePolygonAreaLoad(polygon_id=int(poly.unique_id), index=idx))

    def _on_delete_area_click(self, area, row, col) -> None:
        if col != 5:
            return
        attr = _LOAD_ATTR.get(row[1])
        local_idx = int(row[4])
        if attr is None:
            return
        current = list(getattr(area, attr, None) or [])
        if not (0 <= local_idx < len(current)):
            return
        removed = current.pop(local_idx)
        setattr(area, attr, current)
        if hasattr(area, "mark_dirty"):
            area.mark_dirty()
        self._put(cmd.BulkUpdate(plans=[BulkPlan(
            element=area,
            before={attr: current + [removed]},
            after={attr: current},
        )]))

    def _open_manager(self) -> None:
        self._put(cmd.OpenPanel(
            name="polygon_load_manager",
            kwargs={
                "polygon_id": self.polygon_id,
                "area_id": self.area_id,
                "target": self.target,
            },
        ))