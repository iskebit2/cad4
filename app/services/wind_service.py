# app/services/wind_service.py
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.cad_app import CadApp


class WindService:
    def __init__(self, app: "CadApp"):
        self.app = app
        self.manager = None

    def attach(self, manager) -> None:
        self.manager = manager

    def state(self) -> dict:
        return self.manager.wind_state() if self.manager else {}

    def run(self) -> str | None:
        """Rüzgar analizini kuyruğa atar (asenkron).
        Senkron tamamlanmadığı için key dönmez; tamamlanma
        WindManager.process_queue -> notify_done -> UI zinciriyle gelir."""
        if self.manager is None:
            return None
        self.manager.run_wind()
        return None

    def select_direction(self, w_dir) -> None:
        if self.manager:
            self.manager.select_wind_direction(w_dir)

    def reset_zone_override(self, polygon_id: int | None = None) -> None:
        if self.manager is not None and hasattr(self.manager, "reset_zone_override"):
            self.manager.reset_zone_override(polygon_id)

    # ------------------------------------------------------------------
    # Tamamlanma bildirimi (WindManager -> buraya)
    # ------------------------------------------------------------------
    def notify_done(self, key: str) -> None:
        ui = getattr(self.app, "ui", None)
        if ui is not None and hasattr(ui, "on_wind_analysis_done"):
            ui.on_wind_analysis_done(key)