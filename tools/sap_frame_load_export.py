# tools/sap_frame_load_export.py
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

Seg = tuple[float, float, float, float]  # (x1_rel, x2_rel, q1, q2)

def _unwrap_frame_loads(frame_loads: Any) -> Mapping[int, Mapping[Any, Any]]:
    """TransferBatch veya doğrudan dict[int, dict[..., FrameDistributedLoad]] kabul eder."""
    if frame_loads is None:
        return {}
    staged = getattr(frame_loads, "staged_loads", None)
    if isinstance(staged, Mapping):
        return staged
    if isinstance(frame_loads, Mapping):
        return frame_loads
    raise TypeError(
        f"frame_loads için Mapping veya TransferBatch bekleniyordu, {type(frame_loads).__name__} geldi."
    )

def _unpack(s: Any) -> Seg:
    if isinstance(s, (tuple, list)):
        return float(s[0]), float(s[1]), float(s[2]), float(s[3])
    return float(s.x1), float(s.x2), float(s.q1), float(s.q2)


def normalize_segments(
    segments: Iterable[Any],
    *,
    eps_x: float = 1e-9,
    eps_q_rel: float = 1e-9,
    simplify_rel: float = 0.0,
    decimals: int = 6,
) -> list[Seg]:
    raw: list[Seg] = []
    for s in segments:
        x1, x2, q1, q2 = _unpack(s)
        if x2 < x1:
            x1, x2, q1, q2 = x2, x1, q2, q1
        if x2 - x1 <= eps_x:
            continue
        lo, hi = max(0.0, x1), min(1.0, x2)
        if hi - lo <= eps_x:
            continue
        slope = (q2 - q1) / (x2 - x1)
        raw.append((lo, hi, q1 + slope * (lo - x1), q1 + slope * (hi - x1)))
    if not raw:
        return []

    qmax = max(max(abs(r[2]), abs(r[3])) for r in raw)
    if qmax <= 0.0:
        return []
    eps_q = qmax * eps_q_rel

    xs = sorted({v for r in raw for v in (r[0], r[1])})
    pts = [xs[0]]
    for x in xs[1:]:
        if x - pts[-1] > eps_x:
            pts.append(x)

    def q_at(seg: Seg, x: float) -> float:
        lo, hi, q1, q2 = seg
        return q1 + (q2 - q1) * (x - lo) / (hi - lo)

    pieces: list[Seg] = []
    for a, b in zip(pts, pts[1:]):
        m = 0.5 * (a + b)
        qa = qb = 0.0
        covered = False
        for seg in raw:
            if seg[0] <= m <= seg[1]:
                covered = True
                qa += q_at(seg, a)
                qb += q_at(seg, b)
        if not covered:
            continue
        a_r, b_r = round(a, decimals), round(b, decimals)
        if b_r - a_r <= 0.0:
            continue
        if abs(qa) <= eps_q and abs(qb) <= eps_q:
            continue
        pieces.append((a_r, b_r, qa, qb))

    eps_s = max(eps_q, simplify_rel * qmax)
    out: list[Seg] = []
    run: list[Seg] = []

    def flush() -> None:
        i = 0
        while i < len(run):
            j = i
            while j + 1 < len(run) and _fits(run, i, j + 1, eps_s):
                j += 1
            out.append((run[i][0], run[j][1], run[i][2], run[j][3]))
            i = j + 1
        run.clear()

    for p in pieces:
        if run and abs(run[-1][1] - p[0]) > 0.0:
            flush()
        run.append(p)
    flush()
    return out


def _fits(run: list[Seg], i: int, j: int, eps: float) -> bool:
    a0, q0 = run[i][0], run[i][2]
    b1, q1 = run[j][1], run[j][3]
    if b1 - a0 <= 0.0:
        return False
    slope = (q1 - q0) / (b1 - a0)
    for k in range(i, j + 1):
        a, b, qa, qb = run[k]
        if abs(qa - (q0 + slope * (a - a0))) > eps:
            return False
        if abs(qb - (q0 + slope * (b - a0))) > eps:
            return False
    return True


def normalize_load_set(load_set: Any, **kw: Any) -> Any:
    """FrameDistributedLoad.segments'i yerinde normalize eder."""
    segs = normalize_segments(load_set.segments, **kw)
    load_set.clear()
    for s in segs:
        load_set.add_segment(*s)
    return load_set


