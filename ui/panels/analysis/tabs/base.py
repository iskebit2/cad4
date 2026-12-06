# ui/panels/analysis/tabs/base.py
from __future__ import annotations

from typing import Protocol

from analysis.state import AnalysisState


class Tab(Protocol):
    title: str
    default_open: bool

    def __init__(self, state: AnalysisState) -> None: ...
    def is_available(self) -> bool: ...
    def draw(self) -> None: ...