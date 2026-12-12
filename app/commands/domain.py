# app/commands/domain.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, factory
from app.settings.categories import Category
from data.enums import SectionFilterMode
from domain.definition import StoryDefinition
from domain.grid import Grid, ObliqueAxis
from domain.plane import Plane


# ============================================================================
# STORY KOMUTLARI
# ============================================================================
@dataclass
class AddStory:
    name: str = ""
    elevation: float = 0.0
    height: float = 3000.0
    is_master: bool = False
    similar_to: str = "None"
    splice_story: bool = False
    splice_height: float = 0.0
    is_roof: bool = False
    is_mezzanine: bool = False
    is_basement: bool = False
    section_cut_name: str = ""
    diaphragm_name: str = ""
    sync_grid: bool = True


@dataclass
class RemoveStory:
    name: str = ""
    sync_grid: bool = True


@dataclass
class UpdateStory:
    name: str = ""
    changes: dict[str, Any] = field(default_factory=dict)
    new_name: str | None = None
    sync_grid: bool = True


@dataclass
class SyncStoriesToGrid:
    include_section_cuts: bool = True
    z_offset: float = 10.0


@dataclass
class AssignElementStories:
    overwrite: bool = False


# ============================================================================
# GRID KOMUTLARI
# ============================================================================
@dataclass
class SetGridCoords:
    x_coords: list[float] | None = None
    y_coords: list[float] | None = None
    z_coords: list[float] | None = None
    x_labels: list[str] | None = None
    y_labels: list[str] | None = None
    z_labels: list[str] | None = None


@dataclass
class AddGridLine:
    axis: str = "x"          # "x" | "y" | "z"
    ordinate: float = 0.0
    label: str = ""


@dataclass
class RemoveGridLine:
    axis: str = "x"          # "x" | "y" | "z"
    index: int | None = None
    ordinate: float | None = None


@dataclass
class AddObliqueAxis:
    name: str = ""
    p1: tuple[float, float] = (0.0, 0.0)
    p2: tuple[float, float] = (0.0, 0.0)
    color: tuple[float, float, float] = (0.85, 0.65, 0.12)


@dataclass
class RemoveObliqueAxis:
    name: str = ""


# ============================================================================
# PLANE KOMUTLARI
# ============================================================================
@dataclass
class CreatePlane:
    name: str = ""
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)
    normal: tuple[float, float, float] = (0.0, 0.0, 1.0)
    u: tuple[float, float, float] | None = None
    v: tuple[float, float, float] | None = None
    u_min: float | None = None
    u_max: float | None = None
    v_min: float | None = None
    v_max: float | None = None
    depth_minus: float = 500.0
    depth_plus: float = 500.0
    filter_mode: str = "intersect"
    activate: bool = True


@dataclass
class CreatePlaneFromAxis:
    axis: str = "z"          # "x" | "y" | "z"
    offset: float = 0.0
    name: str = ""
    depth_minus: float = 500.0
    depth_plus: float = 500.0
    activate: bool = True


@dataclass
class CreatePlaneFromStory:
    story_name: str = ""
    top_margin: float = 200.0
    bottom_margin: float = 100.0
    activate: bool = True


@dataclass
class RemovePlane:
    plane_id: str = ""
    name: str = ""


@dataclass
class ActivatePlane:
    plane_id: str = ""
    name: str = ""


@dataclass
class SetPlaneFilterMode:
    plane_id: str = ""
    mode: str = "intersect"  # "intersect" | "strict" | "clip"


# ============================================================================
# YARDIMCILAR
# ============================================================================
def _sync_grid_with_stories(project) -> None:
    if project is None or getattr(project, "grid", None) is None:
        return
    ordered = project.ordered_stories()
    if not ordered:
        return
    base_z = ordered[0].bottom_elevation
    project.grid.z_coords = [base_z] + [float(s.elevation) for s in ordered]
    project.grid.z_labels = ["Base"] + [s.name for s in ordered]
    if hasattr(project.grid, "mark_dirty"):
        project.grid.mark_dirty()


