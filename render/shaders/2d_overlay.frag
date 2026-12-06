// render/shaders/2d_overlay.frag
#version 460 core
out vec4 FragColor;

uniform vec4 color;
uniform bool u_dashed;

void main() {
    if (u_dashed) {
        // Ekran pikseli bazlı kesikli desen (8 px dolu, 5 px boş)
        float pattern = mod(gl_FragCoord.x + gl_FragCoord.y, 13.0);
        if (pattern > 8.0) {
            discard;
        }
    }
    FragColor = color;
}