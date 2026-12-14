# core/tools_registry.py
from __future__ import annotations
from typing import Callable
from tools.volume_edit_tool import VolumeEditTool
from app.commands.edit_controller import EditController
from core.marquee_selector import MarqueeSelector
from core.selection_manager import SelectionManager
from core.selection_policy import SelectionPolicy
from render.snapsquare import SnapSquareRenderer
from tools.viewport_creation_tool import ViewportCreationTool



class ToolsRegistry:
    def __init__(self, engine= None, sel_mgr: SelectionManager | None = None) -> None:
        self.engine = engine
        self.sel_policy = None
        self.sel_mgr = sel_mgr
        self.marquee = None
        self.edit = None
        self.draw_mgr = None
        self.viewport_create_tool = None
        self.snap = None

        self._factory_sel_policy: Callable = SelectionPolicy
        self._factory_sel_mgr: Callable = SelectionManager
        self._factory_marquee: Callable = MarqueeSelector
        self._factory_edit: Callable = EditController
        self._factory_viewport_create_tool: Callable = ViewportCreationTool
        self._factory_snap: Callable = SnapSquareRenderer

    def build(self) -> None:
        eng = self.engine
        self.sel_policy = self._factory_sel_policy(eng.input)
        if self.sel_mgr is None:
            self.sel_mgr = self._factory_sel_mgr()
        self.marquee = self._factory_marquee(eng, self.sel_mgr, self.sel_policy)
        self.edit = self._factory_edit(eng)
        self.viewport_create_tool = self._factory_viewport_create_tool(eng)
        eng.input.register(self.viewport_create_tool)
        if self.draw_mgr is not None:
            eng.input.register(self.draw_mgr)
        self.snap = self._factory_snap()
        self.volume_edit_tool = VolumeEditTool(eng)
        eng.input.register(self.volume_edit_tool)

        for h in eng.input._handlers:
            print(type(h).__name__, h.is_active)
    def tick(self) -> None:
        pass