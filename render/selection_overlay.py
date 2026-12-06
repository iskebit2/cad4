# render/selection_overlay.py
from __future__ import annotations

import ctypes

import numpy as np
from OpenGL.GL import *
from pyglm import glm

from render.thick_line import ThickLineBatch, ThickLineProgram, compile_program


class SelectionOverlay:
    """
    Seçim görünümü:
      * Çizgi tipi elemanlar: elemanın KENDİ rengi bozulmaz, altında/çevresinde mavi halo.
      * Node/Point: etrafında ince, kesik, yumuşak kenarlı halka.

    Halo çizimi iki aşamalı stencil ile yapılır:
      A) çizginin çekirdeğini (CORE_WIDTH_PX) stencil'a damgala, renk yazma
      B) halo'yu sadece damgasız piksellere çiz, çizdiği pikseli de damgala
    Sonuç: halo çekirdeğin üstüne binmez, kesişen halolar koyulaşmaz, çizim sırası önemsizdir.
    """

    # --- halo ---
    HALO_WIDTH_PX = 10.0
    HALO_ALPHA = 0.28
    HALO_COLOR = (0.66, 0.66, 0.66)
    CORE_WIDTH_PX = 3.0          # sahnedeki çizginin kalınlığına yakın tut

    # --- node halkası ---
    RING_RADIUS_PX = 13.0
    RING_THICKNESS_PX = 2.0
    RING_DASH_COUNT = 16.0
    RING_DASH_FILL = 0.60
    RING_COLOR = (0.66, 0.66, 0.66)
    RING_ALPHA = 1.00

    # Bu renderer'lar nokta tipidir: çizgi yerine halka alır (AABB kutusu çizilmez)
    POINT_RENDERER_NAMES = ("NodeRenderer", "PointRenderer")

    RING_VERT = """
#version 330 core
layout(location=0) in vec2 aCorner;    // -1..1
layout(location=1) in vec3 aCenter;    // instance
uniform mat4 mvp;
uniform vec2 uViewport;
uniform float uRadiusPx;
out vec2 vPx;
const float PAD = 2.0;
void main() {
    vec4 c = mvp * vec4(aCenter, 1.0);
    if (c.z < -c.w) {                           // kameranın arkasında
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        vPx = vec2(0.0);
        return;
    }
    vec2 px = aCorner * (uRadiusPx + PAD);
    vPx = px;
    c.xy += px * 2.0 / uViewport * c.w;
    gl_Position = c;
}
"""

    RING_FRAG = """
#version 330 core
in vec2 vPx;
uniform vec3 uColor;
uniform float uAlpha;
uniform float uRadiusPx;
uniform float uThickPx;
uniform float uDashCount;
uniform float uDashFill;
out vec4 fragColor;
void main() {
    float r = length(vPx);
    float r0 = uRadiusPx - uThickPx * 0.5;                       // halka orta çizgisi
    float ring = clamp(uThickPx * 0.5 - abs(r - r0) + 0.5, 0.0, 1.0);
    if (ring <= 0.0) discard;

    float a = (atan(vPx.y, vPx.x) + 3.14159265) / 6.28318530;
    float dd = fract(a * uDashCount);
    float aa = uDashCount / (6.28318530 * r0);                   // ~1 px, dilim birimiyle
    float dash = smoothstep(0.0, aa, dd) * (1.0 - smoothstep(uDashFill - aa, uDashFill, dd));
    float alpha = ring * dash;
    if (alpha <= 0.0) discard;
    fragColor = vec4(uColor, uAlpha * alpha);
}
"""

    _RING_QUAD = np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype=np.float32)

    def __init__(self):
        self.line_program = ThickLineProgram()
        self.line_batch = ThickLineBatch()
        self._dirty = True
        self._pairs_provider = None

        self.ring_program = compile_program(self.RING_VERT, self.RING_FRAG)
        gl = lambda n: glGetUniformLocation(self.ring_program, n)  # noqa: E731
        self._r_mvp = gl("mvp")
        self._r_viewport = gl("uViewport")
        self._r_radius = gl("uRadiusPx")
        self._r_thick = gl("uThickPx")
        self._r_color = gl("uColor")
        self._r_alpha = gl("uAlpha")
        self._r_dashc = gl("uDashCount")
        self._r_dashf = gl("uDashFill")

        self.ring_vao = None
        self.ring_vbo = None
        self.ring_quad_vbo = None
        self.ring_count = 0

    # ------------------------------------------------------------------ veri
    def bind_pairs_provider(self, fn):
        self._pairs_provider = fn

    def mark_dirty(self):
        self._dirty = True

    def _is_point_renderer(self, renderer) -> bool:
        return type(renderer).__name__ in self.POINT_RENDERER_NAMES

    def rebuild(self):
        self._dirty = False
        if self._pairs_provider is None:
            return
        chunks, centers = [], []
        for renderer, elements in self._pairs_provider():
            if renderer is None:
                continue
            is_point = self._is_point_renderer(renderer)
            for e in elements:
                if not getattr(e, "is_selected", False):
                    continue
                if is_point:
                    c = self._element_center(renderer, e)
                    if c is not None:
                        centers.append(c)
                    continue
                seg = renderer.build_selection_lines(e)
                if seg is not None and len(seg) > 0:
                    chunks.append(np.asarray(seg, dtype=np.float32).reshape(-1, 6))
        self.line_batch.upload(np.concatenate(chunks) if chunks else None)
        self._upload_rings(centers)

    @staticmethod
    def _element_center(renderer, e):
        box = getattr(renderer, "elem_to_bounds", {}).get(e.unique_id)
        if box is None:
            return None
        return ((box[0] + box[1]) * 0.5).astype(np.float32)

    def _upload_rings(self, centers):
        if not centers:
            self.ring_count = 0
            return
        data = np.ascontiguousarray(np.asarray(centers, dtype=np.float32).reshape(-1, 3))
        if self.ring_vao is None:
            self.ring_vao = glGenVertexArrays(1)
            self.ring_quad_vbo = glGenBuffers(1)
            self.ring_vbo = glGenBuffers(1)
            glBindVertexArray(self.ring_vao)
            glBindBuffer(GL_ARRAY_BUFFER, self.ring_quad_vbo)
            glBufferData(GL_ARRAY_BUFFER, self._RING_QUAD.nbytes, self._RING_QUAD, GL_STATIC_DRAW)
            glEnableVertexAttribArray(0)
            glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 8, ctypes.c_void_p(0))
            glBindBuffer(GL_ARRAY_BUFFER, self.ring_vbo)
            glEnableVertexAttribArray(1)
            glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, 12, ctypes.c_void_p(0))
            glVertexAttribDivisor(1, 1)
            glBindVertexArray(0)
            glBindBuffer(GL_ARRAY_BUFFER, 0)
        glBindBuffer(GL_ARRAY_BUFFER, self.ring_vbo)
        glBufferData(GL_ARRAY_BUFFER, data.nbytes, data, GL_DYNAMIC_DRAW)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        self.ring_count = len(data)

    # ----------------------------------------------------------------- çizim
    def render(self, mvp, viewport_w, viewport_h):
        """viewport_w/h: FRAMEBUFFER pikseli (glfw.get_framebuffer_size)."""
        if self._dirty:
            self.rebuild()
        glDisable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        if self.line_batch.vcount > 0:
            self._render_halo(mvp, viewport_w, viewport_h)
        if self.ring_count > 0:
            self._render_rings(mvp, viewport_w, viewport_h)

        glEnable(GL_DEPTH_TEST)

    def _render_halo(self, mvp, vw, vh):
        lp = self.line_program
        lp.use()
        lp.set_mvp(mvp)
        lp.set_viewport(vw, vh)

        glEnable(GL_STENCIL_TEST)
        glStencilMask(0xFF)
        glClear(GL_STENCIL_BUFFER_BIT)

        # A) çekirdekleri damgala (ekrana renk yazma)
        glColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE)
        glStencilFunc(GL_ALWAYS, 1, 0xFF)
        glStencilOp(GL_KEEP, GL_KEEP, GL_REPLACE)
        lp.set_width(self.CORE_WIDTH_PX)
        lp.set_hard_edge(True)
        lp.set_color(self.HALO_COLOR, 1.0)
        self.line_batch.draw()
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)

        # B) halo: damgasız piksellere, çizdiğini de damgala (çift karışım yok)
        glStencilFunc(GL_NOTEQUAL, 1, 0xFF)
        glStencilOp(GL_KEEP, GL_KEEP, GL_REPLACE)
        lp.set_width(self.HALO_WIDTH_PX)
        lp.set_hard_edge(False)
        lp.set_color(self.HALO_COLOR, self.HALO_ALPHA)
        self.line_batch.draw()

        glDisable(GL_STENCIL_TEST)

    def _render_rings(self, mvp, vw, vh):
        glUseProgram(self.ring_program)
        glUniformMatrix4fv(self._r_mvp, 1, GL_FALSE, glm.value_ptr(mvp))
        glUniform2f(self._r_viewport, float(vw), float(vh))
        glUniform1f(self._r_radius, self.RING_RADIUS_PX)
        glUniform1f(self._r_thick, self.RING_THICKNESS_PX)
        glUniform3f(self._r_color, *self.RING_COLOR)
        glUniform1f(self._r_alpha, self.RING_ALPHA)
        glUniform1f(self._r_dashc, self.RING_DASH_COUNT)
        glUniform1f(self._r_dashf, self.RING_DASH_FILL)
        glBindVertexArray(self.ring_vao)
        glDrawArraysInstanced(GL_TRIANGLE_STRIP, 0, 4, self.ring_count)
        glBindVertexArray(0)

    def cleanup(self):
        self.line_batch.cleanup()
        for buf in (self.ring_vbo, self.ring_quad_vbo):
            if buf and glIsBuffer(buf):
                glDeleteBuffers(1, [int(buf)])
        if self.ring_vao and glIsVertexArray(self.ring_vao):
            glDeleteVertexArrays(1, [int(self.ring_vao)])
        self.ring_vao = self.ring_vbo = self.ring_quad_vbo = None
        self.ring_count = 0
