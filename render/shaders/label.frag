#version 330 core
in vec2 v_uv;
in vec4 v_color;
out vec4 frag;
uniform sampler2D u_atlas;
void main() {
    float a = texture(u_atlas, v_uv).r;
    if (a < 0.02) discard;
    frag = vec4(v_color.rgb, v_color.a * a);
}
