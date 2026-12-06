# ui/panels/stock_panel.py

from imgui_bundle import imgui
from app.settings.categories import Category
from ui.base.panel_base import PanelBase


class StockPanel(PanelBase):
    panel_name = "stock_panel"
    title = "Stock Panel"

    def __init__(self, app=None, **overrides):
        self._tab_fn = overrides.pop("tab", None)
        super().__init__(app=app, **overrides)

    def open(self, tab=None, **kwargs) -> None:
        if tab is not None:
            self._tab_fn = tab
        super().open(**kwargs)

    def draw_content(self) -> None:
        imgui.text_colored(imgui.ImVec4(0.85, 0.85, 0.55, 1.0), "Stock Panel")
        if callable(self._tab_fn):
            self._tab_fn()
    def close(self):
        super().close()

