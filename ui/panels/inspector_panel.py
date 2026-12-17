# ui/panels/inspector_panel.py
from __future__ import annotations

from typing import Any, Callable

from imgui_bundle import imgui

from app.settings.categories import Category
from ui.base.panel_base import PanelBase
from ui.helpers.schemas import schema_for
from ui.helpers.schemas.base_schema import generic_schema_for


class InspectorPanel(PanelBase):
    panel_name = "inspector_panel"
    title = "Inspector"
    category = Category.MANAGEMENT
    quick = True
    menu_label = "Inspector"
    icon = "settings"
    shortcut = "F10"

    width = 380
    height = 720
    pos_first_use = (880.0, 60.0)

    uses_draft = True
    show_apply_bar = True

    def __init__(
        self,
        app: Any = None,
        viewport_getter: Callable[[], Any] | None = None,
        **overrides: Any,
    ) -> None:
        super().__init__(app=app, **overrides)
        self.catalog: Any = None
        self._selection: list[Any] = []
        self._chosen_type: str | None = None
        self._last_vp_id: int = 0
        self._viewport_getter = viewport_getter or self._default_viewport_getter
        self.visible = True

    def _default_viewport_getter(self) -> Any:
        if self.app is None:
            return None
        for attr in ("viewport", "active_viewport"):
            vp = getattr(self.app, attr, None)
            if vp is not None:
                return vp
        vm = getattr(self.app, "viewport_manager", None) or getattr(self.app, "view_manager", None)
        if vm is not None:
            for attr in ("active", "active_viewport", "viewport", "current"):
                vp = getattr(vm, attr, None)
                if vp is not None:
                    return vp
        eng = getattr(self.app, "engine", None)
        return getattr(eng, "viewport", None) if eng is not None else None

    def set_catalog(self, catalog: Any) -> None:
        self.catalog = catalog

    def set_selection(self, selected: list[Any]) -> None:
        items = [e for e in (selected or []) if e is not None]
        ids = tuple(getattr(e, "unique_id", id(e)) for e in items)
        old = tuple(getattr(e, "unique_id", id(e)) for e in self._selection)
        if ids != old:
            self.policy.clear()
            self._chosen_type = None
        
        self._selection = items

    # ------------------------------------------------------------------
    # İçerik Çizimi (Apply/Revert barı PanelBase tarafından çizilir)
    # ------------------------------------------------------------------
    def draw_content(self) -> None:
        if not self._selection:
            self._draw_viewport()
        else:
            self._draw_elements()

    def _draw_viewport(self) -> None:
        vp = self._viewport_getter()
        if vp is None:
            imgui.text_disabled("Seçim yok — viewport bulunamadı")
            return

        vp_id = id(vp)
        if vp_id != self._last_vp_id:
            if self._last_vp_id != 0:
                self.policy.clear()
            self._last_vp_id = vp_id

        imgui.text_disabled(f"Viewport — {getattr(vp, 'name', type(vp).__name__)}")
        imgui.separator()
        self._render_schema(vp, schema_for("Viewport", vp))

    def _draw_elements(self) -> None:
        grouped: dict[str, list[Any]] = {}
        for el in self._selection:
            grouped.setdefault(type(el).__name__, []).append(el)

        if len(grouped) > 1:
            keys = list(grouped.keys())
            cur = self._chosen_type if self._chosen_type in grouped else keys[0]
            changed, sel = imgui.combo("Düzenlenecek tip", keys.index(cur), keys)
            if changed:
                self._chosen_type = keys[sel]
                self.policy.clear()

        tkey = (
            self._chosen_type
            if (len(grouped) > 1 and self._chosen_type in grouped)
            else next(iter(grouped))
        )
        elements = grouped[tkey]
        imgui.text_disabled(f"{tkey} — {len(elements)} element")
        imgui.separator()

        schema = schema_for(tkey, elements[0]) or generic_schema_for(elements[0])
        self._render_schema(elements, schema)

    def _active_targets(self) -> Any:
        if self._selection:
            return self._selection
        return self._viewport_getter()