// simple.frag
#version 460 core

in vec3      VertexColor;
in vec3      v_world_pos;
in vec3      v_normal;
flat in uint vID;

layout(location = 0) out vec4 FragColor;
layout(location = 1) out uint FragID;

uniform bool  useVertexColor = true;
uniform vec3  objectColor    = vec3(0.8, 0.8, 0.8);
uniform float alpha          = 1.0;
uniform bool  useShade       = true;

uniform int  uClipPlaneCount = 0;
uniform vec4 uClipPlane0 = vec4(0.0, 0.0, 0.0, 1.0);
uniform vec4 uClipPlane1 = vec4(0.0, 0.0, 0.0, 1.0);
uniform vec4 uClipPlane2 = vec4(0.0, 0.0, 0.0, 1.0);
uniform vec4 uClipPlane3 = vec4(0.0, 0.0, 0.0, 1.0);
uniform vec4 uClipPlane4 = vec4(0.0, 0.0, 0.0, 1.0);
uniform vec4 uClipPlane5 = vec4(0.0, 0.0, 0.0, 1.0);

bool isClipped(vec3 worldPos) {
    if (uClipPlaneCount <= 0) return false;
    vec4 wp = vec4(worldPos, 1.0);
    if (uClipPlaneCount > 0 && dot(wp, uClipPlane0) < 0.0) return true;
    if (uClipPlaneCount > 1 && dot(wp, uClipPlane1) < 0.0) return true;
    if (uClipPlaneCount > 2 && dot(wp, uClipPlane2) < 0.0) return true;
    if (uClipPlaneCount > 3 && dot(wp, uClipPlane3) < 0.0) return true;
    if (uClipPlaneCount > 4 && dot(wp, uClipPlane4) < 0.0) return true;
    if (uClipPlaneCount > 5 && dot(wp, uClipPlane5) < 0.0) return true;
    return false;
}

void main() {
    if (isClipped(v_world_pos)) {
        discard;
    }

    vec3 color = useVertexColor ? VertexColor : objectColor;

    if (useShade) {
        float len = length(v_normal);
        if (len > 1e-5) {
            vec3 n = v_normal / len;
            float shade = 0.35 + 0.65 * abs(n.z);
            color *= shade;
        }
    }

    FragColor = vec4(color, alpha);
    FragID    = vID;
}