# app/services/s2k_service.py
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

import pandas as pd

from domain.project import Project
from logging_config import CadLogger
from tools.s2k import LoadContext, S2KLoader, S2KParser
from tools.s2k.handlers import build_router, build_sorted_router
from tools.s2k_exporter import S2KExporter

if TYPE_CHECKING:
    from app.cad_app import CadApp

logger = CadLogger.get(__name__)

CORE_DEPENDENCIES: set[str] = {
    "MATERIAL PROPERTIES 01 - GENERAL",
    "FRAME SECTION PROPERTIES 01 - GENERAL",
    "JOINT COORDINATES",
    "CONNECTIVITY - FRAME",
}


@dataclass
class S2KImportReport:
    project: Project
    label: str
    summary: str
    logs: list[str] = field(default_factory=list)


class S2KService:
    def __init__(self, app: CadApp) -> None:
        self.app = app

    def parse_file(self, file_path: str | Path) -> tuple[S2KParser, dict[str, pd.DataFrame]]:
        target = Path(file_path)
        if not target.is_file():
            raise FileNotFoundError(f"S2K dosyası bulunamadı: {file_path}")
        parser = S2KParser(str(target))
        tables = parser.get_all_tables()
        if not tables:
            raise ValueError("S2K dosyasında geçerli tablo bulunamadı.")
        return parser, tables

    def build_project(
        self,
        file_path: str | Path,
        *,
        parser: S2KParser | None = None,
        tables: dict[str, pd.DataFrame] | None = None,
        selected_tables: Iterable[str] | None = None,
    ) -> S2KImportReport:
        logs: list[str] = []
        if parser is None or tables is None:
            parser, tables = self.parse_file(file_path)

        selected_set = set(selected_tables) if selected_tables is not None else set(tables.keys())
        ctx = self._run_handlers(tables, selected_set, logs)

        loader = S2KLoader()
        loader.parser = parser
        new_project, meta = loader.load_with_metadata(ctx=ctx)

        scn = new_project.math_model
        logs.append(
            f"{meta.program_name} {meta.version} | "
            f"CurrUnits: {meta.curr_units_raw} → {meta.unit_system.value}"
        )
        summary = f"{len(scn.frames)} çubuk, {len(scn.nodes)} düğüm"
        logs.append(f"✓ {summary}")

        label = f"MODEL: {os.path.basename(str(file_path))}"
        return S2KImportReport(
            project=new_project,
            label=label,
            summary=summary,
            logs=logs,
        )

    def _run_handlers(
        self,
        tables: dict[str, pd.DataFrame],
        selected_set: set[str],
        logs: list[str],
    ) -> LoadContext:
        ctx = LoadContext()
        router = build_router()
        processed: set[str] = set()

        def _should(name: str) -> bool:
            return name in tables and name in selected_set and not tables[name].empty

        for name, handler in build_sorted_router():
            if not _should(name):
                continue
            processed.add(name)
            self._apply_handler(ctx, name, tables[name], handler, logs)

        for name, df in tables.items():
            if name in processed or not _should(name):
                continue
            handler = router.get(name)
            if handler:
                self._apply_handler(ctx, name, df, handler, logs)

        return ctx

    @staticmethod
    def _apply_handler(
        ctx: LoadContext,
        name: str,
        df: pd.DataFrame,
        handler,
        logs: list[str],
    ) -> None:
        try:
            handler(ctx, df)
            logs.append(f"✓ {name}")
        except Exception as exc:
            logger.exception("[S2KService] Handler hatası: %s", name)
            logs.append(f"✗ {name}: {exc}")

    def build_export_text(
        self,
        project: Project | None = None,
        *,
        scope: str = "all",
    ) -> str:
        proj = project if project is not None else getattr(self.app, "current_project", None)
        if proj is None:
            raise ValueError("Aktif proje yok.")

        selected = None
        if scope == "selected":
            eng = getattr(self.app, "engine", None)
            sel_mgr = getattr(self.app, "sel_mgr", None) or getattr(eng, "sel_mgr", None)
            sel = list(sel_mgr.get_selected()) if sel_mgr is not None else []
            if sel:
                selected = sel

        return S2KExporter.export(proj, selected_elements=selected)

    def export_to_file(
        self,
        path: str | Path,
        *,
        project: Project | None = None,
        scope: str = "all",
        text: str | None = None,
    ) -> Path:
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".s2k")
        target.parent.mkdir(parents=True, exist_ok=True)

        content = text if text is not None else self.build_export_text(project, scope=scope)
        target.write_text(content, encoding="utf-8")
        return target