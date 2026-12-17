# ui/helpers/catalog.py
from ui.helpers.schemas.base_schema import _resolve_app_project


class CatalogAdapter:
    def __init__(self, app):
        self.app = app

    @property
    def _project(self):
        return _resolve_app_project(self.app)

    def _keys(self, attr: str) -> list[str]:
        cat = getattr(self._project, attr, None)
        return sorted(cat.keys()) if cat else []

    def _item(self, attr: str, name: str):
        cat = getattr(self._project, attr, None)
        return cat.get(name) if cat else None

    def list_sections(self) -> list[str]:      return self._keys("sections")
    def get_section(self, name: str):          return self._item("sections", name)
    def list_area_sections(self) -> list[str]: return self._keys("area_sections")
    def get_area_section(self, name: str):     return self._item("area_sections", name)
    def list_materials(self) -> list[str]:     return self._keys("materials")
    def get_material(self, name: str):         return self._item("materials", name)
    def list_link_props(self) -> list[str]:    return self._keys("link_props")
    def get_link_prop(self, name: str):        return self._item("link_props", name)