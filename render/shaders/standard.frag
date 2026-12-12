// standard.frag
#version 460 core
in vec3      FragPos;
flat in vec3 Normal;
in vec3      VertexColor;
in vec3      v_world_pos;

layout(location = 0) out vec4 FragColor;
layout(location = 1) out uint FragID;

const vec3  SELECTION_COLOR = vec3(1.0, 0.5, 0.0);
const float SELECTION_EPS   = 0.05;
#define MAX_LIGHTS 8

uniform bool  useVertexColor = true;
uniform vec3  objectColor    = vec3(0.8, 0.8, 0.8);
uniform float alpha          = 1.0;
uniform int   renderMode     = 1;
uniform uint  vID            = 0u;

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

layout(std140, binding = 0) uniform LightData {
    int   lightCount;
    float pad1, pad2, pad3;
    vec4  lightPositions[MAX_LIGHTS];
    vec4  lightColors[MAX_LIGHTS];
    vec4  viewPos;
    float ambientStrength;
    float diffuseStrength;
    float specularStrength;
    float shininess;
    float globalBrightness;
} lights;

uniform float rimPower     = 3.5;
uniform float rimIntensity = 0.15;

bool is_selected_color(vec3 c) {
    return abs(c.r - SELECTION_COLOR.r) < SELECTION_EPS &&
           abs(c.g - SELECTION_COLOR.g) < SELECTION_EPS &&
           abs(c.b - SELECTION_COLOR.b) < SELECTION_EPS;
}

vec3 shade(vec3 baseColor, vec3 norm, bool selected) {
    if (selected || renderMode == 0) {
        return baseColor;
    }
    if (renderMode == 2 || (lights.globalBrightness <= 0.001 && lights.ambientStrength <= 0.001)) {
        float quickShade = 0.35 + 0.65 * abs(norm.z);
        return baseColor * quickShade;
    }

    float hemi = norm.z * 0.5 + 0.5;
    vec3 hemiAmbient = mix(vec3(0.82, 0.85, 0.90), vec3(1.0, 1.0, 1.0), hemi);
    vec3 color = baseColor * hemiAmbient * lights.ambientStrength;

    int numLights = clamp(lights.lightCount, 0, MAX_LIGHTS);
    vec3 viewDir = normalize(lights.viewPos.xyz - FragPos);

    for (int i = 0; i < numLights; ++i) {
        vec3  lightDir   = normalize(lights.lightPositions[i].xyz);
        vec3  lightColor = lights.lightColors[i].xyz;

        float rawNdotL  = dot(norm, lightDir);
        float wrapNdotL = max(rawNdotL * 0.5 + 0.5, 0.0);
        color += baseColor * lightColor * (wrapNdotL * wrapNdotL) * lights.diffuseStrength;

        if (lights.specularStrength > 0.0 && rawNdotL > 0.0) {
            vec3  halfwayDir = normalize(lightDir + viewDir);
            float NdotH      = max(dot(norm, halfwayDir), 0.0);
            float spec       = pow(NdotH, max(lights.shininess, 1.0));
            color += lightColor * spec * lights.specularStrength;
        }
    }

    if (rimIntensity > 0.0) {
        float NdotV   = max(dot(norm, viewDir), 0.0);
        float fresnel = pow(1.0 - NdotV, max(rimPower, 1.0));
        color += vec3(0.95, 0.97, 1.0) * fresnel * rimIntensity;
    }

    return clamp(color * lights.globalBrightness, 0.0, 1.0);
}

void main() {
    if (isClipped(v_world_pos)) {
        discard;
    }

    vec3 norm     = normalize(Normal);
    bool selected = is_selected_color(VertexColor);

    vec3 baseColor;
    if (selected) {
        baseColor = SELECTION_COLOR;
    } else if (renderMode == 0) {
        baseColor = norm * 0.5 + 0.5;
        FragColor = vec4(baseColor, alpha);
        FragID    = vID;
        return;
    } else {
        baseColor = useVertexColor ? VertexColor : objectColor;
    }

    vec3 color = shade(baseColor, norm, selected);

    FragColor = vec4(color, alpha);
    FragID    = vID;
}