def _plane_store(app) -> dict[str, Plane] | None:
    svc = getattr(app, "plane_service", None)
    if svc is not None and isinstance(getattr(svc, "planes", None), dict):
        return svc.planes
    proj = getattr(app, "current_project", None)
    if proj is not None and isinstance(getattr(proj, "planes", None), dict):
        return proj.planes
    return None


def _store_and_activate_plane(app, plane: Plane, *, activate: bool = True) -> None:
    svc = getattr(app, "plane_service", None)
    if svc is not None and hasattr(svc, "add"):
        svc.add(plane)
    else:
        store = _plane_store(app)
        if store is not None:
            store[plane.plane_id] = plane
    if activate and svc is not None and hasattr(svc, "activate"):
        svc.activate(plane)


def _find_plane(app, plane_id: str = "", name: str = "") -> Plane | None:
    store = _plane_store(app)
    if not store:
        return None
    if plane_id and plane_id in store:
        return store[plane_id]
    if name:
        for pl in store.values():
            if getattr(pl, "name", "") == name:
                return pl
    return None


def _parse_filter_mode(raw: str) -> SectionFilterMode:
    val = (raw or "intersect").strip().lower()
    for m in SectionFilterMode:
        if m.value.lower() == val or m.name.lower() == val:
            return m
    return SectionFilterMode.INTERSECT


# ============================================================================
# STORY HANDLERS
# ============================================================================
@command(
    AddStory,
    CommandMeta(
        label="Kat Ekle (Story)",
        icon="story_add",
        category=Category.MODEL,
        tooltip="Projeye yeni yapısal kat (Story) ekler",
        visible_in_ui=True,
    ),
)
def _add_story(app, cmd: AddStory) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")

    ordered = proj.ordered_stories()
    name = (cmd.name or "").strip()
    if not name:
        name = f"STORY{len(ordered) + 1}"

    if name in proj.stories:
        return CommandResult(handled=False, message=f"'{name}' katı zaten mevcut.", level="warn")

    # Elevation verilmediyse mevcut en üst katın üzerine kat yüksekliğini ekle
    elevation = float(cmd.elevation)
    height = float(cmd.height) if cmd.height else 3000.0
    if cmd.elevation == 0.0 and ordered:
        elevation = float(ordered[-1].elevation) + height

    story = StoryDefinition(
        name=name,
        elevation=elevation,
        height=height,
        is_master=bool(cmd.is_master),
        similar_to=cmd.similar_to or "None",
        splice_story=bool(cmd.splice_story),
        splice_height=float(cmd.splice_height),
        is_roof=bool(cmd.is_roof),
        is_mezzanine=bool(cmd.is_mezzanine),
        is_basement=bool(cmd.is_basement),
        section_cut_name=cmd.section_cut_name or "",
        diaphragm_name=cmd.diaphragm_name or "",
    )
    proj.add_story(story)
    if cmd.sync_grid:
        _sync_grid_with_stories(proj)

    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message=f"Kat eklendi: {name} (Z={elevation:g}, H={height:g})",
    )


@command(
    RemoveStory,
    CommandMeta(
        label="Kat Sil (Story)",
        icon="story_remove",
        category=Category.MODEL,
        tooltip="Belirtilen katı projeden siler",
        visible_in_ui=True,
    ),
)
def _remove_story(app, cmd: RemoveStory) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")
    if not cmd.name or not proj.remove_story(cmd.name):
        return CommandResult(handled=False, message=f"Kat bulunamadı: {cmd.name}", level="warn")
    if cmd.sync_grid:
        _sync_grid_with_stories(proj)
    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message=f"Kat silindi: {cmd.name}",
    )


