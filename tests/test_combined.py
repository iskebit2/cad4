# tests/test_combined.py
from __future__ import annotations
import time
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any

from imgui_bundle import imgui

from app.cad_app import CadApp
import app.commands as cmd
from app.commands.registry import get_registry
from app.services.toolbar_builder import ToolbarBuilder
from tests.test_commands_audit import HeadlessEngineStub
from ui.base.schema_panel import SchemaPanel
from ui.widgets.toolbar import Toolbar

CONTAINER_TYPES = {
    "Project", "MathModel", "Scene", "Grid", "LoadManager",
    "AnalysisManager", "ReportManager", "ProjectInfo",
    "GeneralProjectInfo", "SiteInformation", "ProjectConfig",
}

@dataclass
class TreeItem:
    label: str
    value: Any = None
    children: list["TreeItem"] = field(default_factory=list)
    uid: str = ""
    selected: bool = False
    selectable: bool = True
    lazy_leaf: bool = False   # altına inilmeyen "domain elemanı"

def _is_collection(obj) -> bool:
    return isinstance(obj, (dict, list, tuple, set))


def _is_domain_object(obj) -> bool:
    return is_dataclass(obj) or hasattr(obj, "__dict__")

# ---------------------------------------------------------------- Seçim yönetimi
class TreeSelection:
    """Ağaç düğümleri arasında Ctrl/Shift destekli çoklu seçim."""

    def __init__(self):
        self.selected: list[TreeItem] = []
        self._anchor: TreeItem | None = None
        self._flat: list[TreeItem] = []   # draw sırasında oluşan görünür düğüm sırası

    # Görünür düğümleri (açık olanların child'ları dahil) sırayla topla
    def _visible(self, root: TreeItem) -> list[TreeItem]:
        out: list[TreeItem] = []
        # draw_tree zaten "opened" durumunu biliyor; onu draw içinde toplayacağız.
        return out

    def is_selected(self, item: TreeItem) -> bool:
        return item in self.selected

    def on_click(self, item: TreeItem, *, ctrl: bool, shift: bool) -> bool:
        """Dönüş: seçim değişti mi."""
        if not item.selectable:
            return False

        changed = False
        if shift and self._anchor is not None and self._flat:
            # aralık seçimi — görünür düz listede anchor..item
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
            # tekli seçim
            if len(self.selected) == 1 and self.selected[0] is item:
                return False
            for it in self.selected:
                it.selected = False
            self.selected = [item]
            item.selected = True
            self._anchor = item
            changed = True

        return changed
    
def build_tree(label, obj, uid="root", depth=0, seen=None,
               parent_is_collection: bool = False):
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

    # ★ Kritik kural: parent bir koleksiyonsa ve bu nesne domain elemanıysa
    #   (ve bilinen bir yapısal kap değilse) → yaprak; altına inme.
    lazy_leaf = (
        parent_is_collection
        and _is_domain_object(obj)
        and tname not in CONTAINER_TYPES
    )

    item = TreeItem(label=label, value=obj, uid=uid,
                    selectable=selectable, lazy_leaf=lazy_leaf)

    if lazy_leaf:
        return item   # altına inmiyoruz

    # Koleksiyonlar
    if isinstance(obj, dict):
        for k, v in obj.items():
            item.children.append(build_tree(
                str(k), v, f"{uid}/{k}", depth + 1, seen,
                parent_is_collection=True))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            item.children.append(build_tree(
                f"[{i}]", v, f"{uid}/{i}", depth + 1, seen,
                parent_is_collection=True))
    # Dataclass / __dict__
    elif _is_domain_object(obj):
        seen_names = set()
        if is_dataclass(obj):
            for f in fields(obj):
                seen_names.add(f.name)
                item.children.append(build_tree(
                    f.name, getattr(obj, f.name), f"{uid}/{f.name}",
                    depth + 1, seen, parent_is_collection=False))
        if hasattr(obj, "__dict__"):
            for n, v in vars(obj).items():
                if n in seen_names or n.startswith("_"):
                    continue
                item.children.append(build_tree(
                    n, v, f"{uid}/{n}", depth + 1, seen,
                    parent_is_collection=False))
        for n, attr in vars(type(obj)).items():
            if n.startswith("_") or n in seen_names:
                continue
            if isinstance(attr, property):
                try:
                    v = getattr(obj, n)
                except Exception:
                    continue
                item.children.append(build_tree(
                    n, v, f"{uid}/{n}", depth + 1, seen,
                    parent_is_collection=False))

    return item

