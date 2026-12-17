# ui/helpers/schemas/story_schema.py
from __future__ import annotations
import app.commands as cmd
from ui.helpers.schemas.base_schema import Action, Field, Group, _common_header, _put_cmd, _resolve_app_project

def story_schema(_obj=None) -> list[Group]:
    return [
        Group(
            "Kat Tanımı (Story)",
            [
                Field("name", "str", "Kat Adı"),
                Field("elevation", "float", "Üst Kot (Z)", step=100.0, format="%.2f", unit="mm"),
                Field("height", "float", "Kat Yüksekliği", step=100.0, format="%.2f", unit="mm"),
                Field("bottom_elevation", "info", "Alt Kot", unit="mm"),
                Field("is_master", "bool", "Ana Kat (Master)"),
                Field("similar_to", "string_select", "Benzer Kat (Similar To)"),
            ],
            default_open=True,
            actions=[
                Action("2D Plan Aç", icon="⊞", tooltip="Story UCS ve ViewVolume ile 2D kat planı açar", callback=_story_to_plane_2d),
                Action(
                    "3D Kat Viewport",
                    icon="⬚",
                    tooltip="Bu kat kotunda (Z) filtreli viewport açar",
                    callback=lambda st, app: _put_cmd(
                        app,
                        cmd.OpenGridViewport(
                            axis="z",
                            ordinate=float(getattr(st, "elevation", 0.0)),
                            label=getattr(st, "name", "") or "Story",
                            depth_minus=float(getattr(st, "height", 0.0)),
                            depth_plus=200.0,
                            is_2d=True,
                        ),
                    ),
                ),
                Action("Grid & Kesit Eşitle", icon="⇄", tooltip="Kat kotlarını Grid Z kotlarına senkronize eder", callback=_sync_story_grid_and_cuts),
                Action("Kat Yönetimi", icon="☰", tooltip="Tüm katları düzenleme panelini açar", callback=lambda _st, app: _put_cmd(app, cmd.OpenPanel(name="story_manager"))),
            ],
        ),
        Group(
            "Kat Tipi & Diyafram",
            [
                Field("is_roof", "bool", "Çatı Katı"),
                Field("is_mezzanine", "bool", "Asma Kat (Mezzanine)"),
                Field("is_basement", "bool", "Bodrum Kat"),
                Field("diaphragm_name", "str", "Diyafram"),
                Field("section_cut_name", "str", "Kat Kesiti (SectionCut)"),
            ],
            default_open=True,
        ),
        Group(
            "Kolon Eki (Splice)",
            [
                Field("splice_story", "bool", "Ek Katı (Splice)"),
                Field("splice_height", "float", "Ek Yüksekliği", step=50.0, format="%.2f", unit="mm"),
            ],
        ),
    ]


def story_group_schema(stories: list | None = None) -> list[Group]:
    items = list(stories or [])
    ordered = sorted(items, key=lambda s: float(getattr(s, "elevation", 0.0)), reverse=True)
    story_names = [getattr(s, "name", "") for s in ordered if getattr(s, "name", "")]

    def _select_single_story(target_list, app, picked_name: str):
        match = next((s for s in (target_list or []) if getattr(s, "name", "") == picked_name), None)
        if match is not None:
            _put_cmd(app, cmd.OpenPanel(name="schema_panel", kwargs={"target": match, "title": f"Kat: {match.name}", "live": False}))

    def _open_selected_2d(target_list, app):
        if not target_list:
            return
        st = target_list[0]
        _put_cmd(
            app,
            cmd.OpenGridViewport(
                axis="z",
                ordinate=float(getattr(st, "elevation", 0.0)),
                label=getattr(st, "name", "") or "Story",
                depth_minus=float(getattr(st, "height", 0.0)),
                depth_plus=200.0,
                is_2d=True,
            ),
        )

    base_groups = [
        Group(grp.title, [f for f in grp.fields if f.kind != "info"], default_open=grp.default_open)
        for grp in story_schema(ordered[0] if ordered else None)
    ]

    selector_group = Group(
        title=f"Kat Seçimi ({len(ordered)} Kat)",
        fields=[
            Field(
                key="__active_story_pick__",
                kind="enum",
                label="Tekil Kat Seç",
                choices=story_names,
                action=Action(
                    label="Seç",
                    callback=lambda objs, app: _select_single_story(objs, app, getattr(objs[0], "__active_story_pick__", "")) if objs else None,
                ),
            ),
        ],
        default_open=True,
        actions=[
            Action("+ Yeni Kat Ekle", icon="+", callback=lambda _t, app: _put_cmd(app, cmd.AddStory())),
            Action("2D Plan Aç", icon="⊞", callback=_open_selected_2d),
            Action("Grid & Kesit Eşitle", icon="⇄", callback=lambda _t, app: _put_cmd(app, cmd.SyncStoriesToGrid())),
        ],
    )
    return [selector_group, *base_groups]

