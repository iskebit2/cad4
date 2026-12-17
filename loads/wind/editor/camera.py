# loads/wind/editor/camera.py
"""
CPU tabanlı 3D kamera — orbit, pan, zoom.
OpenGL gerekmez; sadece numpy + projeksiyon matrisi.
"""
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Camera:
    """
    Orbit kamera.

    target: bakılan nokta (3D)
    distance: kamera-target mesafesi
    azimuth: yatay açı (derece)
    elevation: dikey açı (derece)
    fov: görüş açısı (derece)
    """
    target: np.ndarray = field(default_factory=lambda: np.array([0.0, 0.0, 0.0]))
    distance: float = 50000.0
    azimuth: float = 45.0
    elevation: float = 30.0
    fov: float = 45.0
    near: float = 1.0
    far: float = 1e9

    def __post_init__(self):
        self.target = np.asarray(self.target, dtype=float)

    # ------------------------------------------------------------------
    # Kamera matrisleri
    # ------------------------------------------------------------------

    def eye(self) -> np.ndarray:
        """Kamera pozisyonu (3D)."""
        az = np.radians(self.azimuth)
        el = np.radians(self.elevation)
        x = self.distance * np.cos(el) * np.cos(az)
        y = self.distance * np.cos(el) * np.sin(az)
        z = self.distance * np.sin(el)
        return self.target + np.array([x, y, z])

    def view_matrix(self) -> np.ndarray:
        """Look-at view matrisi (4x4)."""
        eye = self.eye()
        f = self.target - eye
        f = f / np.linalg.norm(f)
        up = np.array([0.0, 0.0, 1.0])
        s = np.cross(f, up)
        s_norm = np.linalg.norm(s)
        if s_norm < 1e-12:
            # Kamera tam tepeden bakıyor — up'ı değiştir
            up = np.array([0.0, 1.0, 0.0])
            s = np.cross(f, up)
            s_norm = np.linalg.norm(s)
        s = s / s_norm
        u = np.cross(s, f)

        m = np.eye(4)
        m[0, :3] = s
        m[1, :3] = u
        m[2, :3] = -f
        m[0, 3] = -np.dot(s, eye)
        m[1, 3] = -np.dot(u, eye)
        m[2, 3] = np.dot(f, eye)
        return m

    def projection_matrix(self, aspect: float) -> np.ndarray:
        """Perspektif projeksiyon matrisi (4x4)."""
        f = 1.0 / np.tan(np.radians(self.fov) / 2.0)
        m = np.zeros((4, 4))
        m[0, 0] = f / aspect
        m[1, 1] = f
        m[2, 2] = (self.far + self.near) / (self.near - self.far)
        m[2, 3] = (2 * self.far * self.near) / (self.near - self.far)
        m[3, 2] = -1.0
        return m

    # ------------------------------------------------------------------
    # Projeksiyon
    # ------------------------------------------------------------------

    def project(self, points_3d: np.ndarray, width: int, height: int) -> np.ndarray:
        """
        3D noktaları ekran koordinatlarına projekte eder.
        Returns (N, 3): [screen_x, screen_y, depth]
        """
        pts = np.asarray(points_3d, dtype=float)
        if pts.ndim == 1:
            pts = pts[None, :]

        # Homojen koordinatlar
        ones = np.ones((len(pts), 1))
        hom = np.hstack([pts, ones])  # (N, 4)

        view = self.view_matrix()
        proj = self.projection_matrix(width / height)
        mvp = proj @ view

        clip = hom @ mvp.T  # (N, 4)
        ndc = clip[:, :3] / clip[:, 3:4]

        screen = np.zeros((len(pts), 3))
        screen[:, 0] = (ndc[:, 0] + 1.0) * 0.5 * width
        screen[:, 1] = (1.0 - ndc[:, 1]) * 0.5 * height  # Y ekranda ters
        screen[:, 2] = ndc[:, 2]  # depth (NDC)
        return screen

    def screen_to_ray(self, sx: float, sy: float, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
        """
        Ekran koordinatından 3D ray üretir.
        Returns (ray_origin, ray_direction).
        """
        # NDC
        ndc_x = (sx / width) * 2.0 - 1.0
        ndc_y = 1.0 - (sy / height) * 2.0

        view = self.view_matrix()
        proj = self.projection_matrix(width / height)
        inv = np.linalg.inv(proj @ view)

        # Near ve far noktaları
        near_clip = np.array([ndc_x, ndc_y, -1.0, 1.0])
        far_clip = np.array([ndc_x, ndc_y, 1.0, 1.0])

        near_world = inv @ near_clip
        far_world = inv @ far_clip
        near_world = near_world[:3] / near_world[3]
        far_world = far_world[:3] / far_world[3]

        ray_origin = near_world
        ray_dir = far_world - near_world
        ray_dir = ray_dir / np.linalg.norm(ray_dir)
        return ray_origin, ray_dir

    # ------------------------------------------------------------------
    # Kontrol
    # ------------------------------------------------------------------

    def orbit(self, dx: float, dy: float) -> None:
        """Mouse sürükleme ile döndürme."""
        self.azimuth -= dx * 0.5
        self.elevation = np.clip(self.elevation + dy * 0.5, -89.0, 89.0)

    def pan(self, dx: float, dy: float, width: int, height: int) -> None:
        """Mouse sürükleme ile kaydırma."""
        eye = self.eye()
        f = self.target - eye
        f = f / np.linalg.norm(f)
        up = np.array([0.0, 0.0, 1.0])
        s = np.cross(f, up)
        s = s / np.linalg.norm(s)
        u = np.cross(s, f)

        scale = self.distance * 0.002
        self.target = self.target - s * dx * scale + u * dy * scale

    def zoom(self, delta: float) -> None:
        """Tekerlek ile zoom."""
        self.distance = max(1.0, self.distance * (1.0 - delta * 0.1))

    def fit(self, points_3d: np.ndarray) -> None:
        """Kamerayı noktalara sığdır."""
        pts = np.asarray(points_3d, dtype=float)
        if len(pts) == 0:
            return
        mins = pts.min(axis=0)
        maxs = pts.max(axis=0)
        center = (mins + maxs) / 2.0
        extent = max(np.linalg.norm(maxs - mins), 1.0)
        self.target = center
        self.distance = extent * 2.0