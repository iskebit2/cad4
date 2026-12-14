# app/commands/view.py
from __future__ import annotations

from dataclasses import dataclass

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, factory
from app.services.viewport_services import ViewportRenderKind
from app.settings.categories import Category
from domain.ucs import UCS as ViewUCS


# ======================================================================
# DTO'lar
# ======================================================================
@dataclass
class FitView:
    target: str | None = None


@dataclass
class ZoomExtents:
    target: str | None = None


@dataclass
class SetCameraPreset:
    preset: str = "iso"
    target: str | None = None


@dataclass
class Toggle2D:
    target: str | None = None


@dataclass
class ToggleLocalAxes:
    target: str | None = None


@dataclass
class ToggleRenderFlag:
    flag: str = ""
    value: bool = False
    target: str | None = None


@dataclass
class SetRenderMode:
    mode: str = "shaded"
    target: str | None = None


@dataclass
class ToggleRenderMode:
    target: str | None = None


@dataclass
class OpenViewport:
    preset: str = "iso"


@dataclass
class OpenGridViewport:
    axis: str = "x"
    ordinate: float = 0.0
    label: str | None = None
    depth_minus: float = 500.0
    depth_plus: float = 500.0
    is_2d: bool = True


@dataclass
class StartViewportCreation:
    mode: str = "3pt"
    is_2d: bool = True
    depth_minus: float = 1000.0
    depth_plus: float = 1000.0
    name_prefix: str | None = None


@dataclass
class CancelViewportCreation:
    pass


@dataclass
class ElementToPlane:
    element_id: int = 0
    kind: str = "poly"
    name: str = ""
    depth_minus: float = 500.0
    depth_plus: float = 500.0
    frame_local_12: bool = True
    activate: bool = False


@dataclass
class ApplyPlaneToViewport:
    plane_id: str = ""
    target: str | None = None
    is_2d: bool = True
    refocus: bool = True


@dataclass
class ResetViewport:
    target: str | None = None


# ======================================================================
# Handler'lar
# ======================================================================
@command(
    FitView,
    CommandMeta(
        label="Tüm Modeli Sığdır", icon="fit_view", category=Category.VIEW,
        default_shortcut="F", quick=True, tooltip="Modeli sığdır", visible_in_ui=True,
    ),
)
def _fit_view(app, cmd: FitView) -> CommandResult:
    app.view_service.fit_view(target=cmd.target)
    return CommandResult(handled=True)


@command(
    ZoomExtents,
    CommandMeta(
        label="Sınırlara Yaklaş", icon="zoom_extents", category=Category.VIEW,
        default_shortcut="Ctrl+Shift+F", tooltip="Sınırları yenile", visible_in_ui=True,
    ),
)
def _zoom_extents(app, cmd: ZoomExtents) -> CommandResult:
    app.view_service.zoom_extents(target=cmd.target)
    return CommandResult(handled=True)


@command(SetCameraPreset)
def _set_camera_preset(app, cmd: SetCameraPreset) -> CommandResult:
    app.view_service.set_camera_preset(cmd.preset, target=cmd.target)
    return CommandResult(handled=True, message=f"Kamera: {cmd.preset}")


@command(
    Toggle2D,
    CommandMeta(
        label="2D / 3D Geçişi", icon="layers", category=Category.VIEW,
        default_shortcut="F2", quick=True,
        tooltip="2D düzlem ve 3D görünüm arasında geçiş yap", visible_in_ui=True,
        check_state=lambda app: bool(
            app and app.viewport_manager and app.viewport_manager.active
            and app.viewport_manager.active.is_2d
        ),
    ),
)
def _toggle_2d(app, cmd: Toggle2D) -> CommandResult:
    app.view_service.toggle_2d(target=cmd.target)
    return CommandResult(handled=True)


@command(
    ToggleLocalAxes,
    CommandMeta(
        label="Yerel Eksenler", icon="compass", category=Category.VIEW,
        tooltip="Eleman yerel eksenlerini göster/gizle", visible_in_ui=True,
        check_state=lambda app: bool(
            app and app.engine and app.engine.scene and app.engine.scene.show_local_axes
        ),
    ),
)
def _toggle_local_axes(app, cmd: ToggleLocalAxes) -> CommandResult:
    app.view_service.toggle_local_axes(target=cmd.target)
    return CommandResult(handled=True)


@command(ToggleRenderFlag)
def _toggle_render_flag(app, cmd: ToggleRenderFlag) -> CommandResult:
    app.view_service.set_render_flag(cmd.flag, cmd.value, target=cmd.target)
    return CommandResult(handled=True)


