# app/services/polygon_service.py
from __future__ import annotations

from dataclasses import dataclass
import fnmatch
import math
from typing import Callable, Iterable

import numpy as np

from analysis.frame_resolver import compute_local_axes
from domain.element import Polygon
from domain.plane import Plane
from utils.assoc_utils import (
    assoc_tolerance,
    build_assoc_plane,
    frame_endpoints,
    polygon_unit_normal,
    refresh_polygon_assoc,
)
from utils.geometry_utils import coords, poly_points


@dataclass
class FrameAlignmentInfo:
    frame_id: int
    label: str
    section_name: str
    current_rotation_deg: float
    target_rotation_deg: float
    angle_diff_deg: float
    in_plane_angle_deg: float
    is_aligned: bool
    is_in_plane: bool = True


# ============================================================================
# EKSEN HİZALAMA YARDIMCISI
# ============================================================================
def _compute_aligned_rotation_deg(
    ni,
    nj,
    target_normal: np.ndarray,
    *,
    align_axis: int = 2,
) -> float | None:
    """
    Çubuğun yerel 2 (veya 3) eksenini target_normal yönüne en yakın konuma getiren
    beta (rotation_deg) açısını kapalı formülle hesaplar.
    Çubuk poligon normaline neredeyse paralel (düzleme dik) ise None döner.
    """
    R0, length = compute_local_axes(coords(ni), coords(nj), beta_deg=0.0)
    if length <= 1e-12:
        return None
    e1, e2_0, e3_0 = R0[0], R0[1], R0[2]

    n_perp = target_normal - e1 * float(np.dot(target_normal, e1))
    n_len = float(np.linalg.norm(n_perp))
    if n_len < 1e-6:
        return None
    n_perp /= n_len

    c2 = float(np.dot(n_perp, e2_0))
    c3 = float(np.dot(n_perp, e3_0))
    beta_rad = math.atan2(-c2, c3) if align_axis == 3 else math.atan2(c3, c2)

    deg = ((math.degrees(beta_rad) + 180.0) % 360.0) - 180.0
    return 180.0 if abs(deg + 180.0) < 1e-9 else deg


# ============================================================================
# 1) ASSOC FRAME / POLYGON DÜZLEM ÇAKIŞMA & HİZALAMA KONTROLÜ
# ============================================================================
def check_assoc_alignment(
    project,
    poly: Polygon,
    *,
    tol_deg: float = 0.5,
    in_plane_tol_deg: float = 5.0,
    align_axis: int = 2,
) -> list[FrameAlignmentInfo]:
    """
    poly.associated içindeki tüm çubukların polygon düzlem normali ile
    açı farkını hesaplar; hiçbir şeyi değiştirmez, rapor listesi döner.
    """
    if project is None or poly is None or len(poly_points(poly)) < 3:
        return []

    mm = getattr(project, "math_model", project)
    frames = getattr(mm, "frames", None) or {}
    n_poly = polygon_unit_normal(poly)
    report: list[FrameAlignmentInfo] = []

    for fid in sorted(int(x) for x in (poly.associated or ())):
        fr = frames.get(fid)
        if fr is None:
            continue
        ni, nj = frame_endpoints(fr)
        if ni is None or nj is None:
            continue

        cur_beta = float(getattr(fr, "rotation_deg", 0.0) or 0.0)
        R, length = compute_local_axes(coords(ni), coords(nj), beta_deg=cur_beta)
        if length <= 1e-12:
            continue

        e1 = R[0]
        local_axis = R[2] if align_axis == 3 else R[1]

        in_plane_deg = abs(math.degrees(math.asin(max(-1.0, min(1.0, float(np.dot(e1, n_poly)))))))
        is_in_plane = in_plane_deg <= in_plane_tol_deg

        dot_val = max(-1.0, min(1.0, abs(float(np.dot(local_axis, n_poly)))))
        angle_diff_deg = math.degrees(math.acos(dot_val))

        target_beta = _compute_aligned_rotation_deg(ni, nj, n_poly, align_axis=align_axis)
        if target_beta is None:
            target_beta = cur_beta

        report.append(
            FrameAlignmentInfo(
                frame_id=fid,
                label=getattr(fr, "label", "") or str(fid),
                section_name=getattr(getattr(fr, "section", None), "name", "") or "",
                current_rotation_deg=round(cur_beta, 6),
                target_rotation_deg=round(target_beta, 6),
                angle_diff_deg=round(angle_diff_deg, 4),
                in_plane_angle_deg=round(in_plane_deg, 4),
                is_aligned=(is_in_plane and angle_diff_deg <= tol_deg),
                is_in_plane=is_in_plane,
            )
        )
    return report


