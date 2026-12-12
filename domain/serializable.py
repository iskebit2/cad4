# domain/serializable.py
from enum import Enum
import dataclasses
from typing import Any
import numpy as np


def encode_value(val: Any) -> Any:
    """Domain alanlarını sade JSON uyumlu Python değerlerine çevirir."""
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, Enum):
        return {"__enum__": f"{type(val).__name__}.{val.name}", "value": val.value}
    if isinstance(val, np.ndarray):
        return {"__ndarray__": val.tolist()}
    if isinstance(val, tuple):
        return {"__tuple__": [encode_value(v) for v in val]}
    if isinstance(val, set):
        return {"__set__": [encode_value(v) for v in val]}
    if isinstance(val, list):
        return [encode_value(v) for v in val]
    if isinstance(val, dict):
        return {str(k): encode_value(v) for k, v in val.items()}
    if hasattr(val, "to_dict") and callable(val.to_dict):
        return val.to_dict()
    if dataclasses.is_dataclass(val):
        data = {"__type__": type(val).__name__}
        for f in dataclasses.fields(val):
            data[f.name] = encode_value(getattr(val, f.name))
        return data
    return val