@command(SetRenderMode)
def _set_render_mode(app, cmd: SetRenderMode) -> CommandResult:
    app.view_service.set_render_mode(cmd.mode, target=cmd.target)
    return CommandResult(handled=True)


@command(
    ToggleRenderMode,
    CommandMeta(
        label="Render Modu (Shaded/Simple)", icon="eye", category=Category.VIEW,
        default_shortcut="F4", tooltip="Shaded ve Simple çizim modları arasında geçiş yap",
        visible_in_ui=True,
        check_state=lambda app: bool(
            app and app.engine and app.engine.renderer
            and getattr(app.engine.renderer, "get_render_mode", lambda: "")() == "simple"
        ),
    ),
)
def _toggle_render_mode(app, cmd: ToggleRenderMode) -> CommandResult:
    app.view_service.toggle_render_mode(target=cmd.target)
    return CommandResult(handled=True)


@command(OpenViewport)
def _open_viewport(app, cmd: OpenViewport) -> CommandResult:
    vp = app.view_service.open_viewport(
        preset=cmd.preset,
        width=800,
        height=600,
    )
    if vp is None:
        return CommandResult(handled=False, message="Viewport açılamadı", level="warn")
    ui = getattr(app, "ui", None)
    if ui is not None and hasattr(ui, "on_viewport_created"):
        ui.on_viewport_created(vp.name)
    return CommandResult(handled=True, message=f"Viewport: {vp.name}")


@command(
    OpenGridViewport,
    CommandMeta(
        label="Grid Görünümü Aç",
        icon="grid_view",
        category=Category.VIEW,
        tooltip="Seçili eksende grid viewport aç",
    ),
)
def _open_grid_viewport(app, cmd: OpenGridViewport) -> CommandResult:
    vp = app.view_service.open_grid_viewport(
        axis=cmd.axis, ordinate=cmd.ordinate, label=cmd.label,
        depth_minus=cmd.depth_minus, depth_plus=cmd.depth_plus, is_2d=cmd.is_2d,
    )
    if vp is None:
        return CommandResult(handled=False, message="Aks görünümü açılamadı", level="warn")
    ui = getattr(app, "ui", None)
    if ui is not None and hasattr(ui, "on_viewport_created"):
        ui.on_viewport_created(vp.name)
    return CommandResult(handled=True, message=f"Viewport açıldı: {vp.name}")


@command(
    StartViewportCreation,
    CommandMeta(
        label="Noktadan Görünüm Oluştur", icon="box", category=Category.VIEW,
        quick=False, tooltip="Sahne üzerinden nokta seçerek yeni viewport oluştur",
        visible_in_ui=True,
    ),
)
def _start_viewport_creation(app, cmd: StartViewportCreation) -> CommandResult:
    if app.engine is None:
        return CommandResult(handled=False, message="Engine hazır değil", level="warn")
    app.view_service.start_viewport_creation(
        mode=cmd.mode, is_2d=cmd.is_2d,
        depth_minus=cmd.depth_minus, depth_plus=cmd.depth_plus,
        name_prefix=cmd.name_prefix,
    )
    return CommandResult(handled=True, message=f"Viewport oluşturma ({cmd.mode}) aktif.")


@command(CancelViewportCreation)
def _cancel_viewport_creation(app, cmd: CancelViewportCreation) -> CommandResult:
    app.view_service.cancel_viewport_creation()
    return CommandResult(handled=True)


@command(
    ElementToPlane,
    CommandMeta(
        label="Eleman'dan Düzlem",
        icon="plane_from_element",
        category=Category.VIEW,
        tooltip="Seçili elemandan (polygon/area/frame) düzlem oluştur",
        visible_in_ui=True,
    ),
)
def _element_to_plane(app, cmd: ElementToPlane) -> CommandResult:
    vs = getattr(app, "view_service", None)
    if vs is None:
        return CommandResult(handled=False, message="ViewService bulunamadı", level="warn")

    res = vs.element_to_plane(
        element_id=cmd.element_id,
        kind=cmd.kind,
        name=cmd.name,
        depth_minus=cmd.depth_minus,
        depth_plus=cmd.depth_plus,
        frame_local_12=cmd.frame_local_12,
        activate=bool(cmd.activate),
    )
    if not res:
        return CommandResult(
            handled=True,
            message=vs.last_error or "Düzlem oluşturulamadı",
            level="warn",
        )
    plane_name = res if isinstance(res, str) else getattr(res, "name", str(res))
    return CommandResult(
        handled=True,
        message=f"Düzlem oluşturuldu: {plane_name}",
        level="success",
    )


