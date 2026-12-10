# app/services/panel_registry.py
from __future__ import annotations

import inspect
from typing import Any

from app.settings.categories import Category
from logging_config import CadLogger
from ui.helpers.panel_specs import PANELS, PanelSpec

logger = CadLogger.get(__name__)


class PanelRegistry:
    def __init__(self, app=None) -> None:
        self.app = app
        self._by_name: dict[str, PanelSpec] = {}
        self._instances: dict[str, Any] = {}
        self._by_category: dict[Category, list[str]] = {}
        self._broken: dict[str, str] = {}
        if app is not None:
            self.load_from_specs(PANELS)
            # self._register_builtin_panels()
    @staticmethod
    def _create_instance(cls: type, app) -> Any:
        sig = inspect.signature(cls.__init__)
        if "app" in sig.parameters:
            return cls(app=app)
        return cls()

    # def _register_builtin_panels(self):
    #     from ui.inspector.polygon_tabs_panels import (
    #             FrameAssocPanel, AssignLoadPanel, LoadManagerPanel,
    #             WindZonesPanel, FrameTransferPanelTab, GeometryPanel,
    #         )
    #     spec = PanelSpec(
    #             cls=FrameAssocPanel,
    #             name="frame_assoc_panel",
    #             title="Frame Assoc Panel",
    #             category=Category.MANAGEMENT,
    #             icon="area_to_frame",
    #             context=("project", "engine"),
    #             order=80,
    #         )
    #     instance = self._create_instance(spec.cls, self.app)
    #     self.register(spec, instance)
        
        
    def load_from_specs(self, specs: list[PanelSpec]) -> None:
        for spec in sorted(specs, key=lambda s: s.order):
            instance = self._create_instance(spec.cls, self.app)
            self.register(spec, instance)

    def register(self, spec: PanelSpec, instance: Any | None = None) -> None:
        name = spec.name
        previous = self._by_name.get(name)
        if previous is not None:
            names = self._by_category.get(previous.category, [])
            if name in names:
                names.remove(name)

        self._by_name[name] = spec
        names = self._by_category.setdefault(spec.category, [])
        if name not in names:
            names.append(name)
        names.sort(key=lambda n: self._by_name[n].order)

        self._broken.pop(name, None)
        if instance is not None:
            self._instances[name] = instance

    def get(self, name: str) -> PanelSpec | None:
        return self._by_name.get(name)

    def instance(self, name: str) -> Any | None:
        return self._instances.get(name)

    def open(self, name: str, **kwargs: Any) -> bool:
        inst = self._instances.get(name)
        if inst is None:
            return False
        if (
            self.app is not None
            and getattr(self.app, "ui", None) is not None
            and hasattr(self.app.ui, "prepare_panel")
        ):
            self.app.ui.prepare_panel(name, inst)

        open_fn = getattr(inst, "open", None)
        if callable(open_fn):
            sig = inspect.signature(open_fn)
            accepts_kwargs = any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in sig.parameters.values()
            )
            if accepts_kwargs:
                open_fn(**kwargs)
            else:
                accepted = {k: v for k, v in kwargs.items() if k in sig.parameters}
                open_fn(**accepted)
                for k, v in kwargs.items():
                    if k not in accepted:
                        setattr(inst, k, v)
        else:
            for k, v in kwargs.items():
                setattr(inst, k, v)
            inst.visible = True
        return True

    def close(self, name: str) -> bool:
        inst = self._instances.get(name)
        if inst is None:
            return False
        inst.close()
        return True

    def toggle(self, name: str) -> bool | None:
        inst = self._instances.get(name)
        if inst is None:
            return None
        if getattr(inst, "visible", False):
            self.close(name)
            return False
        self.open(name)
        return True

    def all(self) -> list[PanelSpec]:
        return sorted(self._by_name.values(), key=lambda s: s.order)

    def all_instances(self) -> list[tuple[PanelSpec, Any]]:
        return [
            (spec, self._instances[spec.name])
            for spec in self.all()
            if spec.name in self._instances
        ]

    def broken(self) -> dict[str, str]:
        return dict(self._broken)

    def is_visible(self, name: str) -> bool:
        instance = self._instances.get(name)
        return bool(getattr(instance, "visible", False)) if instance is not None else False

    def visible(self) -> list[PanelSpec]:
        return [spec for spec in self.all() if self.is_visible(spec.name)]

    def visible_instances(self) -> list[tuple[PanelSpec, Any]]:
        return [
            (spec, instance)
            for spec, instance in self.all_instances()
            if getattr(instance, "visible", False)
        ]

    def categories(self) -> dict[Category, list[str]]:
        return {category: list(names) for category, names in self._by_category.items()}

    def by_category(self, category: Category) -> list[PanelSpec]:
        return [
            self._by_name[name]
            for name in self._by_category.get(category, [])
            if name in self._by_name
        ]