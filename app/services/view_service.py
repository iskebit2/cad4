# app/services/view_service.py
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from app.services.pick_service import PickContext, PickStep, notify
from app.services.viewport_services import ViewVolume, VolumeClipMode
from domain.element import Area, Frame, Polygon
from domain.plane import Plane
from domain.ucs import UCS
from logging_config import CadLogger

if TYPE_CHECKING:
    from app.cad_app import CadApp

logger = CadLogger.get(__name__)


class ViewService:
    def __init__(self, app: "CadApp"):
        self.app = app
        self.last_error: str | None = None

    # ------------------------------------------------------------------
    # Viewport / kamera çözümleme
    # ------------------------------------------------------------------
    def _resolve_viewport(self, target: str | None):
        vm = self.app.viewport_manager
        if vm is None:
            return None
        if target:
            vp = vm.get(target) if hasattr(vm, "get") else None
            if vp is not None:
                return vp
            logger.warning("ViewService: viewport bulunamadı target=%r", target)
        return getattr(vm, "active", None)

    def _camera_for(self, target: str | None):
        eng = self.app.engine
        if eng is None:
            return None
        viewport = self._resolve_viewport(target)
        return viewport.camera if viewport is not None else eng.cam

    def _bounds(self):
        eng = self.app.engine
        if eng is None:
            return None
        get_bounds = getattr(eng, "combined_bounds", None) or getattr(eng, "_combined_bounds", None)
        return get_bounds() if callable(get_bounds) else None

    # ------------------------------------------------------------------
    # Kamera / görünüm
    # ------------------------------------------------------------------
    def fit_view(self, target: str | None = None) -> None:
        eng = self.app.engine
        camera = self._camera_for(target)
        if eng is None or camera is None:
            return
        bounds = eng.pipeline.fit_view_bounds() if eng.pipeline else None
        if bounds is None:
            camera.update_bounds((0.0, 0.0, 0.0), 10000.0)
        else:
            camera.update_bounds(bounds.center, bounds.size)
        camera.focus_on_model()

    def zoom_extents(self, target: str | None = None) -> None:
        eng = self.app.engine
        if eng is None:
            return
        if eng.pipeline and eng.pipeline.scene:
            eng.pipeline.scene.refresh_bounds()
        if eng.pipeline and eng.pipeline.math_model:
            eng.pipeline.math_model.refresh_bounds()
        self.fit_view(target=target)

    def set_camera_preset(self, preset: str, target: str | None = None) -> None:
        camera = self._camera_for(target)
        if camera is not None:
            camera.set_view_preset(preset)

    def toggle_2d(self, target: str | None = None) -> bool:
        eng = self.app.engine
        if eng is None:
            return False
        viewport = self._resolve_viewport(target)
        if viewport is None:
            return False

        bounds = self._bounds()
        fallback_center = bounds.center if bounds is not None else None
        fallback_radius = float(bounds.size) if bounds is not None else 2000.0

        if viewport.is_2d:
            viewport.is_2d = False
            viewport.camera.is_2d = False
            if not viewport.camera.restore_view():
                viewport.focus_on_volume(
                    fallback_center=fallback_center,
                    fallback_radius=fallback_radius,
                )
            return False

        viewport.camera.save_view()
        viewport.is_2d = True
        viewport.camera.is_2d = True
        viewport.focus_on_volume(
            fallback_center=fallback_center,
            fallback_radius=fallback_radius,
        )
        return True

    # ------------------------------------------------------------------
    # Sahne geneli bayraklar
    # ------------------------------------------------------------------
    def toggle_local_axes(self, target: str | None = None) -> bool:
        eng = self.app.engine
        if eng is None or eng.scene is None:
            return False
        eng.scene.show_local_axes = not bool(eng.scene.show_local_axes)
        return bool(eng.scene.show_local_axes)

    def set_render_flag(self, flag: str, value: bool, target: str | None = None) -> bool:
        eng = self.app.engine
        if eng is None:
            return False
        state = bool(value)
        eng.show[flag] = state
        return state

    def set_render_mode(self, mode: str, target: str | None = None) -> bool:
        eng = self.app.engine
        if eng is None or eng.renderer is None:
            return False
        eng.renderer.set_render_mode(mode)
        return True

    def toggle_render_mode(self, target: str | None = None) -> str | None:
        eng = self.app.engine
        if eng is None or eng.renderer is None:
            return None
        eng.renderer.toggle_render_mode()
        return eng.renderer.get_render_mode() if hasattr(eng.renderer, "get_render_mode") else None

    # ------------------------------------------------------------------
    # Viewport yaşam döngüsü
    # ------------------------------------------------------------------
    def open_viewport(
        self,
        preset: str = "iso",
        name: str | None = None,
        width: int = 800,
        height: int = 600,
        is_2d: bool = False,
    ):
        vm = self.app.viewport_manager
        if vm is None:
            return None
        vp_name = name or vm.next_name("Viewport")
        return vm.create_viewport(
            name=vp_name, width=width, height=height, preset=preset, is_2d=is_2d,
        )

    def open_grid_viewport(
        self,
        axis: str,
        ordinate: float,
        label: str | None = None,
        depth_minus: float = 500.0,
        depth_plus: float = 500.0,
        is_2d: bool = True,
    ):
        vm = self.app.viewport_manager
        if vm is None:
            return None
        return vm.create_grid_viewport(
            axis=axis, ordinate=ordinate, label=label,
            depth_minus=depth_minus, depth_plus=depth_plus, is_2d=is_2d,
        )

    def open_viewport_on_plane(self, name_hint: str, ucs, volume, is_2d: bool = True):
        vm = self.app.viewport_manager
        if vm is None:
            return None
        name = vm.next_name(name_hint)
        return vm.create_viewport(name=name, ucs=ucs, volume=volume, is_2d=is_2d)

    def ensure_default_viewport(self) -> str | None:
        vm = self.app.viewport_manager
        if vm is None:
            return None
        if vm.get("iso") is None:
            vm.create_viewport(name="iso", width=1200, height=800, preset="iso")
        return "iso"

    def close_viewport(self, name: str) -> None:
        vm = self.app.viewport_manager
        if vm is not None and vm.get(name) is not None:
            vm.remove_viewport(name)

    def close_all_viewports(self) -> None:
        vm = self.app.viewport_manager
        if vm is None:
            return
        for name in list(vm.viewports.keys()):
            vm.remove_viewport(name)

    def set_active_viewport(self, name: str) -> None:
        vm = self.app.viewport_manager
        if vm is not None and vm.get(name) is not None:
            vm.set_active(name)

    def reset_scene(self) -> None:
        """Sahne/viewport durumunu sıfırlar (UIHost.reset_all için)."""
        eng = self.app.engine
        if eng is not None:
            if eng.sel_mgr:
                eng.sel_mgr.clear()
            eng.clear_hover()
            if eng.interaction_renderer:
                eng.interaction_renderer.preview_plane = None
        self.close_all_viewports()
        self.ensure_default_viewport()

    def start_viewport_creation(
        self,
        mode: str = "3pt",
        is_2d: bool = True,
        depth_minus: float = 1000.0,
        depth_plus: float = 1000.0,
        name_prefix: str | None = None,
        on_created=None,
    ) -> bool:
        eng = getattr(self.app, "engine", None)
        tool = getattr(eng, "viewport_create_tool", None) if eng is not None else None
        if tool is None:
            return False
        tool.app = self.app
        if hasattr(tool, "on_created"):
            tool.on_created = on_created
        tool.start(
            mode=mode,
            is_2d=is_2d,
            depth_minus=depth_minus,
            depth_plus=depth_plus,
            name_prefix=name_prefix,
        )
        return True

    def cancel_viewport_creation(self) -> None:
        eng = getattr(self.app, "engine", None)
        tool = getattr(eng, "viewport_create_tool", None) if eng is not None else None
        if tool is not None:
            tool.cancel()

    def _resolve_element(self, project, element_id: int, kind: str):
        kind = (kind or "").strip().lower()
        mm = getattr(project, "math_model", None)
        if mm is None:
            return None
        if kind == "poly":
            return mm.polygons.get(int(element_id)) if hasattr(mm, "polygons") else None
        if kind == "area":
            return mm.areas.get(int(element_id)) if hasattr(mm, "areas") else None
        if kind == "frame":
            return mm.frames.get(int(element_id)) if hasattr(mm, "frames") else None
        return None

    def _fit_plane_bounds(self, plane, element, kind: str) -> None:
        nodes = getattr(element, "nodes", None)
        if not nodes and kind == "frame":
            ni, nj = getattr(element, "node_i", None), getattr(element, "node_j", None)
            nodes = [ni, nj] if ni is not None and nj is not None else []
        if not nodes:
            return
        local_uv = []
        for n in nodes:
            loc = plane.world_to_local((n.x, n.y, n.z))
            local_uv.append((loc[0], loc[1]))
        if not local_uv:
            return
        us = [p[0] for p in local_uv]
        vs = [p[1] for p in local_uv]
        plane.set_bounds(min(us), max(us), min(vs), max(vs))

    def _store_plane(self, plane: Plane) -> None:
        svc = getattr(self.app, "plane_service", None)
        if svc is not None:
            svc.add(plane)

    def _activate_plane(self, plane: Plane, *, apply_to_viewport: bool = False) -> None:
        svc = getattr(self.app, "plane_service", None)
        if svc is not None:
            svc.activate(plane, apply_to_viewport=apply_to_viewport)

    # ------------------------------------------------------------------
    # Eleman -> düzlem (Seçiliyse direkt üret, değilse pick_service başlat)
    # ------------------------------------------------------------------
    def element_to_plane(
        self,
        element_id: int = 0,
        kind: str = "poly",
        name: str = "",
        depth_minus: float = 500.0,
        depth_plus: float = 500.0,
        frame_local_12: bool = True,
        activate: bool = False,
    ) -> Plane | str | None:
        """
        Dönüş değerleri:
        - Plane: Eleman bulundu ve düzlem oluşturuldu.
        - "picking": Seçili eleman yoktu, sahneden seçim modu başlatıldı.
        - None: Hata oluştu (`last_error` içinde açıklama var).
        """
        self.last_error = None
        project = self.app.current_project
        if project is None:
            self.last_error = "Proje yok"
            return None

        element, resolved_kind, resolved_id = self._resolve_element_or_selection(
            project, element_id, kind
        )

        # Seçili eleman yoksa ve açık bir ID verilmediyse -> sahneden seçmesini iste
        if element is None and not element_id:
            if self._start_element_pick_for_plane(
                name=name,
                depth_minus=depth_minus,
                depth_plus=depth_plus,
                frame_local_12=frame_local_12,
                activate=activate,
            ):
                return "picking"
            self.last_error = "Düzlem oluşturmak için sahneden bir Polygon, Area veya Frame seçin."
            return None

        if element is None:
            self.last_error = f"{kind}#{element_id} bulunamadı"
            return None

        return self._build_plane_from_element(
            element=element,
            kind=resolved_kind,
            element_id=resolved_id,
            name=name,
            depth_minus=depth_minus,
            depth_plus=depth_plus,
            frame_local_12=frame_local_12,
            activate=activate,
        )

    def _build_plane_from_element(
        self,
        *,
        element,
        kind: str,
        element_id: int,
        name: str,
        depth_minus: float,
        depth_plus: float,
        frame_local_12: bool,
        activate: bool,
    ) -> Plane | None:
        try:
            if isinstance(element, Frame):
                if element.get_length() < 1e-12:
                    raise ValueError("Frame uzunluğu sıfır")
                axes = element.get_local_axes()
                x_axis = np.asarray(tuple(axes[0]), dtype=float)
                y_axis = np.asarray(tuple(axes[1] if frame_local_12 else axes[2]), dtype=float)
                origin = np.asarray((element.node_i.x, element.node_i.y, element.node_i.z), dtype=float)
                ucs = UCS.from_axes(origin, x_axis, y_axis)
                pts = [element.node_i, element.node_j]

            elif isinstance(element, (Area, Polygon)):
                pts = list(getattr(element, "points", None) or getattr(element, "nodes", None) or ())
                if len(pts) < 3:
                    raise ValueError("En az 3 köşe gerekli")
                coords = np.array([(p.x, p.y, p.z) for p in pts], dtype=float)
                origin = coords[0]

                # Newell yöntemi ile kararlı yüzey normali
                normal = np.zeros(3, dtype=float)
                m = len(coords)
                for i in range(m):
                    a, b = coords[i], coords[(i + 1) % m]
                    normal += np.array([
                        (a[1] - b[1]) * (a[2] + b[2]),
                        (a[2] - b[2]) * (a[0] + b[0]),
                        (a[0] - b[0]) * (a[1] + b[1]),
                    ])
                n_len = float(np.linalg.norm(normal))
                if n_len < 1e-12:
                    raise ValueError("Poligon dejenere (noktalar doğrusal)")
                unit_n = normal / n_len

                u_vec = None
                for p in coords[1:]:
                    cand = (p - origin) - unit_n * float(np.dot(p - origin, unit_n))
                    if float(np.linalg.norm(cand)) > 1e-12:
                        u_vec = cand / float(np.linalg.norm(cand))
                        break
                if u_vec is None:
                    raise ValueError("Poligon U ekseni belirlenemedi")
                v_vec = np.cross(unit_n, u_vec)
                ucs = UCS.from_axes(origin, u_vec, v_vec)

            else:
                raise TypeError(f"Desteklenmeyen eleman tipi: {type(element).__name__}")

            # Eleman sınırlarını yerel UV koordinatlarında hesapla
            local_uv = [ucs.world_to_local((p.x, p.y, p.z))[:2] for p in pts]
            us = [float(uv[0]) for uv in local_uv]
            vs = [float(uv[1]) for uv in local_uv]

            volume = ViewVolume(
                u_min=min(us),
                u_max=max(us),
                v_min=min(vs),
                v_max=max(vs),
                depth_minus=abs(float(depth_minus)),
                depth_plus=abs(float(depth_plus)),
                mode=VolumeClipMode.CLIP,
            )
            plane = Plane(
                name=name or f"{kind.capitalize()}_{element_id}",
                ucs=ucs,
                volume=volume,
            )
        except (ValueError, TypeError) as exc:
            self.last_error = f"Düzlem oluşturulamadı: {exc}"
            return None

        self._store_plane(plane)
        if activate:
            self._activate_plane(plane, apply_to_viewport=False)
        return plane

    @staticmethod
    def _classify_plane_source(el) -> tuple[str | None, int]:
        uid = int(getattr(el, "unique_id", 0) or 0)
        if isinstance(el, Polygon):
            return "poly", uid
        if isinstance(el, Area):
            return "area", uid
        if isinstance(el, Frame):
            return "frame", uid
        return None, 0

    def _resolve_element_or_selection(self, project, element_id: int, kind: str):
        if element_id and int(element_id) > 0:
            el = self._resolve_element(project, int(element_id), kind)
            return el, (kind or "poly").strip().lower(), int(element_id)

        eng = getattr(self.app, "engine", None)
        sel_mgr = getattr(eng, "sel_mgr", None) if eng is not None else None
        for el in (sel_mgr.get_selected() if sel_mgr is not None else ()):
            resolved_kind, uid = self._classify_plane_source(el)
            if resolved_kind is not None:
                return el, resolved_kind, uid
        return None, kind, 0

    def _start_element_pick_for_plane(
        self,
        *,
        name: str,
        depth_minus: float,
        depth_plus: float,
        frame_local_12: bool,
        activate: bool,
    ) -> bool:
        pick = getattr(self.app, "pick_service", None)
        if pick is None:
            return False

        def _on_done(ctx: PickContext) -> None:
            if not ctx.elements:
                return
            el = ctx.elements[0]
            kind, uid = self._classify_plane_source(el)
            if kind is None:
                notify(self.app, "Seçilen elemandan düzlem üretilemiyor.", "warn")
                return
            plane = self._build_plane_from_element(
                element=el,
                kind=kind,
                element_id=uid,
                name=name,
                depth_minus=depth_minus,
                depth_plus=depth_plus,
                frame_local_12=frame_local_12,
                activate=activate,
            )
            if plane is not None:
                notify(self.app, f"Düzlem oluşturuldu: {plane.name}", "success")

        pick.pick_workflow(
            steps=[
                PickStep(
                    kind="element",
                    prompt="Düzlem oluşturmak için bir Polygon, Area veya Frame seçin",
                    allowed_types=(Polygon, Area, Frame),
                )
            ],
            on_done=_on_done,
            title="Elemandan Düzlem",
        )
        return True