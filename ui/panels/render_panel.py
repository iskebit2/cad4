# ui/widgets/render_panel.py
from __future__ import annotations

import ctypes
import numpy as np
from imgui_bundle import imgui
from OpenGL.GL import *
from pyglm import glm

from app.settings.categories import Category
from logging_config import CadLogger
logger = CadLogger.get(__name__)

V2 = imgui.ImVec2
BAR = 24


class RenderPanel:
    panel_name = "render_panel"
    title = "3D Render"
    category = Category.TOOLS
    context = ("app",)

    default_width = 900.0
    default_height = 700.0
    default_pos = (40.0, 40.0)

    def __init__(self, app=None, title: str | None = None):
        self.app = app
        if title:
            self.title = title
        self.visible = False

        self.grid_axis = "xy"
        self.grid_level: float | None = None
        self.depth = 100.0

        self._fbo = None
        self._tex = None
        self._depth_rb = None
        self._w = 0
        self._h = 0

        self._shader = None
        self._clip_plane = np.array([0.0, 0.0, 1.0, 0.0], dtype=np.float32)

        self._cam_yaw = 35.0
        self._cam_pitch = 25.0
        self._cam_dist = 25000.0
        self._cam_target = np.zeros(3, dtype=np.float32)

        self._last_mouse = None

    # ------------------------------------------------------------------
    @property
    def project(self):
        return getattr(self.app, "current_project", None) if self.app else None

    @property
    def renderer(self):
        eng = self.app.engine
        rr= eng.pipeline
        return getattr(rr, "math_model_renderer", None) if self.app else None

    # ------------------------------------------------------------------
    def draw(self) -> None:
        if not self.visible:
            return
        imgui.set_next_window_size(V2(self.default_width, self.default_height),
                                   imgui.Cond_.first_use_ever)
        expanded, opened = imgui.begin(f"{self.title}##render_{id(self)}", True)
        if expanded:
            self._draw_body()
        imgui.end()
        if opened is False:
            self.visible = False

    # ------------------------------------------------------------------
    def _draw_body(self) -> None:
        proj = self.project
        if proj is None:
            imgui.text_disabled("Aktif proje yok")
            return
        if self.renderer is None:
            imgui.text_disabled("Renderer yok (app.element_renderer)")
            return

        self._draw_toolbar(proj)

        sz = imgui.get_content_region_avail()
        w, h = int(sz.x), int(sz.y)
        if w <= 0 or h <= 0:
            return

        self._ensure_fbo(w, h)
        self._render_scene(proj, w, h)

        imgui.image(imgui.ImTextureRef(self._tex), V2(w, h),
            V2(0, 1), V2(1, 0))  # Dikey çevirme
        self._handle_camera_input(h)

    # ------------------------------------------------------------------
    def _draw_toolbar(self, proj) -> None:
        grid = getattr(proj, "grid", None)
        planes = self._grid_planes(grid)
        label = "Düzlem"
        if self.grid_level is not None:
            label = f"{self.grid_axis.upper()} @ {self.grid_level:g}"
        if imgui.button(f"{label}##rp_plane"):
            imgui.open_popup("##rp_plane_popup")
        if imgui.begin_popup("##rp_plane_popup"):
            for axis, lvl in planes:
                sel = (axis == self.grid_axis and self.grid_level is not None
                       and abs(self.grid_level - lvl) < 1e-6)
                clicked, _sel = imgui.menu_item(f"{axis.upper()} @ {lvl:g}", "", sel)
                if clicked:
                    self.grid_axis = axis
                    self.grid_level = lvl
            imgui.end_popup()

        imgui.same_line()
        imgui.set_next_item_width(90)
        ch, v = imgui.input_float("##rp_depth", float(self.depth), 10.0, 100.0, "%.0f")
        if ch:
            self.depth = max(0.0, float(v))
        imgui.same_line()
        imgui.text_disabled("derinlik ±")
        imgui.same_line()
        if imgui.button("Sığdır##rp_fit"):
            self._fit_camera(proj)

    # ------------------------------------------------------------------
    def _grid_planes(self, grid):
        if grid is None:
            return []
        xs = sorted(set(grid.x_coords))
        ys = sorted(set(grid.y_coords))
        zs = sorted(set(grid.z_coords)) or [0.0]
        out = []
        if xs and ys:
            out += [("xy", float(z)) for z in zs]
        if xs and zs:
            out += [("xz", float(y)) for y in ys]
        if ys and zs:
            out += [("yz", float(x)) for x in xs]
        return out

    def _plane_equation(self, grid) -> np.ndarray:
        level = float(self.grid_level or 0.0)
        axis = self.grid_axis
        if axis == "xy":
            n = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        elif axis == "xz":
            n = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        else:
            n = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        d = -float(np.dot(n, np.array([level if axis == "yz" else 0.0,
                                       level if axis == "xz" else 0.0,
                                       level if axis == "xy" else 0.0], dtype=np.float32)))
        return np.array([n[0], n[1], n[2], d], dtype=np.float32)

    def _plane_equations(self, grid) -> np.ndarray:
        level = float(self.grid_level or 0.0)
        axis = self.grid_axis
        if axis == "xy":
            n = np.array([0.0, 0.0, 1.0], dtype=np.float32)
            p = np.array([0.0, 0.0, level], dtype=np.float32)
        elif axis == "xz":
            n = np.array([0.0, 1.0, 0.0], dtype=np.float32)
            p = np.array([0.0, level, 0.0], dtype=np.float32)
        else:
            n = np.array([1.0, 0.0, 0.0], dtype=np.float32)
            p = np.array([level, 0.0, 0.0], dtype=np.float32)
        d = -float(np.dot(n, p))
        # iki düzlem: n·x + d + depth >= 0  ve  -(n·x + d) + depth >= 0
        lo = np.array([n[0], n[1], n[2], d + self.depth], dtype=np.float32)
        hi = np.array([-n[0], -n[1], -n[2], -d + self.depth], dtype=np.float32)
        return np.vstack([lo, hi])
    # ------------------------------------------------------------------
    def _ensure_fbo(self, w: int, h: int) -> None:
        if self._fbo is not None and self._w == w and self._h == h:
            return
        self._release_fbo()

        self._fbo = glGenFramebuffers(1)
        glBindFramebuffer(GL_FRAMEBUFFER, self._fbo)

        self._tex = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, self._tex)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, self._tex, 0)

        self._depth_rb = glGenRenderbuffers(1)
        glBindRenderbuffer(GL_RENDERBUFFER, self._depth_rb)
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH24_STENCIL8, w, h)
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT,
                                  GL_RENDERBUFFER, self._depth_rb)

        status = glCheckFramebufferStatus(GL_FRAMEBUFFER)
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
        self._w, self._h = w, h
        if status != GL_FRAMEBUFFER_COMPLETE:
            self._release_fbo()

    def _release_fbo(self) -> None:
        if self._depth_rb is not None:
            glDeleteRenderbuffers(1, [int(self._depth_rb)])
            self._depth_rb = None
        if self._tex is not None:
            glDeleteTextures(1, [int(self._tex)])
            self._tex = None
        if self._fbo is not None:
            glDeleteFramebuffers(1, [int(self._fbo)])
            self._fbo = None
        self._w = self._h = 0

    # ------------------------------------------------------------------
    def _ensure_shader(self) -> None:
        if self._shader is not None:
            return
        self._shader = _build_clip_shader()

    # ------------------------------------------------------------------
    def _camera_matrices(self):
        yaw = np.radians(self._cam_yaw)
        pitch = np.radians(self._cam_pitch)
        cx = np.cos(pitch) * np.cos(yaw)
        cy = np.cos(pitch) * np.sin(yaw)
        cz = np.sin(pitch)
        eye = self._cam_target + np.array([cx, cy, cz], dtype=np.float32) * self._cam_dist
        view = glm.lookAt(glm.vec3(*eye),
                          glm.vec3(*self._cam_target),
                          glm.vec3(0.0, 0.0, 1.0))
        proj = glm.perspective(glm.radians(45.0),
                               max(self._w, 1) / max(self._h, 1), 10.0, 1e7)

        

        return view, proj, eye


    # ------------------------------------------------------------------
    def _handle_camera_input(self, h: int) -> None:
        if not imgui.is_item_hovered():
            self._last_mouse = None
            return
        io = imgui.get_io()
        if io.mouse_wheel != 0:
            self._cam_dist = float(np.clip(self._cam_dist * (0.9 if io.mouse_wheel > 0 else 1.1),
                                           100.0, 1e7))
        if imgui.is_mouse_dragging(imgui.MouseButton_.middle, 0):
            self._cam_yaw += io.mouse_delta.x * 0.4
            self._cam_pitch = float(np.clip(self._cam_pitch + io.mouse_delta.y * 0.4, -89.0, 89.0))
        if imgui.is_mouse_dragging(imgui.MouseButton_.right, 0):
            right = np.array([np.cos(np.radians(self._cam_yaw + 90.0)),
                              np.sin(np.radians(self._cam_yaw + 90.0)), 0.0], dtype=np.float32)
            up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
            self._cam_target += (-right * io.mouse_delta.x + up * io.mouse_delta.y) * (self._cam_dist / 1000.0)

    # ------------------------------------------------------------------
    def _fit_camera(self, proj) -> None:
        grid = getattr(proj, "grid", None)
        if grid is None:
            return
        xs = sorted(set(grid.x_coords)) or [0.0]
        ys = sorted(set(grid.y_coords)) or [0.0]
        zs = sorted(set(grid.z_coords)) or [0.0]
        mn = np.array([xs[0], ys[0], zs[0]], dtype=np.float32)
        mx = np.array([xs[-1], ys[-1], zs[-1]], dtype=np.float32)
        self._cam_target = (mn + mx) * 0.5
        diag = float(np.linalg.norm(mx - mn)) or 1000.0
        self._cam_dist = diag * 1.8

    # ------------------------------------------------------------------
    def _render_scene(self, proj, w: int, h: int) -> None:
        if self._fbo is None or self._shader is None:
            self._ensure_shader()
            if self._fbo is None:
                return

        grid = getattr(proj, "grid", None)
        if self.grid_level is None and grid is not None:
            planes = self._grid_planes(grid)
            if planes:
                self.grid_axis, self.grid_level = planes[0]

        planes = self._plane_equations(grid)

        glBindFramebuffer(GL_FRAMEBUFFER, self._fbo)
        glViewport(0, 0, w, h)
        glEnable(GL_DEPTH_TEST)
        glClearColor(0.10, 0.11, 0.13, 1.0)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        view, proj_m, eye = self._camera_matrices()
        mvp = proj_m * view

        sh = self._shader
        sh.use()
        loc0 = sh.get_loc("uClipPlane0")
        loc1 = sh.get_loc("uClipPlane1")
        
        if loc0 != -1:
            glUniform4fv(loc0, 1, planes[0])
        if loc1 != -1:
            glUniform4fv(loc1, 1, planes[1])

        saved = {}
        for r in [self.renderer.node_r]:
            saved[id(r)] = r.shader
            r.shader = sh
            try:
                mvp_glm = glm.mat4(mvp)
                r.render(mvp_glm, model=glm.mat4(1.0), cam_pos=glm.vec3(*eye), view=view, proj=proj_m)
            finally:
                r.shader = saved[id(r)]

        glBindFramebuffer(GL_FRAMEBUFFER, 0)

