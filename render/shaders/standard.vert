// standard.vert
#version 460 core

layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;
layout(location = 2) in vec3 aColor;
layout(location = 3) in uint aPickId;
layout(location = 4) in vec3 aCenter;

out vec3      FragPos;
flat out vec3 Normal;
out vec3      VertexColor;
out vec3      v_world_pos;
flat out uint vID;

uniform mat4  mvp;
uniform mat4  model;
uniform int   isConstantSize = 0;
uniform float pointScale     = 0.002;

void main() {
    vec3 pos = aPos;
    if (isConstantSize == 1) {
        vec4 centerClip = mvp * vec4(aCenter, 1.0);
        float factor = max(centerClip.w * pointScale, 1e-4);
        pos = aCenter + aPos * factor;
    }

    vec4 world  = model * vec4(pos, 1.0);
    v_world_pos = world.xyz;
    FragPos     = world.xyz;
    Normal      = normalize(mat3(model) * aNormal);
    VertexColor = aColor;
    vID         = aPickId;
    gl_Position = mvp * vec4(pos, 1.0);
}