@command(UpdateStory)
def _update_story(app, cmd: UpdateStory) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")
    story = proj.get_story(cmd.name)
    if story is None:
        return CommandResult(handled=False, message=f"Kat bulunamadı: {cmd.name}", level="warn")

    if cmd.new_name and cmd.new_name != cmd.name and cmd.new_name in proj.stories:
        return CommandResult(handled=False, message=f"'{cmd.new_name}' zaten var.", level="warn")

    for k, v in cmd.changes.items():
        if hasattr(story, k):
            setattr(story, k, v)

    if cmd.new_name and cmd.new_name != cmd.name:
        proj.stories.pop(cmd.name)
        story.name = cmd.new_name
        proj.stories[cmd.new_name] = story

    if cmd.sync_grid:
        _sync_grid_with_stories(proj)

    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message=f"Kat güncellendi: {story.name}",
    )


@command(
    SyncStoriesToGrid,
    CommandMeta(
        label="Katları Grid & Kesitlere Eşitle",
        icon="sync",
        category=Category.MODEL,
        tooltip="Kat kotlarını Grid Z kotlarına ve SectionCut tanımlarına aktarır",
        visible_in_ui=True,
    ),
)
def _sync_stories_to_grid(app, cmd: SyncStoriesToGrid) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")
    _sync_grid_with_stories(proj)
    cuts = proj.sync_story_section_cuts(z_offset=cmd.z_offset) if cmd.include_section_cuts else []
    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message=f"Grid Z kotları ve {len(cuts)} kat kesiti güncellendi.",
    )


@command(
    AssignElementStories,
    CommandMeta(
        label="Elemanlara Kat Ata",
        icon="story_assign",
        category=Category.MODEL,
        tooltip="Elemanların Z kotuna göre otomatik Story ataması yapar",
        visible_in_ui=True,
    ),
)
def _assign_element_stories(app, cmd: AssignElementStories) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")
    ordered = proj.ordered_stories()
    if not ordered:
        return CommandResult(handled=False, message="Projede tanımlı kat (Story) yok.", level="warn")

    def _resolve_z(el) -> float | None:
        if hasattr(el, "z"):
            return float(el.z)
        ni, nj = getattr(el, "node_i", None), getattr(el, "node_j", None)
        if ni is not None and nj is not None:
            return max(float(ni.z), float(nj.z))
        p1, p2 = getattr(el, "p1", None), getattr(el, "p2", None)
        if p1 is not None and p2 is not None:
            return max(float(p1.z), float(p2.z))
        pts = getattr(el, "nodes", None) or getattr(el, "points", None) or ()
        if pts:
            return max(float(p.z) for p in pts)
        return None

    def _story_for_z(z: float, tol: float = 1e-3) -> str:
        for st in ordered:
            if (st.bottom_elevation + tol) < z <= (st.elevation + tol):
                return st.name
        if abs(z - ordered[0].bottom_elevation) <= tol:
            return ordered[0].name
        return ""

    count = 0
    pools = []
    if getattr(proj, "scene", None) is not None:
        pools.extend([
            proj.scene.points.values(),
            proj.scene.lines.values(),
            proj.scene.polygons.values(),
        ])
    if getattr(proj, "math_model", None) is not None:
        pools.extend([
            proj.math_model.nodes.values(),
            proj.math_model.frames.values(),
            proj.math_model.areas.values(),
            proj.math_model.links.values(),
        ])

    for pool in pools:
        for el in pool:
            if not hasattr(el, "story"):
                continue
            if getattr(el, "story", "") and not cmd.overwrite:
                continue
            z_val = _resolve_z(el)
            if z_val is None:
                continue
            st_name = _story_for_z(z_val)
            if st_name:
                el.story = st_name
                count += 1

    return CommandResult(
        handled=True,
        project_dirty=count > 0,
        message=f"{count} elemana kat atandı.",
    )


