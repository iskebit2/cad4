from types import SimpleNamespace

import ui.base.panel_base as panel_base_module
import ui.base.schema_panel as schema_panel_module
from ui.base.panel_base import PanelBase
from ui.base.schema_panel import SchemaPanel


def test_base_panel_has_no_implicit_apply_bar_or_draft_api():
    assert not hasattr(PanelBase, "apply")
    assert not hasattr(PanelBase, "_draw_apply_bar")
    assert not hasattr(PanelBase, "uses_draft")


def test_schema_panel_renders_only_its_own_apply_bar(monkeypatch):
    imgui = panel_base_module.imgui
    monkeypatch.setattr(imgui, "set_next_window_size", lambda *_args: None)
    monkeypatch.setattr(imgui, "set_next_window_pos", lambda *_args: None)
    monkeypatch.setattr(imgui, "begin", lambda *_args: (True, True))
    monkeypatch.setattr(imgui, "end", lambda: None)
    monkeypatch.setattr(imgui, "separator", lambda: None)
    monkeypatch.setattr(imgui, "text_disabled", lambda *_args: None)

    bars = []
    monkeypatch.setattr(
        schema_panel_module,
        "draw_apply_bar",
        lambda *_args: bars.append(True),
    )
    panel = SchemaPanel()
    panel.set_target(SimpleNamespace(unique_id=1))

    panel.draw()

    assert bars == [True]