def _story_to_plane_2d(story, app) -> None:
    if story is None:
        return
    ucs = story.to_ucs()
    vol = story.to_view_volume()
    _put_cmd(
        app,
        cmd.OpenPanel(
            name="plane_2d_view",
            kwargs={
                "title": f"Kat Planı — {story.name} (Z={float(story.elevation):g})",
                "story_name": story.name,
                "ucs": ucs,
                "volume": vol,
                "filter_mode": getattr(vol.mode, "value", "strict"),
            },
        ),
    )


def _sync_story_grid_and_cuts(story, app) -> None:
    proj = _resolve_app_project(app)
    if proj is None:
        return

    ordered = proj.ordered_stories()
    if ordered and getattr(proj, "grid", None) is not None:
        base_z = ordered[0].bottom_elevation
        proj.grid.z_coords = [base_z] + [float(s.elevation) for s in ordered]
        proj.grid.z_labels = ["Base"] + [s.name for s in ordered]
        if hasattr(proj.grid, "mark_dirty"):
            proj.grid.mark_dirty()

    if hasattr(proj, "sync_story_section_cuts"):
        proj.sync_story_section_cuts()

    if story is not None:
        _put_cmd(
            app,
            cmd.OpenGridViewport(
                axis="z",
                ordinate=float(story.elevation),
                label=story.name or f"Z={float(story.elevation):g}",
                depth_minus=float(story.height),
                depth_plus=200.0,
                is_2d=True,
            ),
        )





def grid_schema(_obj=None) -> list[Group]:
    return [
        Group(
            "Aks Sistemi",
            [
                Field("x_summary", "info", "X Aksları"),
                Field("y_summary", "info", "Y Aksları"),
                Field("z_summary", "info", "Z Kotları"),
                Field("show_labels", "bool", "Etiket Göster"),
            ],
            default_open=True,
            actions=[
                Action("Grid Editörü", icon="⊞", callback=lambda _g, app: _put_cmd(app, cmd.OpenPanel(name="grid"))),
                Action("Kat Kotlarından (Story) Çek", icon="⇅", callback=lambda _g, app: _sync_story_grid_and_cuts(None, app)),
            ],
        ),
    ]


def plane_schema(_obj=None) -> list[Group]:
    return [
        Group(
            "Çalışma Düzlemi (Plane)",
            [
                Field("name", "str", "Düzlem Adı"),
                Field("depth_minus", "float", "Alt Derinlik (-N)", step=50.0, unit="mm"),
                Field("depth_plus", "float", "Üst Derinlik (+N)", step=50.0, unit="mm"),
                Field("filter_mode", "enum", "Kesit Modu", choices=["intersect", "strict", "clip"]),
                Field("auto_assoc", "bool", "Otomatik İlişkilendir"),
            ],
            default_open=True,
            actions=[
                Action(
                    "2D Düzlemde Aç",
                    icon="⊡",
                    callback=lambda pl, app: _put_cmd(
                        app, cmd.OpenPanel(name="plane_2d_view", kwargs={"plane": pl, "title": f"2D: {getattr(pl, 'name', 'Plane')}"})
                    ),
                ),
                Action("Kattan (Story) Düzlem Üret", icon="☰", callback=lambda _pl, app: _put_cmd(app, cmd.OpenPanel(name="story_manager"))),
            ],
        ),
    ]


def plane_2d_view_schema(_obj=None) -> list[Group]:
    return [
        Group(
            "2D Görünüm & Kat (Story)",
            [
                Field("title", "str", "Başlık"),
                Field("zoom", "float", "Zoom", step=0.1, format="%.2f"),
                Field("rot_deg", "float", "Dönme (°)", step=5.0, format="%.1f"),
                Field("flip", "bool", "Ters Çevir (Flip)"),
                Field("show_grid", "bool", "Aks (Grid) Göster"),
                Field("show_all", "bool", "Tüm Modeli Göster"),
                Field("auto_align_up", "bool", "Yukarı Otomatik Hizala"),
            ],
            default_open=True,
            actions=[
                Action("Fit", icon="⤢", callback=lambda view, _app: setattr(view, "_need_fit", True)),
                Action("Kat Seç (Story)", icon="☰", callback=lambda view, app: _put_cmd(app, cmd.OpenPanel(name="story_manager", kwargs={"target_view": view}))),
                Action("3D Plane Oluştur", icon="⊡", callback=lambda view, app: _put_cmd(app, cmd.OpenPanel(name="plane_manager", kwargs={"from_2d_view": view}))),
            ],
        ),
        Group(
            "Sınır & Kesit Filtresi",
            [
                Field("bounds_enabled", "bool", "Sınır Kutusu Aktif"),
                Field("bounds_locked", "bool", "Sınır Kilitli"),
                Field("filter_mode", "enum", "Filtre Modu", choices=["intersect", "strict", "clip"]),
                Field("tol", "float", "Tolerans", step=1e-5, format="%.6f"),
            ],
            default_open=True,
        ),
    ]