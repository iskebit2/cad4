# tools/s2k/s2resultparser.py
from __future__ import annotations

import logging
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

_FORCE_TO_N: dict[str, float] = {
    "n": 1.0,
    "kn": 1_000.0,
    "tonf": 9_806.65,
    "ton": 9_806.65,
    "kgf": 9.80665,
    "lb": 4.4482216152605,
    "kip": 4_448.2216152605,
}

_LENGTH_TO_MM: dict[str, float] = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1_000.0,
    "in": 25.4,
    "ft": 304.8,
}

_NA_TOKENS = {"", "-", "--", "n/a", "na", "none", "null", "nan"}

class S2ResultParser:
    TABLE_PATTERN = re.compile(r"(?m)^Table:[ \t]*(.*?)\r?$")
    PAIR_PATTERN = re.compile(r'(\w+)=(?:"([^"]*)"|(\S+))')
    LINE_JOIN = re.compile(r"[ \t]*_[ \t]*\r?\n[ \t]*")
    UNITS_LINE_RE = re.compile(
        r"^[ \t]*(?:N|kN|Tonf|Ton|kgf|lb|kip|mm|cm|m|in|ft|Sec|Radians|Degrees|"
        r"N-mm|kN-m|Tonf-m|N-s2/mm|Tonf-s2/m|kN-s2/m|Percent|Cyc/sec|rad/sec)"
        r"(?:[ \t,;/]+(?:N|kN|Tonf|Ton|kgf|lb|kip|mm|cm|m|in|ft|C|F|Sec|Radians|Degrees))*[ \t]*$",
        re.IGNORECASE,
    )
    UNITS_TOKENS = {
        "mm", "cm", "m", "in", "ft",
        "n", "kn", "tonf", "ton", "kgf", "lb", "kip",
        "n-mm", "kn-m", "tonf-m", "lb-in", "kip-ft",
        "sec", "radians", "degrees",
        "cyc/sec", "hz", "rad/sec", "rad2/sec2",
        "percent", "n-s2/mm", "tonf-s2/m", "kn-s2/m",
    }


    def __init__(self, file_path: str | Path | None = None) -> None:
        self.file_path = Path(file_path) if file_path else None
        self.tables: dict[str, pd.DataFrame] = {}
        self.curr_units: str | None = None
        self.force_unit: str = "N"
        self.length_unit: str = "mm"
        self.temp_unit: str = "C"

        if self.file_path is not None:
            self.parse()

    def _parse_curr_units(self, raw_units: str | None) -> None:
        self.curr_units = raw_units
        if not raw_units:
            return
        parts = [p.strip() for p in re.split(r"[,;/]+", raw_units) if p.strip()]
        for p in parts:
            low = p.lower()
            if low in _FORCE_TO_N:
                self.force_unit = p
            elif low in _LENGTH_TO_MM:
                self.length_unit = p
            elif low in {"c", "f"}:
                self.temp_unit = p.upper()

    def unit_factors(self) -> dict[str, float]:
        """SAP2000 birimlerini projenin (N, mm, kg) sistemine çeviren çarpanlar."""
        f_scale = _FORCE_TO_N.get(self.force_unit.lower(), 1.0)
        l_scale = _LENGTH_TO_MM.get(self.length_unit.lower(), 1.0)
        m_scale = f_scale * (l_scale / 1_000.0) / 9.80665
        return {
            "force": f_scale,
            "length": l_scale,
            "moment": f_scale * l_scale,
            "mass_kg": m_scale,
            "mass_ton": m_scale / 1_000.0,
            "stress": f_scale / (l_scale * l_scale),
        }

    def parse(self) -> None:
        if self.file_path is None or not self.file_path.is_file():
            logger.error("Dosya bulunamadı: %s", self.file_path)
            return

        try:
            content = self.file_path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            logger.exception("Dosya okunamadı: %s", self.file_path)
            return

        self.tables.clear()
        units_match = re.search(r'CurrUnits\s*=\s*"([^"]+)"', content)
        self._parse_curr_units(units_match.group(1) if units_match else None)

        matches = list(self.TABLE_PATTERN.finditer(content))
        chunks: dict[str, list[pd.DataFrame]] = defaultdict(list)

        for i, match in enumerate(matches):
            name = match.group(1).strip().strip('"')
            start = match.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            df = self._parse_table(content[start:end])
            if df.empty:
                logger.warning("Tablo boş veya okunamadı: %s", name)
                continue
            chunks[name].append(df)

        for name, parts in chunks.items():
            self.tables[name] = (
                parts[0] if len(parts) == 1 else pd.concat(parts, ignore_index=True, sort=False)
            )

        logger.info(
            "%d tablo okundu. Birimler: %s (F->N: %.4g, L->mm: %.4g)",
            len(self.tables),
            self.curr_units,
            self.unit_factors()["force"],
            self.unit_factors()["length"],
        )

    def _parse_table(self, body: str) -> pd.DataFrame:
        df = self._parse_key_value(body)
        if not df.empty:
            return self._convert_types(df)
        return self._parse_fixed_width(body)

    def _parse_key_value(self, body: str) -> pd.DataFrame:
        joined = self.LINE_JOIN.sub(" ", body)
        rows: list[dict[str, str]] = []
        for line in joined.splitlines():
            pairs = self.PAIR_PATTERN.findall(line)
            if not pairs:
                continue
            rows.append({k: (q if q else u) for k, q, u in pairs})
        return pd.DataFrame(rows) if rows else pd.DataFrame()

    def _is_units_row(self, vals: list[str]) -> bool:
        non_empty = [v.strip().lower() for v in vals if v and v.strip()]
        if not non_empty:
            return True
        unit_hits = sum(1 for v in non_empty if v in self.UNITS_TOKENS)
        return unit_hits >= max(1, len(non_empty) // 2)

    def _parse_fixed_width(self, body: str) -> pd.DataFrame:
        lines = body.splitlines()
        header_idx = next((i for i, line in enumerate(lines) if line.strip()), None)
        if header_idx is None:
            return pd.DataFrame()

        header = lines[header_idx]
        col_tokens = list(re.finditer(r"\S+", header))
        if len(col_tokens) < 2:
            return pd.DataFrame()

        columns = [m.group() for m in col_tokens]
        col_starts = [m.start() for m in col_tokens]

        # Kolon başlangıçlarının ortaları sınır olsun; token'ın sol ucu (start) hangi aralıktaysa o kolona girsin
        split_starts = [0.0] + [
            (col_starts[i] + col_starts[i + 1]) / 2.0
            for i in range(len(col_starts) - 1)
        ] + [float("inf")]

        rows: list[list[str]] = []
        for line in lines[header_idx + 1 :]:
            if not line.strip():
                continue

            line_tokens = list(re.finditer(r"\S+", line))
            if not line_tokens:
                continue

            buckets: list[list[str]] = [[] for _ in columns]
            for tok in line_tokens:
                pos = float(tok.start())
                col_idx = 0
                for i in range(len(columns)):
                    if split_starts[i] <= pos < split_starts[i + 1]:
                        col_idx = i
                        break
                buckets[col_idx].append(tok.group())

            vals = [" ".join(b).strip() for b in buckets]
            if self._is_units_row(vals) or not any(vals):
                continue
            rows.append(vals)

        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows, columns=columns)
        return self._convert_types(df)

    def debug_preview(self, table_name: str, rows: int = 5) -> None:

        if not self.file_path or not self.file_path.is_file():
            logger.error("Dosya bulunamadı.")
            return
    
        content = self.file_path.read_text(
            encoding="utf-8-sig",
            errors="replace"
        )
    
        matches = list(self.TABLE_PATTERN.finditer(content))
    
        match = next(
            (
                (i, m) for i, m in enumerate(matches)
                if m.group(1).strip().strip('"') == table_name
            ),
            None
        )
    
        if match is None:
            logger.warning("Tablo bulunamadı: %s", table_name)
            return
    
        i, m = match
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
    
        raw = content[start:end]
        preview = raw.splitlines()[:8]
    
        print(f"\n{'=' * 70}")
        print(f"TABLE: {table_name}")
        print(f"{'=' * 70}")
        print("ORIGINAL:")
    
        for line in preview:
            print(repr(line))
    
        print(f"\n{'-' * 70}")
        print("PARSED:")
    
        df = self.tables.get(table_name, pd.DataFrame())
    
        if df.empty:
            print("Empty DataFrame")
        else:
            print(df.head(rows).to_string(index=False))
            print(f"\nShape: {df.shape}")
            print(f"\nDtypes:\n{df.dtypes}")
    
        print(f"{'=' * 70}\n")

    @staticmethod
    def _convert_types(df: pd.DataFrame) -> pd.DataFrame:
        for col in df.columns:
            raw = df[col].astype("string").str.strip()
            cleaned = raw.where(~raw.str.lower().isin(_NA_TOKENS), pd.NA)
            # Sayısal adaylarda ondalık/binlik ayıracı ve ara boşlukları toparla
            candidate = (
                cleaned.str.replace(",", ".", regex=False)
                .str.replace(r"(?<=\d)\s+(?=\d|\.)", "", regex=True)
                .str.replace(r"\s+", "", regex=True)
            )
            numeric = pd.to_numeric(candidate, errors="coerce")

            non_na = cleaned.notna()
            num_ok = numeric.notna()
            if non_na.any() and num_ok.sum() == non_na.sum():
                is_int = bool(np.all(np.isclose(numeric.dropna() % 1.0, 0.0, atol=1e-12)))
                df[col] = numeric.astype("Int64") if is_int else numeric.astype("Float64")
            else:
                df[col] = cleaned

        return df

    @staticmethod
    def to_float_series(df: pd.DataFrame, col: str) -> pd.Series:
        if df.empty or col not in df.columns:
            return pd.Series(dtype="float64")
        s = df[col].astype("string").str.strip().str.replace(",", ".", regex=False)
        s = s.where(~s.str.lower().isin(_NA_TOKENS), pd.NA)
        return pd.to_numeric(s, errors="coerce").astype("float64")

    def get_table(self, name: str) -> pd.DataFrame:
        return self.tables.get(name, pd.DataFrame())

    def get_all_tables(self) -> dict[str, pd.DataFrame]:
        return self.tables

if __name__ == "__main__":
    file_ = r"D:\Projects\tests\simple_steel.txt"
    parser = S2ResultParser(file_)
    # for name, df in parser.tables.items():
    #     print(f"{name}: {df.shape}")
    #     print("  >>", df.dtypes)