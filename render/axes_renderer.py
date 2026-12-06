# render/local_axes_renderer.py
from __future__ import annotations

import ctypes

from pyglm import glm
import numpy as np
from OpenGL.GL import (
    GL_ARRAY_BUFFER,
    GL_FALSE,
    GL_FLOAT,
    GL_LINES,
    GL_STATIC_DRAW,
    GL_TRIANGLES,
    glBindBuffer,
    glBindVertexArray,
    glBufferData,
    glDeleteBuffers,
    glDeleteVertexArrays,
    glDrawArrays,
    glEnableVertexAttribArray,
    glGenBuffers,
    glGenVertexArrays,
    glVertexAttribPointer,
)

from logging_config import CadLogger
logger = CadLogger.get(__name__)


AXIS_COLORS = {
    1: (1.00, 0.15, 0.15),   # kırmızı
    2: (0.20, 1.00, 0.30),   # yeşil
    3: (0.00, 0.90, 1.00),   # cyan
}


class LocalAxesRenderer:
    _VERTEX_COUNT = 6
    _VERTEX_FLOATS = 6   # pos(3) + color(3)
    _STRIDE = _VERTEX_FLOATS * 4  # byte

    def __init__(self, shader):
        self.shader = shader
        self.vao = 0
        self.vbo = 0
        self._initialized = False
        self._u_mvp_loc = -1
        self._line_width = 2.0

    def init_gl(self) -> bool:
        if self._initialized:
            return True
        if self.shader is None:
            logger.error("[LocalAxes] Shader None — init iptal")
            return False
        try:
            data = self._build_unit_axes()
            self._upload_geometry(data)
            loc = self.shader.get_loc("u_mvp")
            self._u_mvp_loc = loc if loc is not None else -1
            if self._u_mvp_loc == -1:
                logger.info("[LocalAxes] shader'da 'u_mvp' uniform'u bulunamadı")
            self._initialized = True
            logger.info(f"[LocalAxes] Hazır — {self._VERTEX_COUNT} vertex, "
                        f"u_mvp_loc={self._u_mvp_loc}")
            return True

        except Exception:
            logger.exception("[LocalAxes] init_gl hatası")
            self._safe_cleanup()
            return False

    def _build_unit_axes(self) -> np.ndarray:
        r = AXIS_COLORS[1]
        g = AXIS_COLORS[2]
        c = AXIS_COLORS[3]

        verts = []
        # Çizgiler (6 vertex)
        for axis, color in (
            ((1.0, 0.0, 0.0), r),
            ((0.0, 1.0, 0.0), g),
            ((0.0, 0.0, 1.0), c),
        ):
            verts.extend([0.0, 0.0, 0.0, *color])
            verts.extend([*axis, *color])

        # Ok başları (her eksen için 3 vertex = üçgen)
        head_len = 0.15
        head_w = 0.05
        for axis, color in (
            ((1.0, 0.0, 0.0), r),
            ((0.0, 1.0, 0.0), g),
            ((0.0, 0.0, 1.0), c),
        ):
            ax = np.array(axis, dtype=float)
            tip = ax
            base_pt = ax * (1.0 - head_len)
            # Dik vektör
            if abs(ax[2]) < 0.9:
                perp = np.cross(ax, [0.0, 0.0, 1.0])
            else:
                perp = np.cross(ax, [0.0, 1.0, 0.0])
            perp /= np.linalg.norm(perp)
            left = base_pt + perp * head_w
            right = base_pt - perp * head_w
            verts.extend([*tip, *color])
            verts.extend([*left, *color])
            verts.extend([*right, *color])

        return np.array(verts, dtype=np.float32)

    def _upload_geometry(self, data: np.ndarray) -> None:
        self.vao = glGenVertexArrays(1)
        self.vbo = glGenBuffers(1)
        glBindVertexArray(self.vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)
        glBufferData(GL_ARRAY_BUFFER, data.nbytes, data, GL_STATIC_DRAW)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, self._STRIDE, ctypes.c_void_p(0))
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, self._STRIDE, ctypes.c_void_p(12))
        glEnableVertexAttribArray(1)
        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)

    def draw(self, mvp: glm.mat4) -> None:
        if not self._initialized or self._u_mvp_loc == -1:
            return
        from OpenGL.GL import glUniformMatrix4fv
        glUniformMatrix4fv(self._u_mvp_loc, 1, GL_FALSE, glm.value_ptr(mvp))
        glBindVertexArray(self.vao)
        glDrawArrays(GL_LINES, 0, 6)          # 3 eksen çizgisi
        glDrawArrays(GL_TRIANGLES, 6, 9)      # 3 ok başı
        glBindVertexArray(0)

    def draw_many(self, mvps) -> None:
        if not self._initialized or self._u_mvp_loc == -1:
            return
        from OpenGL.GL import glUniformMatrix4fv
        glBindVertexArray(self.vao)
        for mvp in mvps:
            glUniformMatrix4fv(self._u_mvp_loc, 1, GL_FALSE, glm.value_ptr(mvp))
            glDrawArrays(GL_LINES, 0, 6)
            glDrawArrays(GL_TRIANGLES, 6, 9)
        glBindVertexArray(0)

    def set_line_width(self, width: float) -> None:
        self._line_width = max(1.0, min(float(width), 10.0))

    def line_width(self) -> float:
        return self._line_width

    def cleanup(self) -> None:
        if self.vao:
            try:
                glDeleteVertexArrays(1, [self.vao])
            except Exception:
                pass
            self.vao = 0
        if self.vbo:
            try:
                glDeleteBuffers(1, [self.vbo])
            except Exception:
                pass
            self.vbo = 0
        self._initialized = False