# ======================================================================
# SHADER
# ======================================================================

_VERT = """
#version 330 core
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNormal;
layout(location=2) in vec3 aColor;
layout(location=3) in uint aPickId;
layout(location=4) in vec3 aCenter;

uniform mat4 mvp;
uniform mat4 model;
uniform mat4 view;
uniform mat4 projection;

out vec3 vColor;
out vec3 vNormal;
out vec3 vWorld;

void main() {
    vec4 world = model * vec4(aPos, 1.0);
    vWorld = world.xyz;
    vNormal = mat3(transpose(inverse(model))) * aNormal;
    vColor = aColor;
    gl_Position = projection * view * world;
}
"""

_FRAG = """
#version 330 core
in vec3 vColor;
in vec3 vNormal;
in vec3 vWorld;

uniform vec4 uClipPlane0;
uniform vec4 uClipPlane1;
uniform float uDepth;

out vec4 FragColor;

void main() {
    if (dot(vec4(vWorld, 1.0), uClipPlane0) < 0.0) discard;
    if (dot(vec4(vWorld, 1.0), uClipPlane1) < 0.0) discard;

    vec3 n = normalize(vNormal);
    float shade = 0.35 + 0.65 * abs(n.z);
    FragColor = vec4(vColor * shade, 1.0);
}
"""


