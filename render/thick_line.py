# render/thick_line.py
from __future__ import annotations

import ctypes

import numpy as np
from OpenGL.GL import *
from pyglm import glm


def compile_program(vert: str, frag: str) -> int:
    """Shader derler; hata varsa sessizce siyah ekran yerine log ile patlar."""
    def _shader(kind, src):
        s = glCreateShader(kind)
        glShaderSource(s, src)
        glCompileShader(s)
        if not glGetShaderiv(s, GL_COMPILE_STATUS):
            raise RuntimeError(glGetShaderInfoLog(s).decode(errors="replace"))
        return s

    vs = _shader(GL_VERTEX_SHADER, vert)
    fs = _shader(GL_FRAGMENT_SHADER, frag)
    p = glCreateProgram()
    glAttachShader(p, vs)
    glAttachShader(p, fs)
    glLinkProgram(p)
    if not glGetProgramiv(p, GL_LINK_STATUS):
        raise RuntimeError(glGetProgramInfoLog(p).decode(errors="replace"))
    glDeleteShader(vs)
    glDeleteShader(fs)
    return p


class ThickLineProgram:

    # Her segment = 1 instance (24 bayt). Quad 4 köşe, GL_TRIANGLE_STRIP.
    VERT = """
#version 330 core
layout(location=0) in vec2 aCorner;   // x: uç (0/1), y: yan (-1/+1)
layout(location=1) in vec3 aPos0;     // instance
layout(location=2) in vec3 aPos1;     // instance
uniform mat4 mvp;
uniform vec2 uViewport;
uniform float uLineWidthPx;
out vec2 vLocal;
flat out float vLen;
const float PAD = 1.5;   // kenar yumuşatma payı (px)

void main() {
    vec4 c0 = mvp * vec4(aPos0, 1.0);
    vec4 c1 = mvp * vec4(aPos1, 1.0);

    // near düzlemine kırp (z >= -w): kameranın arkasındaki uç patlamasın
    float d0 = c0.z + c0.w;
    float d1 = c1.z + c1.w;
    if (d0 < 0.0 && d1 < 0.0) {
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        vLocal = vec2(0.0); vLen = 0.0;
        return;
    }
    if (d0 < 0.0) c0 = mix(c0, c1, d0 / (d0 - d1));
    else if (d1 < 0.0) c1 = mix(c1, c0, d1 / (d1 - d0));

    // Her şey PİKSEL uzayında: dik yön ancak burada gerçekten dik olur
    vec2 s0 = (c0.xy / c0.w * 0.5 + 0.5) * uViewport;
    vec2 s1 = (c1.xy / c1.w * 0.5 + 0.5) * uViewport;
    vec2 d = s1 - s0;
    float len = length(d);
    vec2 dir = len > 1e-4 ? d / len : vec2(1.0, 0.0);
    vec2 nrm = vec2(-dir.y, dir.x);

    float h = uLineWidthPx * 0.5 + PAD;
    float e = aCorner.x;
    vec2 s = mix(s0, s1, e) + dir * (e * 2.0 - 1.0) * h + nrm * aCorner.y * h;

    vec2 rel = s - s0;
    vLocal = vec2(dot(rel, dir), dot(rel, nrm));
    vLen = len;

    float z = mix(c0.z / c0.w, c1.z / c1.w, e);
    gl_Position = vec4(s / uViewport * 2.0 - 1.0, z, 1.0);
}
"""

    FRAG = """
#version 330 core
in vec2 vLocal;
flat in float vLen;
uniform vec3 uColor;
uniform float uAlpha;
uniform float uLineWidthPx;
uniform float uHardEdge;     // 1: yumuşatma yok (stencil damgalama için)
out vec4 fragColor;

void main() {
    // Kapsül: uçlarda yarım daire, kenarda 1 px'lik yumuşak geçiş
    float dx = max(max(-vLocal.x, vLocal.x - vLen), 0.0);
    float dist = length(vec2(dx, vLocal.y));
    float cov = clamp(uLineWidthPx * 0.5 - dist + 0.5, 0.0, 1.0);
    if (uHardEdge > 0.5) {
        if (cov < 0.5) discard;
        fragColor = vec4(uColor, uAlpha);
        return;
    }
    if (cov <= 0.0) discard;
    fragColor = vec4(uColor, uAlpha * cov);
}
"""

    def __init__(self):
        self.program = compile_program(self.VERT, self.FRAG)
        self._u_mvp = glGetUniformLocation(self.program, "mvp")
        self._u_viewport = glGetUniformLocation(self.program, "uViewport")
        self._u_width = glGetUniformLocation(self.program, "uLineWidthPx")
        self._u_color = glGetUniformLocation(self.program, "uColor")
        self._u_alpha = glGetUniformLocation(self.program, "uAlpha")
        self._u_hard = glGetUniformLocation(self.program, "uHardEdge")

    def use(self):
        glUseProgram(self.program)

    def set_mvp(self, mvp):
        glUniformMatrix4fv(self._u_mvp, 1, GL_FALSE, glm.value_ptr(mvp))

    def set_viewport(self, w, h):
        glUniform2f(self._u_viewport, float(w), float(h))

    def set_width(self, px):
        glUniform1f(self._u_width, float(px))

    def set_color(self, rgb, alpha):
        glUniform3f(self._u_color, float(rgb[0]), float(rgb[1]), float(rgb[2]))
        glUniform1f(self._u_alpha, float(alpha))

    def set_hard_edge(self, on: bool):
        glUniform1f(self._u_hard, 1.0 if on else 0.0)


