# tools/s2k/loader.py
"""S2K dosya parser'ı + yüksek seviye loader."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from dataclasses import dataclass, field

import pandas as pd

from core.units import UnitSystem
from domain.project import Project
from geometry.project_builder import ProjectBuilder
from tools.s2k.context import LoadContext
from tools.s2k.handlers import build_router, build_sorted_router
from tools.s2k.s2k_scene_builder import (
    assign_joint_loads,
    assign_loads,
    create_areas,
    create_frames,
    create_links,
    create_nodes,
)

from logging_config import CadLogger
logger = CadLogger.get(__name__)

@dataclass
class S2KMetadata:
    program_name: str = ""
    version: str = ""
    curr_units_raw: str = ""
    curr_units_normalized: str = ""
    unit_system: UnitSystem = UnitSystem.N_MM
    num_tables: int = 0
    warnings: list[str] = field(default_factory=list)

# ============================================================================
# PARSER
# ============================================================================
class S2KParser:
    """S2K dosyasını tablo DataFrame'lerine ayrıştırır.

    S2K formatı:
      - Satır sonu `_` ile devam eder (multi-line kayıtlar)
      - `Key=Value` çiftleri, değerler tırnaklı veya tırnaksız
      - `TABLE:  "İSİM"` başlıkları
    """

    # Key=Value veya Key="quoted value"
    PAIR_PATTERN = re.compile(r'(\w+)=(?:"([^"]*)"|(\S+))')

    # Multi-line: `_` (satır sonu) + girinti → tek boşluk
    LINE_JOIN = re.compile(r'[ \t]*_[ \t]*\r?\n[ \t]*')

    # Tablo başlığı: `TABLE:  "NAME"`
    TABLE_HEADER = re.compile(r'TABLE:\s*"*')

    def __init__(self, file_path: str | None = None):
        self.file_path = file_path
        self.tables: dict[str, pd.DataFrame] = {}
        self.curr_units: str | None = None
        if self.file_path:
            self._parse(self.file_path)

    # ------------------------------------------------------------------
    def _parse(self, file_path: str) -> None:
        path = Path(file_path)
        if not path.exists():
            logger.error("[Parser] Dosya yok: %s", file_path)
            return

        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            logger.error("[Parser] Dosya okunamadı: %s (%s)", file_path, e)
            return

        # Birim sistemi
        m = re.search(r'CurrUnits\s*=\s*"([^"]+)"', content)
        if m:
            self.curr_units = m.group(1)
            logger.debug("CurrUnits: %s", self.curr_units)

        # Multi-line kayıtları birleştir
        content = self.LINE_JOIN.sub(' ', content)

        # Tabloları ayır
        raw_tables = self.TABLE_HEADER.split(content)

        for raw in raw_tables:
            if not raw.strip():
                continue

            lines = raw.strip().split("\n")
            name = lines[0].strip().strip('"')
            if not name:
                continue

            rows = self._parse_rows(lines[1:])
            if not rows:
                continue

            new_df = pd.DataFrame(rows)

            if name in self.tables:
                # Aynı isimli tablo → SectionName/Name bazlı birleştir
                old_df = self.tables[name]
                key = next(
                    (c for c in ("SectionName", "Name", "Joint", "Frame", "Area", "Link")
                     if c in old_df.columns and c in new_df.columns),
                    None,
                )
                if key is None:
                    # Anahtar yok → concat
                    self.tables[name] = pd.concat(
                        [old_df, new_df], ignore_index=True,
                    )
                else:
                    # Satır bazlı merge: aynı key → sütunları birleştir
                    merged = old_df.copy()
                    for _, new_row in new_df.iterrows():
                        k_val = new_row.get(key)
                        match = merged[merged[key] == k_val]
                        if match.empty:
                            merged = pd.concat([merged, new_row.to_frame().T],
                                               ignore_index=True)
                        else:
                            idx = match.index[0]
                            for col, val in new_row.items():
                                if pd.notna(val):
                                    merged.at[idx, col] = val
                    self.tables[name] = merged
            else:
                self.tables[name] = new_df

        logger.debug("[Parser] %d tablo parse edildi", len(self.tables))

    def _parse_rows(self, lines) -> list:
        rows = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            pairs = self.PAIR_PATTERN.findall(line)
            if not pairs:
                continue
            row = {}
            for key, quoted, unquoted in pairs:
                if quoted:
                    row[key] = quoted
                else:
                    # Sayısal değerlerde virgülü noktaya çevir
                    row[key] = unquoted.replace(",", ".") if "," in unquoted else unquoted
            rows.append(row)
        return rows

    # ------------------------------------------------------------------
    def get_table(self, name: str) -> pd.DataFrame:
        return self.tables.get(name, pd.DataFrame())

    def get_all_tables(self) -> dict[str, pd.DataFrame]:
        return self.tables

import inspect

def get_callers():
    stack = inspect.stack()

    return [
        f"{frame.function} ({frame.filename}:{frame.lineno})"
        for frame in stack[1:]
    ]
# ============================================================================
# LOADER
# ============================================================================
class S2KLoader:
    """S2K → Project dönüşümü.

    İki yol:
        load(path)             → dosyayı parse et + ctx oluştur + project üret
        load_from_context(ctx) → hazır ctx'ten project üret (panel kullanır)
    """

    def __init__(self, file_path: str | None = None):
        self.file_path = file_path
        self.parser = S2KParser(file_path) if file_path else None
        self.units: UnitSystem | None = None

    # ------------------------------------------------------------------
    # PUBLIC
    # ------------------------------------------------------------------
    def load(self, project: Project | None = None) -> Project:
        """Dosyayı parse et + handler'ları çalıştır + project üret."""
        project, _ = self.load_with_metadata(project)
        return project

    def load_with_metadata(self, project=None, *, ctx=None) -> tuple[Project, S2KMetadata]:
        # for caller in get_callers():
        #     print(caller)
        if project is None:
            project = Project()
        if ctx is None:
            if self.parser is None:
                return project, S2KMetadata()
            ctx = self._run_handlers()
        meta = self._build_metadata(ctx)
        project = self.load_from_context(ctx, project)
        return project, meta

    def load_from_context(
        self, ctx: LoadContext, project: Project | None = None,
    ) -> Project:
        """Hazır LoadContext → Project. Değerler S2K biriminde KALIR."""
        if project is None:
            project = Project()

        s2k_sys = UnitSystem.from_sap(ctx.units_source_string)
        self.units = s2k_sys
        logger.debug("[Loader] S2K CurrUnits = %s", s2k_sys.value)

        # Project birimini S2K'nın birimine ayarla — DEĞER DEĞİŞMEZ
        project.unit_system = s2k_sys

        builder = ProjectBuilder(project, s2k_sys)
        self._apply_ctx_to_builder(ctx, builder)
        self._build_scene_into_builder(ctx, builder)

        # finalize_and_convert / _migrate_materials ÇAĞRILMAZ
        logger.debug("[Loader] finalize_and_convert")
        builder.finalize_and_convert(UnitSystem.N_MM)

        logger.debug("[Loader] Bitti — unit_system = %s", project.unit_system.value)
        return project

    def _build_metadata(self, ctx: LoadContext) -> S2KMetadata:
        meta = S2KMetadata()
        pc = self.parser.get_table("PROGRAM CONTROL") if self.parser else None
        if pc is not None and not pc.empty:
            r = pc.iloc[0]
            meta.program_name = str(r.get("ProgramName", "")).strip()
            meta.version = str(r.get("Version", "")).strip()
            meta.curr_units_raw = str(r.get("CurrUnits", "")).strip()
        meta.curr_units_normalized = ctx.units_source_string
        meta.unit_system = UnitSystem.from_sap(ctx.units_source_string)
        meta.num_tables = len(self.parser.get_all_tables()) if self.parser else 0
        meta.warnings = list(ctx.warnings)
        return meta

    # ------------------------------------------------------------------
    # HANDLERS
    # ------------------------------------------------------------------
    def _run_handlers(self) -> LoadContext:
        """Sıralı + kalan router ile tüm tabloları ctx'ye uygula."""
        ctx = LoadContext()
        tables = self.parser.get_all_tables()

        if not tables:
            logger.debug("[Loader] Tablo yok")
            return ctx

        sorted_router = self._sorted_router()
        fallback_router = self._fallback_router()
        processed = set()

        # 1. Öncelikli handler'lar (sıralı)
        for table_name, handler in sorted_router:
            df = tables.get(table_name)
            if df is None or df.empty:
                continue
            processed.add(table_name)
            self._safe_call(handler, ctx, df, table_name)

        # 2. Kalan tablolar (router'da tanımlıysa)
        for table_name, df in tables.items():
            if table_name in processed or df.empty:
                continue
            handler = fallback_router.get(table_name)
            if handler:
                self._safe_call(handler, ctx, df, table_name, prefix="(kalan) ")

        return ctx

    def _safe_call(self, handler, ctx: LoadContext, df, table_name: str, prefix: str = ""):
        try:
            handler(ctx, df)
            logger.debug("[Loader] %s%s (%d satır)", prefix, table_name, len(df))
        except Exception as e:
            logger.error("[Loader] HATA %s'%s': %s", prefix, table_name, e, exc_info=True)

    # ------------------------------------------------------------------
    # BUILDER
    # ------------------------------------------------------------------
    def _apply_ctx_to_builder(self, ctx: LoadContext, builder: ProjectBuilder) -> None:
        logger.debug("[Loader] _apply_materials")
        self._apply_materials(ctx, builder)
        logger.debug("[Loader] _apply_sections")
        self._apply_sections(ctx, builder)
        logger.debug("[Loader] _apply_area_sections")
        self._apply_area_sections(ctx, builder)
        logger.debug("[Loader] _apply_link_props")
        self._apply_link_props(ctx, builder)
        logger.debug("[Loader] _apply_load_patterns")
        self._apply_load_patterns(ctx, builder)
        logger.debug("[Loader] _apply_load_cases")
        self._apply_load_cases(ctx, builder)
        logger.debug("[Loader] _apply_combinations")
        self._apply_combinations(ctx, builder)
        logger.debug("[Loader] _apply_spectrum_functions")
        self._apply_spectrum_functions(ctx, builder)
        logger.debug("[Loader] _apply_response_spectrum_cases")
        self._apply_response_spectrum_cases(ctx, builder)
        logger.debug("[Loader] _apply_auto_seismics")
        self._apply_auto_seismics(ctx, builder)
        logger.debug("[Loader] _apply_constraint_definitions")
        self._apply_constraint_definitions(ctx, builder)
        logger.debug("[Loader] _apply_grid")
        self._apply_grid(ctx, builder)

    def _apply_link_props(self, ctx: LoadContext, builder: ProjectBuilder) -> None:
        for name, lp in ctx.link_props.items():
            builder.link_props[name] = lp
            builder.project.add_link_prop(lp)

    def _apply_spectrum_functions(self, ctx: LoadContext, builder: ProjectBuilder) -> None:
        for sf in ctx.spectrum_functions.values():
            builder.project.add_spectrum_function(sf)

    

    # ------------------------------------------------------------------
    # MATERIALS
    # ------------------------------------------------------------------
    def _apply_materials(self, ctx, builder):
        for name, mat in ctx.materials.items():
            builder.materials[name] = mat
            builder.project.materials[name] = mat


    # ------------------------------------------------------------------
    # SECTIONS
    # ------------------------------------------------------------------
    def _apply_sections(self, ctx, builder):
        from data.enums import SectionType
        from domain.definition import Section as DomSection

        # 1) SD-only section'lar
        for name, sd in ctx.sd_sections.items():
            if name not in ctx.sections:
                ctx.sections[name] = DomSection(
                    name=name,
                    profile_type=SectionType.SD,
                    sd_section=sd,
                )

        # 2) Tüm section'ları işle — ctx nesnelerini doğrudan project'e aktar
        for sec in ctx.sections.values():
            sd = ctx.sd_sections.get(sec.name)
            if sd is not None:
                sec.sd_section = sd

                derived = _derive_params_from_sd(sd)
                if derived:
                    merged = dict(sec.profile_params or {})
                    for k, v in derived.items():
                        if merged.get(k) in (None, 0.0):
                            merged[k] = v
                    sec.profile_params = merged

            # ★ Referans bütünlüğü: ctx.materials'taki nesneye bağla
            if sec.material is not None:
                mat_name = getattr(sec.material, "name", None)
                if mat_name:
                    sec.material = ctx.materials.get(mat_name, sec.material)

            builder.sections[sec.name] = sec
            builder.project.sections[sec.name] = sec


    # ------------------------------------------------------------------
    # AREA SECTIONS
    # ------------------------------------------------------------------
    def _apply_area_sections(self, ctx: LoadContext, builder: ProjectBuilder) -> None:
        for sec in ctx.area_section_objects.values():
            builder.project.add_area_section(sec)


    # ------------------------------------------------------------------
    # LOAD PATTERNS
    # ------------------------------------------------------------------
    def _apply_load_patterns(self, ctx, builder):
        for lp in ctx.load_patterns.values():
            builder.project.add_load_pattern(lp)


    # ------------------------------------------------------------------
    # LOAD CASES
    # ------------------------------------------------------------------
    def _apply_load_cases(self, ctx, builder):
        for lc in ctx.load_cases.values():
            builder.project.add_load_case(lc)


    # ------------------------------------------------------------------
    # COMBINATIONS
    # ------------------------------------------------------------------
    def _apply_combinations(self, ctx, builder):
        for combo in ctx.load_combos.values():
            builder.project.add_combination(combo)

    def _apply_response_spectrum_cases(self, ctx, builder):
        for rsc in ctx.response_spectrum_cases.values():
            builder.project.add_load_case(rsc)   # add_response_spectrum_case → add_load_case


    def _apply_auto_seismics(self, ctx, builder):
        for asec in ctx.auto_seismics.values():
            builder.project.add_auto_seismic(asec)   # aşağıdaki #3 sonrası çalışır


    def _apply_constraint_definitions(self, ctx, builder):
        for cd in ctx.constraint_definitions.values():
            builder.project.add_constraint(cd)   # add_constraint_definition → add_constraint

    # ------------------------------------------------------------------
    # GRID / CONSTRAINTS
    # ------------------------------------------------------------------
    def _apply_grid(self, ctx: LoadContext, builder: ProjectBuilder) -> None:
        if ctx.grid_lines:
            builder.set_grid_lines(ctx.grid_lines)
        if ctx.joint_constraints:
            builder.set_joint_constraints(ctx.joint_constraints)

    def _build_scene_into_builder(self, ctx: LoadContext, builder: ProjectBuilder) -> None:
        logger.debug("[Loader] create_nodes")
        node_map = create_nodes(builder, ctx)
        logger.debug("[Loader] create_frames")
        frame_map, n_frames = create_frames(builder, ctx, node_map)
        logger.debug("[Loader] create_areas")
        area_map, n_areas = create_areas(builder, ctx, node_map)
        logger.debug("[Loader] create_links")
        n_links = create_links(builder, ctx, node_map)

        logger.debug("[Loader] assign_loads")
        assign_loads(ctx, node_map, frame_map, area_map)
        logger.debug("[Loader] assign_joint_loads")
        assign_joint_loads(ctx, node_map)

        logger.debug(
            "[Scene] %d düğüm, %d çubuk, %d alan, %d bağ",
            len(node_map), n_frames, n_areas, n_links,
        )

    # ------------------------------------------------------------------
    # ROUTER CACHE
    # ------------------------------------------------------------------
    @staticmethod
    @lru_cache(maxsize=1)
    def _sorted_router():
        """build_sorted_router() sonucu — modül yüklenirken bir kez."""
        return build_sorted_router()

    @staticmethod
    @lru_cache(maxsize=1)
    def _fallback_router():
        """build_router() sonucu — modül yüklenirken bir kez."""
        return build_router()

def _derive_params_from_sd(sd) -> dict:
    """SD polygon(lar)dan bbox + analitik özellik türet."""
    from math import isfinite

    all_pts = []
    for shape in sd.shapes:
        for pt in shape.points:
            all_pts.append((pt.x, pt.y))

    if not all_pts:
        return {}

    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]
    h = max(ys) - min(ys)
    b = max(xs) - min(xs)

    total_area = 0.0
    for shape in sd.shapes:
        pts = [(p.x, p.y) for p in shape.points]
        if len(pts) < 3:
            continue
        a = 0.0
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            a += x0 * y1 - x1 * y0
        a *= 0.5
        if isfinite(a):
            total_area += abs(a)

    I33 = b * h**3 / 12.0 if h > 0 and b > 0 else 0.0
    I22 = h * b**3 / 12.0 if h > 0 and b > 0 else 0.0

    return {
        "h": h, "b": b,
        "Area": total_area,
        "I33": I33, "I22": I22, "J": I33 + I22,
        "AS2": total_area / 2.0, "AS3": total_area / 2.0,
    }