# ============================================================================
# GRID HANDLERS
# ============================================================================
@command(SetGridCoords)
def _set_grid_coords(app, cmd: SetGridCoords) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")
    if proj.grid is None:
        proj.grid = Grid()

    g = proj.grid
    if cmd.x_coords is not None:
        g.x_coords = [float(v) for v in cmd.x_coords]
    if cmd.y_coords is not None:
        g.y_coords = [float(v) for v in cmd.y_coords]
    if cmd.z_coords is not None:
        g.z_coords = [float(v) for v in cmd.z_coords]
    if cmd.x_labels is not None:
        g.x_labels = list(cmd.x_labels)
    if cmd.y_labels is not None:
        g.y_labels = list(cmd.y_labels)
    if cmd.z_labels is not None:
        g.z_labels = list(cmd.z_labels)

    if hasattr(proj.scene, "mark_dirty"):
        proj.scene.mark_dirty()

    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message="Aks koordinatları güncellendi.",
    )


@command(AddGridLine)
def _add_grid_line(app, cmd: AddGridLine) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")
    if proj.grid is None:
        proj.grid = Grid()

    g = proj.grid
    ax = (cmd.axis or "x").strip().lower()
    val = float(cmd.ordinate)

    mapping = {
        "x": (g.x_coords, g.x_labels, "X"),
        "y": (g.y_coords, g.y_labels, "Y"),
        "z": (g.z_coords, g.z_labels, "Z"),
    }
    if ax not in mapping:
        return CommandResult(handled=False, message=f"Geçersiz eksen: {cmd.axis}", level="warn")

    coords, labels, prefix = mapping[ax]
    if any(abs(c - val) < 1e-6 for c in coords):
        return CommandResult(handled=False, message=f"{prefix}={val:g} aksı zaten var.", level="warn")

    pairs = list(zip(coords, labels + [""] * max(0, len(coords) - len(labels))))
    lbl = cmd.label or f"{prefix}{len(coords) + 1}"
    pairs.append((val, lbl))
    pairs.sort(key=lambda item: item[0])

    coords[:] = [p[0] for p in pairs]
    labels[:] = [p[1] for p in pairs]

    if hasattr(proj.scene, "mark_dirty"):
        proj.scene.mark_dirty()

    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message=f"Aks eklendi: {lbl} ({prefix}={val:g})",
    )


@command(RemoveGridLine)
def _remove_grid_line(app, cmd: RemoveGridLine) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None or proj.grid is None:
        return CommandResult(handled=False, message="Grid bulunamadı.", level="warn")

    g = proj.grid
    ax = (cmd.axis or "x").strip().lower()
    mapping = {
        "x": (g.x_coords, g.x_labels),
        "y": (g.y_coords, g.y_labels),
        "z": (g.z_coords, g.z_labels),
    }
    if ax not in mapping:
        return CommandResult(handled=False, message=f"Geçersiz eksen: {cmd.axis}", level="warn")

    coords, labels = mapping[ax]
    idx = cmd.index
    if idx is None and cmd.ordinate is not None:
        for i, c in enumerate(coords):
            if abs(c - float(cmd.ordinate)) < 1e-6:
                idx = i
                break

    if idx is None or not (0 <= idx < len(coords)):
        return CommandResult(handled=False, message="Silinecek aks bulunamadı.", level="warn")

    removed_val = coords.pop(idx)
    if idx < len(labels):
        labels.pop(idx)

    if hasattr(proj.scene, "mark_dirty"):
        proj.scene.mark_dirty()

    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message=f"{ax.upper()}={removed_val:g} aksı silindi.",
    )


@command(AddObliqueAxis)
def _add_oblique_axis(app, cmd: AddObliqueAxis) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")
    if proj.grid is None:
        proj.grid = Grid()

    name = cmd.name or f"O{len(proj.grid.oblique_axes) + 1}"
    proj.grid.oblique_axes.append(
        ObliqueAxis(name=name, p1=tuple(cmd.p1), p2=tuple(cmd.p2), color=tuple(cmd.color))
    )
    if hasattr(proj.scene, "mark_dirty"):
        proj.scene.mark_dirty()
    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message=f"Eğik aks eklendi: {name}",
    )


