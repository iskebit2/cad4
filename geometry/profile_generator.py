# geometry/profile_generator.py
from __future__ import annotations
from typing import Any
import numpy as np
from domain.definition import SectionType
from logging_config import CadLogger

logger = CadLogger.get(__name__)


class ProfileGenerator:
    def __init__(self):
        self._generators = {
            SectionType.RECT: self._rect_profile,
            SectionType.CIRCLE: self._circle_profile,
            SectionType.I: self._i_profile,
            SectionType.L: self._l_profile,
            SectionType.T: self._t_profile,
            SectionType.PIPE: self._pipe_profile,
            SectionType.TUBE: self._tube_profile,
            SectionType.BOX: self._tube_profile,
            SectionType.C: self._c_profile,
            SectionType.CHANNEL: self._c_profile,
            SectionType.CUSTOM: self._custom_profile,
            SectionType.SD: self._custom_profile,
        }

    def get_profile(self, section_type: SectionType | str, params: dict | list | None) -> np.ndarray:
        if isinstance(section_type, str):
            try:
                section_type = SectionType(section_type.upper())
            except ValueError:
                section_type = SectionType.RECT

        validated_params = self._validate_params(section_type, params)
        gen = self._generators.get(section_type, self._rect_profile)
        return np.asarray(gen(validated_params), dtype=np.float32)

    def _validate_params(self, section_type: SectionType, params: Any) -> dict:
        if isinstance(params, list):
            p_list = params
            params = {}
            if section_type in (
                SectionType.RECT, SectionType.BOX, SectionType.TUBE,
                SectionType.I, SectionType.T, SectionType.CHANNEL,
            ):
                if len(p_list) >= 2:
                    params["b"], params["h"] = p_list[0], p_list[1]
                if len(p_list) >= 3:
                    params["t"] = p_list[2]
                if len(p_list) >= 4:
                    params["tw"], params["tf"] = p_list[2], p_list[3]
            elif section_type == SectionType.CIRCLE and len(p_list) >= 1:
                params["r"] = p_list[0]
            elif section_type == SectionType.PIPE and len(p_list) >= 2:
                params["ro"], params["ri"] = p_list[0], p_list[1]
            elif section_type in (SectionType.L, SectionType.C):
                if len(p_list) >= 2:
                    params["b"], params["h"] = p_list[0], p_list[1]
                if len(p_list) >= 3:
                    params["t"] = p_list[2]
            elif section_type == SectionType.CUSTOM:
                params["points"] = p_list

        validated = dict(params) if isinstance(params, dict) else {}
        dim_keys = ("b", "h", "t", "tw", "tf", "r", "ro", "ri")

        if section_type in (SectionType.CUSTOM, SectionType.SD):
            for key in dim_keys:
                if key in validated:
                    try:
                        validated[key] = max(1e-6, float(validated[key]))
                    except (TypeError, ValueError):
                        pass
            return validated

        for key in dim_keys:
            if key in validated:
                validated[key] = max(0.1, float(validated[key]))

        if section_type == SectionType.CIRCLE:
            validated.setdefault("r", 50.0)
            validated["n"] = max(3, int(validated.get("n", 16)))
        elif section_type == SectionType.PIPE:
            validated.setdefault("ro", 60.0)
            validated.setdefault("ri", 50.0)
            validated["ri"] = min(validated["ro"] - 0.1, validated["ri"])
            validated["n"] = max(3, int(validated.get("n", 24)))
        elif section_type in (SectionType.I, SectionType.T):
            validated.setdefault("b", 100.0)
            validated.setdefault("h", 200.0)
            validated.setdefault("tw", 10.0)
            validated.setdefault("tf", 14.0)
        elif section_type in (SectionType.C, SectionType.CHANNEL):
            validated.setdefault("b", 80.0)
            validated.setdefault("h", 100.0)
            t_default = validated.get("tw", validated.get("t", 6.0))
            validated.setdefault("t", t_default)
            validated.setdefault("tw", t_default)
            validated.setdefault("tf", t_default)
        elif section_type == SectionType.L:
            validated.setdefault("b", 80.0)
            validated.setdefault("h", 100.0)
            validated.setdefault("t", 8.0)
        elif section_type in (SectionType.TUBE, SectionType.BOX):
            validated.setdefault("b", 100.0)
            validated.setdefault("h", 200.0)
            validated.setdefault("t", 10.0)

        return validated

    def _rect_profile(self, params: dict) -> np.ndarray:
        b = params.get("b", 100.0) * 0.5
        h = params.get("h", 200.0) * 0.5
        return np.array([(-b, -h), (b, -h), (b, h), (-b, h)], dtype=np.float32)

    def _circle_profile(self, params: dict) -> np.ndarray:
        r = params.get("r", 50.0)
        n = params.get("n", 16)
        angles = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False, dtype=np.float32)
        return np.column_stack((r * np.cos(angles), r * np.sin(angles)))

    def _i_profile(self, params: dict) -> np.ndarray:
        hb = params.get("b", 100.0) * 0.5
        hh = params.get("h", 200.0) * 0.5
        htw = params.get("tw", 10.0) * 0.5
        tf = params.get("tf", 14.0)
        return np.array([
            (-hb, hh), (hb, hh), (hb, hh - tf),
            (htw, hh - tf), (htw, -hh + tf), (hb, -hh + tf),
            (hb, -hh), (-hb, -hh), (-hb, -hh + tf),
            (-htw, -hh + tf), (-htw, hh - tf), (-hb, hh - tf),
        ], dtype=np.float32)

    def _l_profile(self, params: dict) -> np.ndarray:
        b = params.get("b", 80.0)
        h = params.get("h", 100.0)
        t = params.get("t", 8.0)
        return np.array([
            (0.0, 0.0), (t, 0.0), (t, h - t),
            (b, h - t), (b, h), (0.0, h),
        ], dtype=np.float32)

    def _t_profile(self, params: dict) -> np.ndarray:
        hb = params.get("b", 120.0) * 0.5
        hh = params.get("h", 150.0) * 0.5
        htw = params.get("tw", 10.0) * 0.5
        tf = params.get("tf", 15.0)
        return np.array([
            (-hb, hh), (hb, hh), (hb, hh - tf),
            (htw, hh - tf), (htw, -hh), (-htw, -hh),
            (-htw, hh - tf), (-hb, hh - tf),
        ], dtype=np.float32)

    def _pipe_profile(self, params: dict) -> np.ndarray:
        ro = params.get("ro", 60.0)
        ri = params.get("ri", 50.0)
        n = params.get("n", 24)
        a_out = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False, dtype=np.float32)
        a_in = np.linspace(2.0 * np.pi, 0.0, n, endpoint=False, dtype=np.float32)
        outer = np.column_stack((ro * np.cos(a_out), ro * np.sin(a_out)))
        inner = np.column_stack((ri * np.cos(a_in), ri * np.sin(a_in)))
        return np.vstack((outer, inner))

    def _tube_profile(self, params: dict) -> np.ndarray:
        hb = params.get("b", 100.0) * 0.5
        hh = params.get("h", 200.0) * 0.5
        t = params.get("t", 10.0)
        return np.array([
            (-hb, -hh), (hb, -hh), (hb, hh), (-hb, hh),
            (-hb + t, -hh + t), (-hb + t, hh - t),
            (hb - t, hh - t), (hb - t, -hh + t),
        ], dtype=np.float32)

    def _c_profile(self, params: dict) -> np.ndarray:
        hb = params.get("b", 80.0) * 0.5
        hh = params.get("h", 100.0) * 0.5
        tw = params.get("tw", params.get("t", 6.0))
        tf = params.get("tf", tw)
        return np.array([
            (-hb, -hh), (hb, -hh), (hb, -hh + tf),
            (-hb + tw, -hh + tf), (-hb + tw, hh - tf),
            (hb, hh - tf), (hb, hh), (-hb, hh),
        ], dtype=np.float32)

    def _custom_profile(self, params: dict) -> np.ndarray:
        sd = params.get("sd_section")
        if sd is not None and getattr(sd, "shapes", None):
            poly = next(
                (s for s in sd.shapes if getattr(s, "shape_kind", "") == "Polygon" and len(s.points) >= 3),
                None,
            )
            if poly is not None:
                return np.array([(float(p.x), float(p.y)) for p in poly.points], dtype=np.float32)

        h = params.get("h")
        b = params.get("b")
        if h and b:
            hf, bf = float(h) * 0.5, float(b) * 0.5
            if hf > 0.0 and bf > 0.0:
                return np.array([(-bf, -hf), (bf, -hf), (bf, hf), (-bf, hf)], dtype=np.float32)

        if params.get("points"):
            return np.asarray(params["points"], dtype=np.float32)

        return np.array([(-50.0, -50.0), (50.0, -50.0), (50.0, 50.0), (-50.0, 50.0)], dtype=np.float32)

    def get_profile_info(self, profile: np.ndarray) -> dict:
        return {
            "area": get_profile_area(profile),
            "centroid": get_profile_centroid(profile),
            "bounds": get_profile_bounds(profile),
            "point_count": len(profile),
        }


def get_profile_area(profile: np.ndarray) -> float:
    if len(profile) < 3:
        return 0.0
    x, y = profile[:, 0], profile[:, 1]
    return float(0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def get_profile_centroid(profile: np.ndarray) -> tuple[float, float]:
    if len(profile) < 3:
        return (0.0, 0.0)
    x, y = profile[:, 0], profile[:, 1]
    x_next, y_next = np.roll(x, -1), np.roll(y, -1)
    cross = x * y_next - x_next * y
    signed_area = 0.5 * float(np.sum(cross))
    if abs(signed_area) < 1e-10:
        return (float(np.mean(x)), float(np.mean(y)))
    cx = float(np.sum((x + x_next) * cross)) / (6.0 * signed_area)
    cy = float(np.sum((y + y_next) * cross)) / (6.0 * signed_area)
    return (cx, cy)


def get_profile_bounds(profile: np.ndarray) -> tuple[float, float, float, float]:
    return (
        float(np.min(profile[:, 0])),
        float(np.max(profile[:, 0])),
        float(np.min(profile[:, 1])),
        float(np.max(profile[:, 1])),
    )