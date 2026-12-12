from OpenGL.GL import (
    GL_COLOR_ATTACHMENT0, GL_COLOR_BUFFER_BIT, GL_DEPTH_ATTACHMENT,
    GL_DEPTH_BUFFER_BIT, GL_DEPTH_COMPONENT24, GL_DEPTH_TEST,
    GL_FRAMEBUFFER, GL_LINEAR, GL_RENDERBUFFER, GL_RGBA, GL_RGBA8,
    GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_MIN_FILTER,
    GL_UNSIGNED_BYTE, glBindFramebuffer, glBindRenderbuffer,
    glBindTexture, glClear, glClearColor, glEnable,
    glFramebufferRenderbuffer, glFramebufferTexture2D,
    glGenFramebuffers, glGenRenderbuffers, glGenTextures,
    glRenderbufferStorage, glTexImage2D, glTexParameteri, glViewport,
)
from imgui_bundle import imgui
from core.camera import Camera


class RawRenderPanel:
    def __init__(self, app) -> None:
        self.app = app
        self.fbo = 0
        self.tex = 0
        self.rbo = 0
        self.w = 0
        self.h = 0
        self.cam = Camera()
        self._fitted = False

    def _ensure_fbo(self, w: int, h: int) -> None:
        w, h = max(64, w), max(64, h)
        if self.fbo and (w, h) == (self.w, self.h):
            return
        self.w, self.h = w, h
        self.cam.set_aspect(w, h)

        if not self.fbo:
            self.fbo = glGenFramebuffers(1)
            self.tex = glGenTextures(1)
            self.rbo = glGenRenderbuffers(1)

        glBindTexture(GL_TEXTURE_2D, self.tex)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)

        glBindRenderbuffer(GL_RENDERBUFFER, self.rbo)
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, w, h)

        glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, self.tex, 0)
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, self.rbo)
        glBindFramebuffer(GL_FRAMEBUFFER, 0)

    def draw(self) -> None:
        imgui.set_next_window_size(imgui.ImVec2(640, 480), imgui.Cond_.first_use_ever)
        expanded, _ = imgui.begin("Raw Render Test")
        if not expanded:
            imgui.end()
            return

        avail = imgui.get_content_region_avail()
        w, h = max(64, int(avail.x)), max(64, int(avail.y))
        self._ensure_fbo(w, h)

        eng = getattr(self.app, "engine", None)
        pipe = getattr(eng, "pipeline", None) if eng else None
        mmr = getattr(pipe, "math_model_renderer", None) if pipe else None

        if mmr is not None:
            if not self._fitted:
                b = eng._combined_bounds()
                if b is not None:
                    self.cam.update_bounds(b.center, b.size)
                    self.cam.focus_on_model()
                    self._fitted = True

            glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
            glViewport(0, 0, self.w, self.h)
            glEnable(GL_DEPTH_TEST)
            glClearColor(0.10, 0.12, 0.15, 1.0)
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

            # Filtresiz, clip_planes'siz, MRT'siz doğrudan çizim:
            mmr.bind_show({"frame": True, "node": True, "area": True, "link": True})
            mmr.render(self.cam, clip_planes=None, visible_ids=None)

            glBindFramebuffer(GL_FRAMEBUFFER, 0)

        imgui.image(
            imgui.ImTextureRef(self.tex),
            imgui.ImVec2(float(w), float(h)),
            imgui.ImVec2(0.0, 1.0),
            imgui.ImVec2(1.0, 0.0),
        )
        imgui.end()