def normalize_frame_loads(result: Mapping[int, Mapping[Any, Any]], **kw: Any) -> dict:
    """build_polygon_frame_loads çıktısını normalize eder, boşları eler."""
    cleaned: dict = {}
    for fid, sets in _unwrap_frame_loads(result).items():
        keep = {}
        for key, ls in sets.items():
            normalize_load_set(ls, **kw)
            if ls.segments:
                keep[key] = ls
        if keep:
            cleaned[fid] = keep
    return cleaned


# ----------------------------------------------------------------------
# s2k (text) export
# ----------------------------------------------------------------------
_S2K_DIR = {
    "1": "1",
    "2": "2",
    "3": "3",
    "4": '"Global X"',
    "5": '"Global Y"',
    "6": '"Global Z"',
    "7": "Gravity",
}

_DIR_ENUM_TO_CODE = {
    "LOCAL_1": "1",
    "LOCAL_2": "2",
    "LOCAL_3": "3",
    "GLOBAL_X": "4",
    "GLOBAL_Y": "5",
    "GLOBAL_Z": "6",
    "GRAVITY": "7",
}


def _resolve_dir_code(load_dir: Any) -> str:
    raw = str(getattr(load_dir, "name", load_dir)).strip()
    if raw in _S2K_DIR:
        return raw
    upper = raw.upper()
    if upper in _DIR_ENUM_TO_CODE:
        return _DIR_ENUM_TO_CODE[upper]
    val = str(getattr(load_dir, "value", "")).strip()
    if val in _S2K_DIR:
        return val
    raise ValueError(f"s2k export: desteklenmeyen yön kodu {load_dir!r}")


def _quote(name: Any) -> str:
    s = str(name).strip()
    if not s:
        return '""'
    if s.startswith('"') and s.endswith('"'):
        return s
    return f'"{s}"' if any(c.isspace() for c in s) else s


def _fmt(v: float) -> str:
    if abs(v) < 1e-15:
        v = 0.0
    return f"{v:.10g}"


def _collect_used_patterns(frame_loads: Mapping[int, Mapping[Any, Any]]) -> list[str]:
    seen: list[str] = []
    seen_set: set[str] = set()
    for sets in _unwrap_frame_loads(frame_loads).values():
        for ls in sets.values():
            if not getattr(ls, "segments", None):
                continue
            pat = str(ls.pattern_name).strip()
            if pat and pat not in seen_set:
                seen_set.add(pat)
                seen.append(pat)
    return seen


def _infer_design_type(pattern_name: str) -> str:
    u = pattern_name.upper()
    if u in {"DEAD", "G", "SW", "SELF"} or "DEAD" in u:
        return "Dead"
    if u in {"L", "LIVE", "Q"} or "LIVE" in u:
        return "Live"
    if "WIND" in u or u.startswith("W"):
        return "Wind"
    if "QUAKE" in u or u.startswith("EX") or u.startswith("EY") or u.startswith("EQ"):
        return "Quake"
    if "SNOW" in u or u == "S":
        return "Snow"
    return "Other"


def s2k_program_control_lines(
    *,
    program_name: str = "SAP2000",
    version: str = "25.3.1",
    curr_units: str = "N, mm, C",
) -> list[str]:
    """
    SAP2000 .s2k dosyasının en başında bulunması gereken
    `TABLE:  "PROGRAM CONTROL"` bloğunu üretir.
    """
    return [
        'TABLE:  "PROGRAM CONTROL"',
        "   ".join(
            [
                "",
                f"ProgramName={_quote(program_name)}",
                f"Version={_quote(version)}",
                f"CurrUnits={_quote(curr_units)}",
            ]
        ),
    ]


