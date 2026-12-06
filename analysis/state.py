# analysis/state.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from analysis.force_recovery import FrameForceResult
    from analysis.run import AnalysisBundle


@dataclass
class AnalysisState:
    """Analiz panelinin tüm UI-bağımsız durumu.

    UI bu dataclass'ı okur/yazar; controller günceller.
    Serileştirilebilir, test edilebilir.
    """

    bundle: "AnalysisBundle | None" = None
    frame_forces: "dict[str, dict[int, FrameForceResult]]" = field(default_factory=dict)

    selected_static_case: str = ""
    selected_force_case: str = ""
    selected_frame_idx: int = 0

    status: str = ""
    last_error: str = ""
    is_running: bool = False
    elapsed: float = 0.0

    # --- türetilmiş sorgular ---
    @property
    def has_results(self) -> bool:
        return self.bundle is not None and self.bundle.result is not None

    @property
    def static_cases(self) -> list[str]:
        if not self.has_results:
            return []
        return list(self.bundle.result.static_results.keys())

    @property
    def force_cases(self) -> list[str]:
        return list(self.frame_forces.keys())

    def clear_results(self) -> None:
        self.bundle = None
        self.frame_forces = {}
        self.selected_static_case = ""
        self.selected_force_case = ""
        self.selected_frame_idx = 0