# ui/panels/tree_panel.py
from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any

from imgui_bundle import imgui

import app.commands as cmd
from app.settings.categories import Category
from core.selection_policy import SelectionMode
from ui.base.panel_base import PanelBase


# ---------------------------------------------------------------- Sabitler
CONTAINER_TYPES = {
    "Project", "MathModel", "Scene", "Grid", "LoadManager",
    "AnalysisManager", "ReportManager", "ProjectInfo",
    "GeneralProjectInfo", "SiteInformation", "ProjectConfig",
}

MAX_VISIBLE_PER_COLLECTION = 500   # büyük koleksiyonlarda UI donmasını önle


# ---------------------------------------------------------------- Ağaç modeli
@dataclass
class TreeItem:
    label: str
    value: Any = None
    children: list["TreeItem"] = field(default_factory=list)
    uid: str = ""
    selected: bool = False
    selectable: bool = True
    lazy_leaf: bool = False


def _is_domain_object(obj) -> bool:
    return is_dataclass(obj) or hasattr(obj, "__dict__")


def _is_scene_or_math_element(obj) -> bool:
    """SelectionManager tarafından takip edilen sahne / math_model elemanı mı?"""
    tname = type(obj).__name__
    if tname in ("StoryDefinition", "Grid", "Plane", "Axis", "ObliqueAxis"):
        return False
    return hasattr(obj, "unique_id")


def _format_tree_label(key_label: str, obj: Any) -> str:
    if obj is None:
        return key_label
    tname = type(obj).__name__
    if tname == "StoryDefinition":
        elev = float(getattr(obj, "elevation", 0.0))
        h = float(getattr(obj, "height", 0.0))
        return f"{obj.name or key_label} (Z={elev:g}, H={h:g})"
    if tname == "Plane":
        return f"{obj.name or key_label} [-{getattr(obj, 'depth_minus', 0):g}, +{getattr(obj, 'depth_plus', 0):g}]"
    return key_label


# ---------------------------------------------------------------- Seçim yönetimi
class TreeSelection:
    """Ağaç düğümleri arasında Ctrl/Shift destekli çoklu seçim."""

    def __init__(self):
        self.selected: list[TreeItem] = []
        self._anchor: TreeItem | None = None
        self._flat: list[TreeItem] = []

    def is_selected(self, item: TreeItem) -> bool:
        return item in self.selected

    def clear(self) -> None:
        for it in self.selected:
            it.selected = False
        self.selected.clear()
        self._anchor = None

    def on_click(self, item: TreeItem, *, ctrl: bool, shift: bool) -> bool:
        if not item.selectable:
            return False

        changed = False
        if shift and self._anchor is not None and self._flat:
            try:
                i0 = self._flat.index(self._anchor)
                i1 = self._flat.index(item)
            except ValueError:
                i0 = i1 = None
            if i0 is not None and i1 is not None:
                lo, hi = sorted((i0, i1))
                new_sel = [it for it in self._flat[lo:hi + 1] if it.selectable]
                if not ctrl:
                    for it in self.selected:
                        it.selected = False
                    self.selected = []
                for it in new_sel:
                    if it not in self.selected:
                        self.selected.append(it)
                        it.selected = True
                        changed = True
        elif ctrl:
            if item in self.selected:
                self.selected.remove(item)
                item.selected = False
            else:
                self.selected.append(item)
                item.selected = True
            changed = True
            self._anchor = item
        else:
            if len(self.selected) == 1 and self.selected[0] is item:
                return False
            for it in self.selected:
                it.selected = False
            self.selected = [item]
            item.selected = True
            self._anchor = item
            changed = True
        return changed