def _compile(src, kind):
    s = glCreateShader(kind)
    glShaderSource(s, src)
    glCompileShader(s)
    if glGetShaderiv(s, GL_COMPILE_STATUS) == GL_FALSE:
        log = glGetShaderInfoLog(s).decode(errors="replace")
        raise RuntimeError(f"shader compile error:\n{log}")
    return s


class _ClipProgram:
    def __init__(self, pid: int):
        self.pid = pid
        self._locs = {
    name: glGetUniformLocation(pid, name)
    for name in ("mvp", "model", "view", "projection",
                 "uClipPlane0", "uClipPlane1", "uDepth")
}

    def use(self):
        glUseProgram(self.pid)

    def get_loc(self, name: str) -> int:
        return self._locs.get(name, -1)


def _build_clip_shader() -> _ClipProgram:
    print("=== VERTEX SHADER ===")
    print(_VERT)
    vs = _compile(_VERT, GL_VERTEX_SHADER)
    fs = _compile(_FRAG, GL_FRAGMENT_SHADER)
    pid = glCreateProgram()
    glAttachShader(pid, vs)
    glAttachShader(pid, fs)
    glLinkProgram(pid)
    glDeleteShader(vs)
    glDeleteShader(fs)
    if glGetProgramiv(pid, GL_LINK_STATUS) == GL_FALSE:
        raise RuntimeError(glGetProgramInfoLog(pid).decode(errors="replace"))
    return _ClipProgram(pid)