@command(RemoveObliqueAxis)
def _remove_oblique_axis(app, cmd: RemoveObliqueAxis) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None or proj.grid is None:
        return CommandResult(handled=False, message="Grid bulunamadı.", level="warn")
    before = len(proj.grid.oblique_axes)
    proj.grid.oblique_axes = [o for o in proj.grid.oblique_axes if o.name != cmd.name]
    if len(proj.grid.oblique_axes) == before:
        return CommandResult(handled=False, message=f"Eğik aks bulunamadı: {cmd.name}", level="warn")
    if hasattr(proj.scene, "mark_dirty"):
        proj.scene.mark_dirty()
    return CommandResult(
        handled=True,
        project_dirty=True,
        geometry_dirty=True,
        message=f"Eğik aks silindi: {cmd.name}",
    )


# ============================================================================
# PLANE HANDLERS
# ============================================================================
@command(
    CreatePlane,
    CommandMeta(
        label="Çalışma Düzlemi Oluştur",
        icon="plane_create",
        category=Category.MODEL,
        tooltip="Orijin ve normal vektörüyle yeni Plane oluşturur",
        visible_in_ui=True,
    ),
)
def _create_plane(app, cmd: CreatePlane) -> CommandResult:
    try:
        plane = Plane(
            origin=cmd.origin,
            normal=cmd.normal,
            u=cmd.u,
            v=cmd.v,
            name=cmd.name,
            u_min=cmd.u_min,
            u_max=cmd.u_max,
            v_min=cmd.v_min,
            v_max=cmd.v_max,
            depth_minus=float(cmd.depth_minus),
            depth_plus=float(cmd.depth_plus),
            filter_mode=_parse_filter_mode(cmd.filter_mode),
        )
    except ValueError as exc:
        return CommandResult(handled=False, message=f"Plane hatası: {exc}", level="error")

    proj = getattr(app, "current_project", None)
    if proj is not None and getattr(proj, "math_model", None) is not None:
        plane.refresh_assoc(proj.math_model)

    _store_and_activate_plane(app, plane, activate=cmd.activate)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"Düzlem oluşturuldu: {plane.name}",
    )


@command(CreatePlaneFromAxis)
def _create_plane_from_axis(app, cmd: CreatePlaneFromAxis) -> CommandResult:
    try:
        plane = Plane.from_axis_offset(
            axis=cmd.axis,
            offset=float(cmd.offset),
            depth_minus=float(cmd.depth_minus),
            depth_plus=float(cmd.depth_plus),
            name=cmd.name or f"{cmd.axis.upper()}={float(cmd.offset):g}",
        )
    except ValueError as exc:
        return CommandResult(handled=False, message=f"Plane hatası: {exc}", level="error")

    proj = getattr(app, "current_project", None)
    if proj is not None and getattr(proj, "math_model", None) is not None:
        plane.fit_to_math_model(proj.math_model)
        plane.refresh_assoc(proj.math_model)

    _store_and_activate_plane(app, plane, activate=cmd.activate)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"Eksen düzlemi oluşturuldu: {plane.name}",
    )


@command(CreatePlaneFromStory)
def _create_plane_from_story(app, cmd: CreatePlaneFromStory) -> CommandResult:
    proj = getattr(app, "current_project", None)
    if proj is None:
        return CommandResult(handled=False, message="Aktif proje yok.", level="warn")
    story = proj.get_story(cmd.story_name)
    if story is None:
        return CommandResult(handled=False, message=f"Kat bulunamadı: {cmd.story_name}", level="warn")

    d_minus = max(float(story.height), 0.0) + max(float(cmd.bottom_margin), 0.0)
    d_plus = max(float(cmd.top_margin), 0.0)
    plane = Plane.from_axis_offset(
        axis="z",
        offset=float(story.elevation),
        depth_minus=d_minus,
        depth_plus=d_plus,
        name=f"Story_{story.name}",
        filter_mode=SectionFilterMode.STRICT,
    )
    if getattr(proj, "math_model", None) is not None:
        plane.fit_to_math_model(proj.math_model)
        plane.refresh_assoc(proj.math_model)

    _store_and_activate_plane(app, plane, activate=cmd.activate)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"Kat düzlemi oluşturuldu: {plane.name}",
    )