@command(ApplyPlaneToViewport)
def _apply_plane_to_viewport(app, cmd: ApplyPlaneToViewport) -> CommandResult:
    plane_svc = getattr(app, "plane_service", None)
    vm = getattr(app, "viewport_manager", None)
    if plane_svc is None or vm is None:
        return CommandResult(handled=False, message="PlaneService veya ViewportManager yok", level="warn")
    plane = plane_svc.get(cmd.plane_id)
    if plane is None:
        return CommandResult(handled=True, message=f"Düzlem bulunamadı: {cmd.plane_id}", level="warn")
    vp = vm.get(cmd.target) if cmd.target else vm.active
    if vp is None:
        return CommandResult(handled=True, message="Hedef viewport bulunamadı", level="warn")
    plane_svc.apply_to_viewport(vp, plane, is_2d=cmd.is_2d, refocus=cmd.refocus)
    vp.invalidate()
    return CommandResult(handled=True, message=f"Düzlem uygulandı ({vp.name}): {plane.name}", level="success")


@command(
    ResetViewport,
    CommandMeta(
        label="Varsayılan Görünüm", icon="refresh", category=Category.VIEW,
        tooltip="Viewport katman, mod ve kamera ayarlarını varsayılana döndür",
        visible_in_ui=True,
    ),
)
def _reset_viewport(app, cmd: ResetViewport) -> CommandResult:
    plane_svc = getattr(app, "plane_service", None)
    if plane_svc is not None and hasattr(plane_svc, "deactivate"):
        plane_svc.deactivate()

    vm = getattr(app, "viewport_manager", None)
    vp = vm.get(cmd.target) if (vm and cmd.target) else (vm.active if vm else None)
    if vp is None:
        return CommandResult(handled=False, message="Viewport bulunamadı", level="warn")

    # 1) Viewport'a özel katman/mod geçersiz kılmalarını sıfırla
    vp.show_overrides.clear()
    vp.render_mode = None
    vp.render_kind = ViewportRenderKind.ALL

    # 2) 2D kilidini hem Viewport hem Camera tarafında zorla aç
    vp.is_2d = False
    if getattr(vp, "camera", None) is not None:
        vp.camera.is_2d = False
        if hasattr(vp.camera, "_saved_views"):
            vp.camera._saved_views.clear()

    # 3) Hacim / filtreyi sıfırla ve Global XY'ye dön
    vp.clear_volume()
    vp.set_element_filter(None)
    vp.set_ucs(ViewUCS.global_xy(0.0), refocus=False)

    # 4) Global engine.show içindeki temel bayrakları da varsayılana çek
    eng = getattr(app, "engine", None)
    if eng is not None and isinstance(getattr(eng, "show", None), dict):
        from core.engine import _DEFAULT_SHOW
        eng.show.update(_DEFAULT_SHOW)
        if getattr(eng, "scene", None) is not None:
            eng.scene.show_local_axes = False

    # 5) Kamerayı 3B Iso açıya getir ve tüm modeli sığdır
    if getattr(vp, "camera", None) is not None and hasattr(vp.camera, "set_view_preset"):
        vp.camera.set_view_preset("iso")

    vp.invalidate()
    app.view_service.fit_view(target=vp.name)
    return CommandResult(handled=True, message=f"Görünüm sıfırlandı: {vp.name}")


# ======================================================================
# Factory'ler
# ======================================================================
@factory("toggle_flag")
def _f_toggle_flag(args: list[str]):
    if len(args) < 2:
        return None
    value = args[1].lower() in ("1", "true", "on", "yes")
    return ToggleRenderFlag(args[0], value)


@factory("vp_grid")
def _f_vp_grid(args: list[str]):
    if len(args) < 2:
        return None
    axis = args[0]
    ordinate = float(args[1])
    depth_minus = float(args[2]) if len(args) > 2 else 500.0
    depth_plus = float(args[3]) if len(args) > 3 else 500.0
    return OpenGridViewport(
        axis=axis, ordinate=ordinate,
        depth_minus=depth_minus, depth_plus=depth_plus,
    )


@factory("vp_create")
def _f_vp_create(args: list[str]):
    mode = args[0] if args else "3pt"
    return StartViewportCreation(mode=mode)


@factory("vp_cancel")
def _f_vp_cancel(args: list[str]):
    return CancelViewportCreation()