# ============================================================================
# 2) SEÇİLEN KİRİŞLERİ POLYGON DÜZLEMİNE ALIGN ET (MANUEL LİSTE)
# ============================================================================
def align_frames_to_polygon(
    project,
    poly: Polygon,
    frame_ids: Iterable[int],
    *,
    align_axis: int = 2,
    keep_positive_normal: bool = True,
    max_in_plane_deg: float = 15.0,
) -> dict[int, tuple[float, float]]:
    """
    Yalnızca verilen frame_ids listesindeki çubukların rotation_deg değerini
    polygon normaline hizalar. {frame_id: (eski_aci, yeni_aci)} döner.
    Poligon düzlemine max_in_plane_deg'den daha dik çubukları güvenli şekilde atlar.
    """
    if project is None or poly is None or len(poly_points(poly)) < 3:
        return {}

    mm = getattr(project, "math_model", project)
    frames = getattr(mm, "frames", None) or {}
    n_poly = polygon_unit_normal(poly)
    if keep_positive_normal and n_poly[2] < 0.0:
        n_poly = -n_poly

    updated: dict[int, tuple[float, float]] = {}
    for fid in frame_ids:
        fr = frames.get(int(fid))
        if fr is None:
            continue
        ni, nj = frame_endpoints(fr)
        if ni is None or nj is None:
            continue

        R0, length = compute_local_axes(coords(ni), coords(nj), beta_deg=0.0)
        if length <= 1e-12:
            continue

        in_plane_deg = abs(math.degrees(math.asin(max(-1.0, min(1.0, float(np.dot(R0[0], n_poly)))))))
        if in_plane_deg > max_in_plane_deg:
            continue

        new_deg = _compute_aligned_rotation_deg(ni, nj, n_poly, align_axis=align_axis)
        if new_deg is None:
            continue

        old_deg = float(getattr(fr, "rotation_deg", 0.0) or 0.0)
        final_deg = round(new_deg, 6)
        fr.rotation_deg = final_deg
        if hasattr(fr, "mark_dirty"):
            fr.mark_dirty()
        updated[int(fid)] = (old_deg, final_deg)

    if updated and hasattr(mm, "mark_dirty"):
        mm.mark_dirty()
    return updated


# ============================================================================
# 3) ASSOC LİSTESİNDEN FİLTRELE (KESİT ADI, ETİKET VEYA KOŞUL)
# ============================================================================
def filter_assoc_frames(
    project,
    poly: Polygon,
    *,
    sections: Iterable[str] | None = None,
    exclude_sections: Iterable[str] | None = None,
    label_pattern: str | None = None,
    exclude_label_pattern: str | None = None,
    predicate: Callable[[object], bool] | None = None,
    apply: bool = False,
    move_removed_to_excluded: bool = True,
) -> list[int]:
    """
    poly.associated içindeki çubukları kesit adı (wildcard destekli, ör. 'IPE*'),
    etiket deseni veya özel fonksiyonla filtreler.
    apply=False iken sadece eşleşen ID listesini döner (önizleme).
    apply=True iken poly.associated ve analysis_data'yı günceller.
    """
    if project is None or poly is None:
        return []

    mm = getattr(project, "math_model", project)
    frames = getattr(mm, "frames", None) or {}
    inc_secs = [s.lower() for s in sections] if sections else None
    exc_secs = [s.lower() for s in exclude_sections] if exclude_sections else None

    matched: list[int] = []
    removed: list[int] = []

    for fid in sorted(int(x) for x in (poly.associated or ())):
        fr = frames.get(fid)
        if fr is None:
            continue

        sec_name = (getattr(getattr(fr, "section", None), "name", "") or "").lower()
        lbl = str(getattr(fr, "label", "") or fid).lower()

        ok = True
        if inc_secs is not None:
            ok = any(fnmatch.fnmatch(sec_name, pat) for pat in inc_secs)
        if ok and exc_secs is not None:
            ok = not any(fnmatch.fnmatch(sec_name, pat) for pat in exc_secs)
        if ok and label_pattern is not None:
            ok = fnmatch.fnmatch(lbl, label_pattern.lower())
        if ok and exclude_label_pattern is not None:
            ok = not fnmatch.fnmatch(lbl, exclude_label_pattern.lower())
        if ok and predicate is not None:
            ok = bool(predicate(fr))

        (matched if ok else removed).append(fid)

    if apply:
        poly.associated = set(matched)
        if move_removed_to_excluded:
            poly.excluded = set(poly.excluded or ()) | set(removed)
        poly.association_revision += 1
        if hasattr(project, "polygon_analysis_data"):
            project.polygon_analysis_data(poly).associated_frame_ids = list(matched)
        poly.mark_dirty()
        if hasattr(mm, "mark_dirty"):
            mm.mark_dirty()

    return matched