@command(RemovePlane)
def _remove_plane(app, cmd: RemovePlane) -> CommandResult:
    plane = _find_plane(app, plane_id=cmd.plane_id, name=cmd.name)
    if plane is None:
        return CommandResult(handled=False, message="Düzlem bulunamadı.", level="warn")
    svc = getattr(app, "plane_service", None)
    if svc is not None and hasattr(svc, "remove"):
        svc.remove(plane.plane_id)
    else:
        store = _plane_store(app)
        if store is not None:
            store.pop(plane.plane_id, None)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"Düzlem silindi: {plane.name}",
    )


@command(ActivatePlane)
def _activate_plane(app, cmd: ActivatePlane) -> CommandResult:
    plane = _find_plane(app, plane_id=cmd.plane_id, name=cmd.name)
    if plane is None:
        return CommandResult(handled=False, message="Düzlem bulunamadı.", level="warn")
    svc = getattr(app, "plane_service", None)
    if svc is not None and hasattr(svc, "activate"):
        svc.activate(plane)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"Aktif düzlem: {plane.name}",
    )


@command(SetPlaneFilterMode)
def _set_plane_filter_mode(app, cmd: SetPlaneFilterMode) -> CommandResult:
    plane = _find_plane(app, plane_id=cmd.plane_id)
    if plane is None:
        svc = getattr(app, "plane_service", None)
        plane = getattr(svc, "active_plane", None)
    if plane is None:
        return CommandResult(handled=False, message="Aktif düzlem yok.", level="warn")
    mode = _parse_filter_mode(cmd.mode)
    plane.set_filter_mode(mode)
    proj = getattr(app, "current_project", None)
    if proj is not None and getattr(proj, "math_model", None) is not None:
        plane.refresh_assoc(proj.math_model)
    return CommandResult(
        handled=True,
        geometry_dirty=True,
        message=f"{plane.name} kesit modu: {mode.value}",
    )


# ============================================================================
# CLI / KOMUT SATIRI FACTORY TANIMLARI
# ============================================================================
@factory("add_story")
def _f_add_story(args: list[str]):
    # Kullanım: add_story KAT1 3000 3000
    name = args[0] if len(args) > 0 else ""
    elev = float(args[1]) if len(args) > 1 else 0.0
    height = float(args[2]) if len(args) > 2 else 3000.0
    return AddStory(name=name, elevation=elev, height=height)


@factory("remove_story")
def _f_remove_story(args: list[str]):
    return RemoveStory(name=args[0]) if args else None


@factory("sync_stories")
def _f_sync_stories(_args: list[str]):
    return SyncStoriesToGrid()


@factory("add_grid")
def _f_add_grid(args: list[str]):
    # Kullanım: add_grid x 12000 X4
    if len(args) < 2:
        return None
    return AddGridLine(axis=args[0], ordinate=float(args[1]), label=args[2] if len(args) > 2 else "")


@factory("plane_axis")
def _f_plane_axis(args: list[str]):
    # Kullanım: plane_axis z 3000
    if len(args) < 2:
        return None
    return CreatePlaneFromAxis(axis=args[0], offset=float(args[1]))


@factory("plane_story")
def _f_plane_story(args: list[str]):
    # Kullanım: plane_story KAT1
    return CreatePlaneFromStory(story_name=args[0]) if args else None