# ---------------------------------------------------------------- Ağaç üretimi
def build_tree(label, obj, uid="root", depth=0, seen=None,
               parent_is_collection: bool = False,
               filter_text: str = "") -> TreeItem:
    if seen is None:
        seen = set()

    if obj is None or isinstance(obj, (str, int, float, bool, bytes)):
        return TreeItem(label=label, value=obj, uid=uid, selectable=False)

    oid = id(obj)
    if oid in seen:
        return TreeItem(label=f"{label} ↩", value=f"<ref {type(obj).__name__}>",
                        uid=uid, selectable=False)
    if depth > 12:
        return TreeItem(label=label, value="<max depth>", uid=uid, selectable=False)

    seen.add(oid)
    tname = type(obj).__name__
    selectable = _is_domain_object(obj)

    lazy_leaf = (
        parent_is_collection
        and _is_domain_object(obj)
        and tname not in CONTAINER_TYPES
    )

    display_label = _format_tree_label(label, obj)
    item = TreeItem(label=display_label, value=obj, uid=uid,
                    selectable=selectable, lazy_leaf=lazy_leaf)

    if lazy_leaf:
        return item

    if isinstance(obj, dict):
        items = list(obj.items())
        if len(items) > MAX_VISIBLE_PER_COLLECTION:
            items = items[:MAX_VISIBLE_PER_COLLECTION]
            item.children.append(TreeItem(
                label=f"… {len(obj) - MAX_VISIBLE_PER_COLLECTION} daha",
                uid=f"{uid}/__more__", selectable=False))
        for k, v in items:
            item.children.append(build_tree(
                str(k), v, f"{uid}/{k}", depth + 1, seen,
                parent_is_collection=True, filter_text=filter_text))
    elif isinstance(obj, (list, tuple)):
        items = list(obj)
        if len(items) > MAX_VISIBLE_PER_COLLECTION:
            items = items[:MAX_VISIBLE_PER_COLLECTION]
            item.children.append(TreeItem(
                label=f"… {len(obj) - MAX_VISIBLE_PER_COLLECTION} daha",
                uid=f"{uid}/__more__", selectable=False))
        for i, v in enumerate(items):
            item.children.append(build_tree(
                f"[{i}]", v, f"{uid}/{i}", depth + 1, seen,
                parent_is_collection=True, filter_text=filter_text))
    elif _is_domain_object(obj):
        seen_names = set()
        if is_dataclass(obj):
            for f in fields(obj):
                seen_names.add(f.name)
                # Grid içindeki devasa axes listesini ağaçta boğmamak için atla
                if tname == "Grid" and f.name == "axes":
                    continue
                try:
                    value = getattr(obj, f.name)
                except AttributeError:
                    continue
                item.children.append(build_tree(
                    f.name, value, f"{uid}/{f.name}",
                    depth + 1, seen, parent_is_collection=False,
                    filter_text=filter_text))
        if hasattr(obj, "__dict__"):
            for n, v in vars(obj).items():
                if n in seen_names or n.startswith("_"):
                    continue
                item.children.append(build_tree(
                    n, v, f"{uid}/{n}", depth + 1, seen,
                    parent_is_collection=False, filter_text=filter_text))
        for n, attr in vars(type(obj)).items():
            if n.startswith("_") or n in seen_names:
                continue
            if tname == "Grid" and n == "axes":
                continue
            if isinstance(attr, property):
                try:
                    v = getattr(obj, n)
                except Exception:
                    continue
                item.children.append(build_tree(
                    n, v, f"{uid}/{n}", depth + 1, seen,
                    parent_is_collection=False, filter_text=filter_text))

    # Filtre: bu düğümün kendisi eşleşmiyorsa ve çocukları da eşleşmiyorsa
    # çocukları buda (yalnızca lazy_leaf olmayan düğümlerde).
    if filter_text and not item.lazy_leaf:
        ft = filter_text.lower()
        self_match = ft in item.label.lower() or ft in item.uid.lower()
        if not self_match:
            item.children = [
                c for c in item.children
                if ft in c.label.lower() or ft in c.uid.lower() or c.children
            ]

    return item


def _collect_app_planes(app) -> dict[str, Any]:
    """app.plane_service / engine üzerindeki Plane nesnelerini toplar."""
    out: dict[str, Any] = {}
    if app is None:
        return out
    for owner in (
        getattr(app, "plane_service", None),
        getattr(app, "engine", None),
        getattr(getattr(app, "engine", None), "scene", None),
    ):
        if owner is None:
            continue
        pool = getattr(owner, "planes", None)
        if isinstance(pool, dict):
            for k, pl in pool.items():
                name = getattr(pl, "name", None) or str(k)
                out[name] = pl
        elif isinstance(pool, (list, tuple)):
            for i, pl in enumerate(pool):
                name = getattr(pl, "name", None) or f"Plane_{i}"
                out[name] = pl
    return out


# ---------------------------------------------------------------- Ağaç çizimi
def draw_tree(item: TreeItem, sel: TreeSelection,
              flat: list[TreeItem], filter_text: str = "") -> bool:
    changed = False

    # Lazy leaf: sadece seçilebilir satır
    if not item.children:
        label = f"→ {item.label}" if item.lazy_leaf and item.selectable else item.label
        clicked, _ = imgui.selectable(
            f"{label}##{item.uid}",
            item.selected,
            imgui.SelectableFlags_.span_all_columns,
        )
        flat.append(item)
        if clicked:
            io = imgui.get_io()
            changed = sel.on_click(item, ctrl=io.key_ctrl, shift=io.key_shift)
        return changed

    flags = imgui.TreeNodeFlags_.span_avail_width
    if item.selected:
        flags |= imgui.TreeNodeFlags_.selected

    opened = imgui.tree_node_ex(f"{item.label}##{item.uid}", flags)
    flat.append(item)

    if imgui.is_item_clicked():
        io = imgui.get_io()
        changed = sel.on_click(item, ctrl=io.key_ctrl, shift=io.key_shift)

    if opened:
        for child in item.children:
            if draw_tree(child, sel, flat, filter_text=filter_text):
                changed = True
        imgui.tree_pop()

    return changed


