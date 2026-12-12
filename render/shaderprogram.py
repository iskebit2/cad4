
# render/shaderprogram.py

from pyglm import glm
import numpy as np
from OpenGL.GL import *

from logging_config import CadLogger

logger = CadLogger.get(__name__)


class ShaderProgram:

    def __init__(self, name, vertex_path, fragment_path):
        self.name = name
        self.program = 0
        self._uniform_cache = {}

        self.program = self._create_program(vertex_path, fragment_path)

    # ---------------------------------------------------------
    # Shader loading
    # ---------------------------------------------------------

    def _read_file(self, path):
        with open(path, "r", encoding="utf-8") as f:
            source = f.read()

        logger.debug(
            "[%s] Shader source loaded: %s (%d chars)",
            self.name, path, len(source)
        )
        return source

    @staticmethod
    def _decode_log(log):
        if isinstance(log, bytes):
            return log.decode("utf-8", errors="replace")
        return str(log)

    def _compile(self, source, shader_type):
        shader = glCreateShader(shader_type)

        if not shader:
            raise RuntimeError(f"[{self.name}] glCreateShader failed.")

        shader_name = (
            "VERTEX" if shader_type == GL_VERTEX_SHADER else "FRAGMENT"
        )

        try:
            glShaderSource(shader, source)
            glCompileShader(shader)

            if not glGetShaderiv(shader, GL_COMPILE_STATUS):
                error = self._decode_log(glGetShaderInfoLog(shader))

                logger.error(
                    "[%s] %s shader compilation FAILED:\n%s",
                    self.name, shader_name, error
                )

                raise RuntimeError(
                    f"{self.name} {shader_name} compile error:\n{error}"
                )

            logger.debug(
                "[%s] %s shader compiled successfully (ID: %s)",
                self.name, shader_name, shader
            )

            return shader

        except Exception:
            glDeleteShader(shader)
            raise

    # ---------------------------------------------------------
    # Program creation and linking
    # ---------------------------------------------------------

    def _create_program(self, vert_path, frag_path):

        vert_shader = 0
        frag_shader = 0
        program = 0

        try:
            vert_source = self._read_file(vert_path)
            frag_source = self._read_file(frag_path)

            vert_shader = self._compile(
                vert_source, GL_VERTEX_SHADER
            )

            frag_shader = self._compile(
                frag_source, GL_FRAGMENT_SHADER
            )

            program = glCreateProgram()

            if not program:
                raise RuntimeError(
                    f"[{self.name}] glCreateProgram failed."
                )

            glAttachShader(program, vert_shader)
            glAttachShader(program, frag_shader)

            logger.debug(
                "[%s] Linking program...", self.name
            )

            glLinkProgram(program)

            if not glGetProgramiv(program, GL_LINK_STATUS):
                error = self._decode_log(
                    glGetProgramInfoLog(program)
                )

                logger.error(
                    "[%s] Program linking FAILED:\n%s",
                    self.name, error
                )

                raise RuntimeError(
                    f"{self.name} link error:\n{error}"
                )

            logger.debug(
                "[%s] Shader program ready (ID: %s)",
                self.name, program
            )

            return program

        except Exception:
            if program:
                glDeleteProgram(program)
            raise

        finally:
            # Shader nesneleri link sonrasında artık gerekli değil.
            if vert_shader:
                glDeleteShader(vert_shader)

            if frag_shader:
                glDeleteShader(frag_shader)

    # ---------------------------------------------------------
    # Program activation
    # ---------------------------------------------------------

    def use(self):
        if self.program:
            glUseProgram(self.program)

    # ---------------------------------------------------------
    # Uniform location cache
    # ---------------------------------------------------------

    def get_uniform_location(self, name: str) -> int:

        if name not in self._uniform_cache:

            loc = glGetUniformLocation(self.program, name)
            self._uniform_cache[name] = loc

            if loc == -1:
                logger.debug(
                    "[%s] Uniform not found or inactive: %s",
                    self.name, name
                )

        return self._uniform_cache[name]

    def get_loc(self, name: str) -> int:
        return self.get_uniform_location(name)

    # ---------------------------------------------------------
    # Scalar uniforms
    # ---------------------------------------------------------

    def set_int(self, name: str, value: int):
        loc = self.get_uniform_location(name)
        if loc != -1:
            glUniform1i(loc, value)

    def set_float(self, name: str, value: float):
        loc = self.get_uniform_location(name)
        if loc != -1:
            glUniform1f(loc, value)

    # ---------------------------------------------------------
    # Vector uniforms
    # ---------------------------------------------------------

    def set_vec3(self, name: str, x: float, y: float, z: float):
        loc = self.get_uniform_location(name)
        if loc != -1:
            glUniform3f(loc, x, y, z)

    def set_vec3_list(self, name: str, values):
        loc = self.get_uniform_location(name)
        if loc != -1:
            glUniform3f(
                loc, values[0], values[1], values[2]
            )

    def set_vec3_array(self, name: str, values, count: int):
        loc = self.get_uniform_location(name)

        if loc != -1 and count > 0:
            data = np.ascontiguousarray(
                values, dtype=np.float32
            ).reshape(count, 3)

            glUniform3fv(loc, count, data)

    # ---------------------------------------------------------
    # Matrix uniforms
    # ---------------------------------------------------------

    def set_mat3(self, name: str, mat):
        loc = self.get_uniform_location(name)

        if loc == -1:
            return

        if isinstance(mat, glm.mat3):
            data = glm.value_ptr(mat)
        else:
            data = np.ascontiguousarray(
                mat, dtype=np.float32
            )

        glUniformMatrix3fv(loc, 1, GL_FALSE, data)

    def set_mat4(self, name: str, matrix):
        loc = self.get_uniform_location(name)

        if loc != -1:
            glUniformMatrix4fv(
                loc, 1, GL_FALSE, glm.value_ptr(matrix)
            )

    # ---------------------------------------------------------
    # Uniform arrays
    # ---------------------------------------------------------

    def set_int_array(self, name: str, values, count: int):
        loc = self.get_uniform_location(name)

        if loc != -1:
            glUniform1iv(loc, count, values)

    def set_float_array(self, name: str, values, count: int):
        loc = self.get_uniform_location(name)

        if loc != -1:
            glUniform1fv(loc, count, values)

    # ---------------------------------------------------------
    # Cleanup
    # ---------------------------------------------------------

    def cleanup(self):

        if not self.program:
            return

        try:
            if glIsProgram(self.program):
                glDeleteProgram(self.program)

                logger.debug(
                    "[%s] Shader program deleted (ID: %s)",
                    self.name, self.program
                )

        except Exception:
            logger.exception(
                "[%s] Shader cleanup failed", self.name
            )

        finally:
            self.program = 0
            self._uniform_cache.clear()