def s2k_load_pattern_lines(
    frame_loads: Mapping[int, Mapping[Any, Any]],
    *,
    load_patterns: Mapping[str, Any] | Iterable[Any] | None = None,
    include_all_patterns: bool = False,
) -> list[str]:
    """
    Aktarılacak yüklerde kullanılan (veya include_all_patterns=True ise tüm)
    desenler için SAP2000 `TABLE:  "LOAD PATTERN DEFINITIONS"` bloğunu üretir.
    """
    pat_map: dict[str, Any] = {}
    if isinstance(load_patterns, Mapping):
        for k, v in load_patterns.items():
            name = str(getattr(v, "name", k)).strip()
            if name:
                pat_map[name] = v
    elif load_patterns is not None:
        for item in load_patterns:
            name = str(getattr(item, "name", "")).strip()
            if name:
                pat_map[name] = item

    if include_all_patterns and pat_map:
        target_names = list(pat_map.keys())
    else:
        target_names = _collect_used_patterns(frame_loads)

    if not target_names:
        return []

    lines = ['TABLE:  "LOAD PATTERN DEFINITIONS"']
    for name in target_names:
        pat_obj = pat_map.get(name)
        if pat_obj is not None:
            design_type = str(getattr(pat_obj, "design_type", "") or _infer_design_type(name)).strip()
            self_wt = float(getattr(pat_obj, "self_wt_mult", 0.0))
            auto_load = getattr(pat_obj, "auto_load", None)
            not_base = getattr(pat_obj, "not_base_pat", None)
            not_ratio = getattr(pat_obj, "not_ratio", None)
            not_dir = getattr(pat_obj, "not_dir", None)
        else:
            design_type = _infer_design_type(name)
            self_wt = 1.0 if design_type == "Dead" and name.upper() == "DEAD" else 0.0
            auto_load = "None" if design_type in {"Wind", "Quake"} else None
            not_base = not_ratio = not_dir = None

        fields = [
            "",
            f"LoadPat={_quote(name)}",
            f"DesignType={_quote(design_type)}",
            f"SelfWtMult={_fmt(self_wt)}",
        ]

        if design_type.lower() == "notional":
            if not_base:
                fields.append(f"NotBasePat={_quote(not_base)}")
            if not_ratio is not None:
                fields.append(f"NotRatio={_fmt(float(not_ratio))}")
            if not_dir:
                fields.append(f"NotDir={_quote(not_dir)}")
        elif auto_load is not None and str(auto_load).strip() != "":
            fields.append(f"AutoLoad={_quote(auto_load)}")
        elif design_type in {"Wind", "Quake"}:
            fields.append("AutoLoad=None")

        lines.append("   ".join(fields))

    return lines


def s2k_frame_distributed_lines(
    frame_loads: Mapping[int, Mapping[Any, Any]],
    *,
    name_of: Callable[[int], str],
    length_of: Callable[[int], float],
    simplify_rel: float = 0.0,
) -> list[str]:
    """
    TABLE: "FRAME LOADS - DISTRIBUTED" bloğunu üretir.
    Değerler s2k dosyasının birim sistemiyle (CurrUnits) aynı olmalıdır.
    """
    lines = ['TABLE:  "FRAME LOADS - DISTRIBUTED"']
    for fid, sets in _unwrap_frame_loads(frame_loads).items():
        name = _quote(name_of(fid))
        length = float(length_of(fid))
        for ls in sets.values():
            code = _resolve_dir_code(ls.load_dir)
            is_local = str(ls.coord_sys).strip().lower() == "local" or code in {"1", "2", "3"}
            coord = "Local" if is_local else "GLOBAL"
            typ = "Moment" if str(ls.force_or_moment).strip().lower().startswith("m") else "Force"
            for a, b, qa, qb in normalize_segments(ls.segments, simplify_rel=simplify_rel):
                lines.append(
                    "   ".join(
                        [
                            "",
                            f"Frame={name}",
                            f"LoadPat={_quote(ls.pattern_name)}",
                            f"CoordSys={coord}",
                            f"Type={typ}",
                            f"Dir={_S2K_DIR[code]}",
                            "DistType=RelDist",
                            f"RelDistA={_fmt(a)}",
                            f"RelDistB={_fmt(b)}",
                            f"AbsDistA={_fmt(a * length)}",
                            f"AbsDistB={_fmt(b * length)}",
                            f"FOverLA={_fmt(qa)}",
                            f"FOverLB={_fmt(qb)}",
                        ]
                    )
                )
    return lines


