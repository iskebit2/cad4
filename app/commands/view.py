# app/commands/view.py
from __future__ import annotations

from dataclasses import dataclass

from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import command, factory
from app.settings.categories import Category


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
    activate: bool = True


# ======================================================================
# Handler'lar — hepsi servise delege, iş mantığı YOK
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
        label="Eleman'dan Düzlem", icon="plane_from_element", category=Category.VIEW,
        tooltip="Seçili elemandan (polygon/area/frame) düzlem oluştur", visible_in_ui=True,
    ),
)
def _element_to_plane(app, cmd: ElementToPlane) -> CommandResult:
    plane = app.view_service.element_to_plane(
        element_id=cmd.element_id, kind=cmd.kind, name=cmd.name,
        depth_minus=cmd.depth_minus, depth_plus=cmd.depth_plus,
        frame_local_12=cmd.frame_local_12, activate=cmd.activate,
    )
    if plane is None:
        return CommandResult(
            handled=False,
            message=getattr(app.view_service, "last_error", "Düzlem oluşturulamadı"),
            level="warn",
        )
    return CommandResult(
        handled=True, message=f"Düzlem oluşturuldu: {plane.name}", level="success",
    )


# ======================================================================
# Factory'ler (değişmedi)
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
    return OpenGridViewport(axis=axis, ordinate=ordinate,
                            depth_minus=depth_minus, depth_plus=depth_plus)


@factory("vp_create")
def _f_vp_create(args: list[str]):
    mode = args[0] if args else "3pt"
    return StartViewportCreation(mode=mode)


@factory("vp_cancel")
def _f_vp_cancel(args: list[str]):
    return CancelViewportCreation()