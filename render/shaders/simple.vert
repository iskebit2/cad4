// simple.vert
#version 460 core

layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;
layout(location = 2) in vec3 aColor;
layout(location = 3) in uint aPickId;
layout(location = 4) in vec3 aCenter;

out vec3      VertexColor;
out vec3      v_world_pos;
out vec3      v_normal;
flat out uint vID;

uniform mat4  mvp;
uniform mat4  model;
uniform float pointSize      = 1.0;
uniform int   isConstantSize = 0;
uniform float pointScale     = 0.002;

void main() {
    vec3 pos = aPos;
    if (isConstantSize == 1) {
        vec4 centerClip = mvp * vec4(aCenter, 1.0);
        float factor = max(centerClip.w * pointScale, 1e-4);
        pos = aCenter + aPos * factor;
    }

    vec4 world   = model * vec4(pos, 1.0);
    v_world_pos  = world.xyz;
    v_normal     = mat3(model) * aNormal;
    gl_Position  = mvp * vec4(pos, 1.0);
    gl_PointSize = pointSize;
    VertexColor  = aColor;
    vID          = aPickId;
}