def draw_tree(item: TreeItem, sel: "TreeSelection", flat: list[TreeItem]) -> bool:
    changed = False

    # --- Lazy leaf: sadece seçilebilir satır ---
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
            print(f"[tree] click uid={item.uid} type={type(item.value).__name__} "
                  f"total={len(sel.selected)} changed={changed}")
        return changed

    # --- Açılabilir düğüm ---
    flags = imgui.TreeNodeFlags_.span_avail_width
    if item.selected:
        flags |= imgui.TreeNodeFlags_.selected

    opened = imgui.tree_node_ex(f"{item.label}##{item.uid}", flags)
    flat.append(item)

    if imgui.is_item_clicked():
        io = imgui.get_io()
        changed = sel.on_click(item, ctrl=io.key_ctrl, shift=io.key_shift)
        print(f"[tree] click uid={item.uid} type={type(item.value).__name__} "
              f"total={len(sel.selected)} changed={changed}")

    if opened:
        for child in item.children:
            if draw_tree(child, sel, flat):
                changed = True
        imgui.tree_pop()

    return changed


# ---------------------------------------------------------------- Uygulama
def main():
    import glfw
    from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
    from OpenGL.GL import GL_COLOR_BUFFER_BIT, glClear, glClearColor, glViewport
    from assets.themes import _apply_dark_theme, _load_fonts

    app = CadApp()
    app.engine = HeadlessEngineStub(app.current_project)
    app.put_command(cmd.OpenProject(path=r"D:\Program\cad4\examples\model1.cd4"))
    app.tick(0.016)
    proj = app.current_project

    if not glfw.init():
        raise RuntimeError("GLFW başlatılamadı")
    window = glfw.create_window(1400, 800, "Tree + Schema", None, None)
    if not window:
        glfw.terminate()
        raise RuntimeError("GLFW window oluşturulamadı")
    glfw.make_context_current(window)
    glfw.swap_interval(1)

    imgui.create_context()
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.docking_enable
    io.config_windows_move_from_title_bar_only = True

    _load_fonts(font_size=16)
    _apply_dark_theme()
    impl = GlfwRenderer(window)

    tree = build_tree("Project", proj)
    sel = TreeSelection()

    panel = SchemaPanel(app, target=None)   # başlangıçta hedefsiz
    panel.default_width = 560.0
    panel.default_height = 760.0
    panel.default_pos = (820.0, 20.0)

    def _refresh_panel():
        objs = [it.value for it in sel.selected
                if it.selectable and (is_dataclass(it.value) or hasattr(it.value, "__dict__"))]
        uniq, seen_ids = [], set()
        for o in objs:
            if id(o) in seen_ids:
                continue
            seen_ids.add(id(o))
            uniq.append(o)
        panel.bind(uniq, title=f"Özellikler — {len(uniq)} seçili")

    last_time = time.perf_counter()

    reg = app.panel_registry
    cmd_reg = getattr(app, "command_registry", None) or get_registry()
    builder = ToolbarBuilder(
                cmd_registry=cmd_reg,
                panel_registry=reg,
                layout_store=None,
                shortcut_store=None
            )
    
    toolbar = Toolbar(
                put_command=app.put_command,
                builder=builder,
                app_getter=lambda: app,
            )
    
    while not glfw.window_should_close(window):
        now = time.perf_counter()
        dt = now - last_time
        last_time = now

        app.tick(dt)
        glfw.poll_events()
        impl.process_inputs()
        imgui.new_frame()
        ps = app.project_service
        proj = ps.project if ps is not None else None
        if toolbar is not None and proj is not None:
            toolbar.draw(
                model_text=ps.model_text,
                current_unit=proj.unit_system,
                project=proj,
            )
            
        # --- panel kayıt defteri (varsa) ---
        if app.panel_registry is not None:
            for _spec, panel_reg in app.panel_registry.visible_instances():
                panel_reg.draw()

        # --- ağaç penceresi ---
        imgui.set_next_window_pos(imgui.ImVec2(20, 20), imgui.Cond_.first_use_ever)
        imgui.set_next_window_size(imgui.ImVec2(760, 740), imgui.Cond_.first_use_ever)
        if imgui.begin("Project Explorer"):
            flat: list[TreeItem] = []
            sel._flat = flat
            changed = draw_tree(tree, sel, flat)
            if changed:
                _refresh_panel()
        imgui.end()

        # --- şema paneli ---
        panel.draw()

        imgui.render()
        w, h = glfw.get_framebuffer_size(window)
        glViewport(0, 0, w, h)
        glClearColor(0.12, 0.13, 0.15, 1.0)
        glClear(GL_COLOR_BUFFER_BIT)
        impl.render(imgui.get_draw_data())
        glfw.swap_buffers(window)

    impl.shutdown()
    imgui.destroy_context()
    glfw.terminate()


if __name__ == "__main__":
    main()