// pick.frag
#version 460 core
in vec3      v_world_pos;
flat in uint vID;
layout(location = 0) out uint FragID;
uniform bool  u_clip_active;
uniform int   u_clip_count;
uniform vec4  u_clip_planes[6];
bool clip_discard() {
    if (!u_clip_active) {
        return false;
    }
    for (int i = 0; i < 6; ++i) {
        if (i >= u_clip_count) {
            break;
        }
        if (dot(u_clip_planes[i].xyz, v_world_pos) + u_clip_planes[i].w < 0.0) {
            return true;
        }
    }
    return false;
}
void main() {
    if (clip_discard()) {
        discard;
    }
    FragID = vID;
}