class ThickLineBatch:
    """(N,6) segment dizisi: [x0,y0,z0,x1,y1,z1]. Instanced: segment başına 24 bayt."""

    _QUAD = np.array([0, -1, 0, 1, 1, -1, 1, 1], dtype=np.float32)

    def __init__(self):
        self.vao = None
        self.vbo = None
        self.quad_vbo = None
        self.count = 0

    @property
    def vcount(self):           # eski kodla uyum: "çizilecek bir şey var mı"
        return self.count

    def _init_gl(self):
        self.vao = glGenVertexArrays(1)
        self.quad_vbo = glGenBuffers(1)
        self.vbo = glGenBuffers(1)
        glBindVertexArray(self.vao)

        glBindBuffer(GL_ARRAY_BUFFER, self.quad_vbo)
        glBufferData(GL_ARRAY_BUFFER, self._QUAD.nbytes, self._QUAD, GL_STATIC_DRAW)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 8, ctypes.c_void_p(0))

        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, 24, ctypes.c_void_p(0))
        glVertexAttribDivisor(1, 1)
        glEnableVertexAttribArray(2)
        glVertexAttribPointer(2, 3, GL_FLOAT, GL_FALSE, 24, ctypes.c_void_p(12))
        glVertexAttribDivisor(2, 1)

        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)

    def upload(self, segments):
        if segments is None or len(segments) == 0:
            self.count = 0
            return
        data = np.ascontiguousarray(segments, dtype=np.float32).reshape(-1, 6)
        if self.vao is None:
            self._init_gl()
        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)
        glBufferData(GL_ARRAY_BUFFER, data.nbytes, data, GL_DYNAMIC_DRAW)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        self.count = len(data)

    def draw(self):
        if self.count == 0 or self.vao is None:
            return
        glBindVertexArray(self.vao)
        glDrawArraysInstanced(GL_TRIANGLE_STRIP, 0, 4, self.count)
        glBindVertexArray(0)

    def cleanup(self):
        for buf in (self.vbo, self.quad_vbo):
            if buf and glIsBuffer(buf):
                glDeleteBuffers(1, [int(buf)])
        if self.vao and glIsVertexArray(self.vao):
            glDeleteVertexArrays(1, [int(self.vao)])
        self.vao = self.vbo = self.quad_vbo = None
        self.count = 0