def s2k_export_lines(
    frame_loads: Mapping[int, Mapping[Any, Any]],
    *,
    name_of: Callable[[int], str],
    length_of: Callable[[int], float],
    load_patterns: Mapping[str, Any] | Iterable[Any] | None = None,
    include_all_patterns: bool = False,
    simplify_rel: float = 0.0,
    program_name: str = "SAP2000",
    version: str = "25.3.1",
    curr_units: str = "N, mm, C",
    include_end_marker: bool = True,
) -> list[str]:
    """
    Dosya başındaki `PROGRAM CONTROL` ile birlikte `LOAD PATTERN DEFINITIONS`
    ve `FRAME LOADS - DISTRIBUTED` tablolarını üretir.
    """
    blocks: list[list[str]] = [
        s2k_program_control_lines(
            program_name=program_name,
            version=version,
            curr_units=curr_units,
        )
    ]

    pat_lines = s2k_load_pattern_lines(
        frame_loads,
        load_patterns=load_patterns,
        include_all_patterns=include_all_patterns,
    )
    if pat_lines:
        blocks.append(pat_lines)

    dist_lines = s2k_frame_distributed_lines(
        frame_loads,
        name_of=name_of,
        length_of=length_of,
        simplify_rel=simplify_rel,
    )
    if len(dist_lines) > 1:
        blocks.append(dist_lines)

    lines: list[str] = []
    for idx, block in enumerate(blocks):
        if idx > 0:
            lines.append("")
        lines.extend(block)

    if include_end_marker:
        lines.append("")
        lines.append("END TABLE DATA")

    return lines


def save_s2k_frame_loads(
    file_path: str | Path,
    frame_loads: Mapping[int, Mapping[Any, Any]],
    *,
    name_of: Callable[[int], str],
    length_of: Callable[[int], float],
    load_patterns: Mapping[str, Any] | Iterable[Any] | None = None,
    include_all_patterns: bool = False,
    simplify_rel: float = 0.0,
    program_name: str = "SAP2000",
    version: str = "25.3.1",
    curr_units: str = "N, mm, C",
    encoding: str = "utf-8",
) -> Path:
    """
    `PROGRAM CONTROL`, `LOAD PATTERN DEFINITIONS` ve `FRAME LOADS - DISTRIBUTED`
    tablolarını SAP2000 .s2k formatında diske kaydeder.
    """
    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = s2k_export_lines(
        frame_loads,
        name_of=name_of,
        length_of=length_of,
        load_patterns=load_patterns,
        include_all_patterns=include_all_patterns,
        simplify_rel=simplify_rel,
        program_name=program_name,
        version=version,
        curr_units=curr_units,
        include_end_marker=True,
    )
    path.write_text("\n".join(lines) + "\n", encoding=encoding)
    return path


# ----------------------------------------------------------------------
# OAPI export
# ----------------------------------------------------------------------
def apply_to_sap(
    sap_model: Any,
    frame_loads: Mapping[int, Mapping[Any, Any]],
    *,
    name_of: Callable[[int], str],
    replace: bool = True,
    simplify_rel: float = 0.0,
) -> list[str]:
    errors: list[str] = []
    for fid, sets in _unwrap_frame_loads(frame_loads).items():
        name = str(name_of(fid))
        seen_keys: set[tuple[str, int]] = set()
        for ls in sets.values():
            code = int(_resolve_dir_code(ls.load_dir))  # 1-3 local, 4-6 global X/Y/Z, 7 gravity
            my_type = 2 if str(ls.force_or_moment).strip().lower().startswith("m") else 1
            csys = "Local" if code <= 3 else "Global"
            pat_key = (str(ls.pattern_name), my_type)
            for a, b, qa, qb in normalize_segments(ls.segments, simplify_rel=simplify_rel):
                do_replace = replace and pat_key not in seen_keys
                ret = sap_model.FrameObj.SetLoadDistributed(
                    name,
                    str(ls.pattern_name),
                    my_type,
                    code,
                    float(a),
                    float(b),
                    float(qa),
                    float(qb),
                    csys,
                    True,
                    do_replace,
                )
                seen_keys.add(pat_key)
                if isinstance(ret, (tuple, list)):
                    ret = ret[-1]
                if ret != 0:
                    errors.append(
                        f"Frame {name} / {ls.pattern_name} / dir {code}: ret={ret} ({a:.4f}-{b:.4f})"
                    )
    return errors