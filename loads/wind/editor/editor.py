# loads/wind/editor/editor.py
"""
NoGL Zone Editörü — state + API.
UI'dan bağımsız; Qt/imgui/PIL ile kullanılabilir.
"""
from dataclasses import dataclass, field

import numpy as np

from loads.wind.geometry import make_local_sys
from loads.wind.zone import Zone
from loads.wind.editor.camera import Camera
from loads.wind.editor.history import ZoneHistory
from loads.wind.editor.operations import change_label, merge_zones, move_vertex, split_zone
from loads.wind.editor.picker import pick_vertex_screen, pick_zone_screen
from loads.wind.editor.renderer import render_scene


@dataclass
class EditorState:
    selected_zone_idx: int | None = None
    selected_vertex_idx: int | None = None
    hover_zone_idx: int | None = None
    hover_vertex_idx: int | None = None
    edit_mode: str = "select"   # "select" | "move_vertex" | "split"
    show_labels: bool = True
    show_vertices: bool = False
    active_direction: str = "x+"


class ZoneEditor:
    def __init__(self, zones: list[Zone], camera: Camera | None = None, project=None):
        self.zones: list[Zone] = [self._copy(z) for z in zones]
        self.original_zones: list[Zone] = [self._copy(z) for z in zones]
        self.camera = camera or Camera()
        self.state = EditorState()
        self.history = ZoneHistory()
        self._status = ""
        self._dirty = False
        self._project = project

        # Kamerayı zone'lara sığdır
        if self.zones:
            all_pts = np.vstack([np.asarray(z.coords) for z in self.zones])
            self.camera.fit(all_pts)

    @staticmethod
    def _copy(z: Zone) -> Zone:
        return Zone(
            label=z.label,
            coords=np.asarray(z.coords, dtype=float).copy(),
            surface=z.surface,
            table_type=z.table_type,
            table_type_dir=z.table_type_dir,
            pitch=z.pitch,
            kind=z.kind,
            index=z.index,
        )

    # ------------------------------------------------------------------
    # Seçim
    # ------------------------------------------------------------------

    def click(self, sx: float, sy: float, width: int, height: int) -> None:
        """Ekran koordinatında tıklama."""
        if self.state.edit_mode == "move_vertex" and self.state.selected_zone_idx is not None:
            zone = self.zones[self.state.selected_zone_idx]
            vidx = pick_vertex_screen(self.camera, zone, sx, sy, width, height)
            if vidx is not None:
                self.state.selected_vertex_idx = vidx
                self._status = f"Vertex {vidx} seçildi"
                return

        idx, _ = pick_zone_screen(self.camera, self.zones, sx, sy, width, height)
        self.state.selected_zone_idx = idx
        self.state.selected_vertex_idx = None
        if idx is not None:
            self._status = f"Zone {self.zones[idx].label} seçildi"
        else:
            self._status = ""

    def hover(self, sx: float, sy: float, width: int, height: int) -> None:
        """Ekran koordinatında hover."""
        idx, _ = pick_zone_screen(self.camera, self.zones, sx, sy, width, height)
        self.state.hover_zone_idx = idx

        if idx is not None and idx == self.state.selected_zone_idx:
            vidx = pick_vertex_screen(
                self.camera, self.zones[idx], sx, sy, width, height
            )
            self.state.hover_vertex_idx = vidx
        else:
            self.state.hover_vertex_idx = None

    # ------------------------------------------------------------------
    # Düzenleme
    # ------------------------------------------------------------------

    def drag_vertex(self, sx: float, sy: float, width: int, height: int) -> None:
        """Vertex sürükleme — ray'i vertex düzlemine projekte et."""
        if self.state.selected_zone_idx is None or self.state.selected_vertex_idx is None:
            return

        zone = self.zones[self.state.selected_zone_idx]
        coords = np.asarray(zone.coords, dtype=float)
        vertex_pos = coords[self.state.selected_vertex_idx]

        ray_o, ray_d = self.camera.screen_to_ray(sx, sy, width, height)

        # Vertex'in bulunduğu düzleme ray projeksiyonu
        # Zone düzlemi normali
        
        try:
            local_sys = make_local_sys(zone.coords)
            normal = local_sys["normal"]
        except ValueError:
            normal = np.array([0.0, 0.0, 1.0])

        denom = np.dot(normal, ray_d)
        if abs(denom) < 1e-9:
            return
        t = np.dot(vertex_pos - ray_o, normal) / denom
        new_pos = ray_o + t * ray_d

        before = [self._copy(z) for z in self.zones]
        self.zones[self.state.selected_zone_idx] = move_vertex(
            zone, self.state.selected_vertex_idx, new_pos
        )
        after = [self._copy(z) for z in self.zones]
        self.history.push(f"Vertex {self.state.selected_vertex_idx} taşındı", before, after)
        self._dirty = True

    def merge_selected(self, other_idx: int) -> None:
        if self.state.selected_zone_idx is None:
            self._status = "Önce zone seçin"
            return
        i, j = self.state.selected_zone_idx, other_idx
        if i == j:
            return
        before = [self._copy(z) for z in self.zones]
        merged = merge_zones([self.zones[i], self.zones[j]])
        new_zones = [self.zones[k] for k in range(len(self.zones)) if k not in (i, j)]
        new_zones.insert(min(i, j), merged)
        self.zones = new_zones
        after = [self._copy(z) for z in self.zones]
        self.history.push(f"Zone {i} + {j} birleştirildi", before, after)
        self.state.selected_zone_idx = min(i, j)
        self._dirty = True

    def split_selected(self, line_p1: np.ndarray, line_p2: np.ndarray) -> None:
        if self.state.selected_zone_idx is None:
            self._status = "Önce zone seçin"
            return
        i = self.state.selected_zone_idx
        before = [self._copy(z) for z in self.zones]
        try:
            z1, z2 = split_zone(self.zones[i], line_p1, line_p2)
        except ValueError as e:
            self._status = f"Bölme başarısız: {e}"
            return
        self.zones = self.zones[:i] + [z1, z2] + self.zones[i + 1:]
        after = [self._copy(z) for z in self.zones]
        self.history.push(f"Zone {i} bölündü", before, after)
        self._dirty = True

    def change_selected_label(self, new_label: str, new_table_type: str | None = None) -> None:
        if self.state.selected_zone_idx is None:
            return
        i = self.state.selected_zone_idx
        before = [self._copy(z) for z in self.zones]
        self.zones[i] = change_label(self.zones[i], new_label, new_table_type)
        after = [self._copy(z) for z in self.zones]
        self.history.push(f"Zone {i} label → {new_label}", before, after)
        self._dirty = True

    def undo(self) -> None:
        zones = self.history.undo()
        if zones is not None:
            self.zones = zones
            self._dirty = True

    def redo(self) -> None:
        zones = self.history.redo()
        if zones is not None:
            self.zones = zones
            self._dirty = True

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, width: int = 800, height: int = 600):
        """PIL Image döner — UI'da gösterilebilir."""
        return render_scene(
            camera=self.camera,
            zones=self.zones,
            width=width,
            height=height,
            selected_idx=self.state.selected_zone_idx,
            hover_idx=self.state.hover_zone_idx,
            show_labels=self.state.show_labels,
            show_vertices=self.state.show_vertices,
        )

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def export_to_project(self, project, direction_key: str | None = None) -> None:
        """Düzenlenmiş zone'ları LoadManager'a yazar (WindSceneAdapter ile)."""
        from tools.wind_scene_adapter import WindSceneAdapter

        key = direction_key or self.state.active_direction.upper()
        WindSceneAdapter.store_zones(
            project=project,
            direction_key=key,
            zones=self.zones,
            engine_data=None,  # opsiyonel
        )
        self._status = f"{len(self.zones)} zone yazıldı ({key})"
        self._dirty = False