# ---------------------------------------------------------------- Panel
class TreePanel(PanelBase):
    panel_name = "tree_panel"
    title = "Project Explorer"
    category = Category.TOOLS
    context = ("project",)

    default_width = 760.0
    default_height = 740.0
    default_pos = (20.0, 20.0)

    def __init__(self, app=None, **overrides):
        super().__init__(app=app, **overrides)
        self._root: TreeItem | None = None
        self._project_id: int | None = None
        self._sel = TreeSelection()
        self._filter_text: str = ""
        self._dirty_bind: bool = False

    # -------------------------------------------------------------- helpers
    @property
    def _project(self):
        return getattr(self.app, "current_project", None) if self.app else None

    def _rebuild_tree(self) -> None:
        proj = self._project
        if proj is None:
            self._root = None
            self._project_id = None
            return
        seen: set[int] = set()
        root = build_tree("Project", proj, seen=seen, filter_text=self._filter_text)

        # Plane nesneleri app.plane_service altındaysa ağaca ekle
        planes = _collect_app_planes(self.app)
        if planes and not any(c.uid == "root/planes" for c in root.children):
            planes_node = build_tree(
                "planes", planes, uid="root/planes", depth=1,
                seen=seen, parent_is_collection=False,
                filter_text=self._filter_text,
            )
            # stories / grid yanına, üst sıralara yerleştir
            insert_idx = 0
            for idx, ch in enumerate(root.children):
                if ch.uid in ("root/stories", "root/grid"):
                    insert_idx = idx + 1
            root.children.insert(insert_idx, planes_node)

        self._root = root
        self._project_id = id(proj)
        self._sel.clear()

    def _refresh_panel(self):
        objs = [it.value for it in self._sel.selected
                if it.selectable and _is_domain_object(it.value)]
        uniq, seen_ids = [], set()
        for o in objs:
            if id(o) in seen_ids:
                continue
            seen_ids.add(id(o))
            uniq.append(o)

        if not uniq:
            return

        # 1) Sahne / MathModel elemanları -> mevcut sel_mgr akışı (SchemaPanel otomatik dinler)
        scene_els = [o for o in uniq if _is_scene_or_math_element(o)]
        if scene_els:
            eng = getattr(self.app, "engine", None) if self.app else None
            sm = getattr(eng, "sel_mgr", None) if eng else None
            if sm is not None:
                sm.select_multiple(scene_els, mode=SelectionMode.REPLACE)
            return

        # 2) Sahne dışı domain nesneleri (StoryDefinition, Grid, Plane, Material, Section, LoadCase...)
        # Mevcut SchemaPanel'i doğrudan OpenPanel komutuyla hedefe bağla
        if self.app is not None and hasattr(self.app, "put_command"):
            target = uniq[0] if len(uniq) == 1 else uniq
            title = (
                getattr(uniq[0], "name", None)
                or getattr(uniq[0], "label", None)
                or type(uniq[0]).__name__
            )
            self.app.put_command(
                cmd.OpenPanel(
                    name="schema_panel",
                    kwargs={
                        "target": target,
                        "title": f"Özellikler: {title}",
                        "live": False,
                    },
                )
            )

    def _draw_toolbar(self) -> None:
        if imgui.button("Yenile"):
            self._rebuild_tree()
            self._dirty_bind = True
        imgui.same_line()
        if imgui.button("Seçimi Temizle"):
            self._sel.clear()
            self._dirty_bind = True
        imgui.same_line()
        imgui.set_next_item_width(280)
        changed, new_filter = imgui.input_text_with_hint(
            "##filter", "Ara (uid / label)", self._filter_text
        )
        if changed:
            self._filter_text = new_filter
            self._rebuild_tree()
            self._dirty_bind = True

    # -------------------------------------------------------------- PanelBase
    def open(self, **kwargs) -> None:
        super().open(**kwargs)
        self._rebuild_tree()
        self._dirty_bind = True

    def close(self) -> None:
        super().close()

    def draw_content(self) -> None:
        proj = self._project
        if proj is None:
            imgui.text_colored(imgui.ImVec4(1, 0.5, 0.5, 1.0), "Proje yok.")
            return

        if self._root is None or self._project_id != id(proj):
            self._rebuild_tree()
            self._dirty_bind = True

        if self._dirty_bind:
            self._dirty_bind = False
            self._refresh_panel()

        self._draw_toolbar()
        imgui.separator()

        flat: list[TreeItem] = []
        self._sel._flat = flat
        imgui.begin_child("tree_scroll", imgui.ImVec2(0, 0),
                          imgui.ChildFlags_.borders)
        try:
            if self._root is not None:
                if draw_tree(self._root, self._sel, flat,
                             filter_text=self._filter_text):
                    self._dirty_bind = True
        finally:
            imgui.end_child()

        if self._dirty_bind:
            self._dirty_bind = False
            self._refresh_panel()