# ============================================================================
# POLYGON ASSOC SERVİSİ
# ============================================================================
class PolygonAssocService:
    """Polygon–Frame ilişkilendirme, filtreleme ve düzlem hizalama servisi."""

    def __init__(self, project) -> None:
        self.project = project
        self.model = getattr(project, "math_model", project)

    def build_assoc_plane(self, poly: Polygon, *, depth: float | None = None) -> Plane:
        return build_assoc_plane(poly, depth=depth)

    def compute(
        self,
        poly: Polygon,
        *,
        force: bool = False,
        excluded_override: set[int] | None = None,
        strict: bool | None = None,
    ) -> set[int]:
        return refresh_polygon_assoc(
            poly,
            self.model,
            force=force,
            write=False,
            excluded_override=excluded_override,
            strict=strict,
        )

    def write(self, poly: Polygon, associated: set[int]) -> None:
        clean = {int(x) for x in associated}
        poly.associated = clean
        poly.association_revision += 1
        if hasattr(self.project, "polygon_analysis_data"):
            self.project.polygon_analysis_data(poly).associated_frame_ids = sorted(clean)
        poly.mark_dirty()

    def refresh(
        self,
        poly: Polygon,
        *,
        force: bool = False,
        write: bool = True,
        excluded_override: set[int] | None = None,
        strict: bool | None = None,
    ) -> set[int]:
        res = self.compute(
            poly,
            force=force,
            excluded_override=excluded_override,
            strict=strict,
        )
        if write:
            self.write(poly, res)
        return res

    def refresh_many(
        self,
        polys: Iterable[Polygon],
        *,
        force: bool = False,
        write: bool = True,
    ) -> dict[int, set[int]]:
        return {
            int(p.unique_id): self.refresh(p, force=force, write=write)
            for p in polys
        }

    def check_alignment(
        self,
        poly: Polygon,
        *,
        tol_deg: float = 0.5,
        in_plane_tol_deg: float = 5.0,
        align_axis: int = 2,
    ) -> list[FrameAlignmentInfo]:
        return check_assoc_alignment(
            self.project,
            poly,
            tol_deg=tol_deg,
            in_plane_tol_deg=in_plane_tol_deg,
            align_axis=align_axis,
        )

    def align_frames(
        self,
        poly: Polygon,
        frame_ids: Iterable[int],
        *,
        align_axis: int = 2,
        keep_positive_normal: bool = True,
        max_in_plane_deg: float = 15.0,
    ) -> dict[int, tuple[float, float]]:
        return align_frames_to_polygon(
            self.project,
            poly,
            frame_ids,
            align_axis=align_axis,
            keep_positive_normal=keep_positive_normal,
            max_in_plane_deg=max_in_plane_deg,
        )

    def filter_assoc(
        self,
        poly: Polygon,
        *,
        sections: Iterable[str] | None = None,
        exclude_sections: Iterable[str] | None = None,
        label_pattern: str | None = None,
        exclude_label_pattern: str | None = None,
        predicate: Callable[[object], bool] | None = None,
        apply: bool = False,
        move_removed_to_excluded: bool = True,
    ) -> list[int]:
        return filter_assoc_frames(
            self.project,
            poly,
            sections=sections,
            exclude_sections=exclude_sections,
            label_pattern=label_pattern,
            exclude_label_pattern=exclude_label_pattern,
            predicate=predicate,
            apply=apply,
            move_removed_to_excluded=move_removed_to_excluded,
        )

    @staticmethod
    def _tolerance(pl: Plane, poly: Polygon) -> float:
        world_pts = [np.asarray(coords(p), dtype=np.float64) for p in poly_points(poly)]
        return assoc_tolerance(pl, world_pts)