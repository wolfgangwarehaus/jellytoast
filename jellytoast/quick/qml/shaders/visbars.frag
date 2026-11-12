// The Now Playing visualizer's bars, drawn in one pass on the GPU
// (TerminalVisualizer.qml). Up to 20 bars, as wide as the gaps between
// them, grow from the bottom. Two sets of heights — `p` (the previous FFT
// frame) and `n` (the newest) — are blended by `t`, which a UniformAnimator
// runs 0 → 1 on the render thread between frames: 60 fps motion from 20 fps
// data, with nothing on the UI thread per screen frame.
//
// Built into visbars.frag.qsb by dev/build_shaders.sh (commit both).
#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float t;        // 0 → 1 between the previous and the newest heights
    float bars;     // how many (≤ 20)
    float px;       // the item's height in pixels (crisp bar tops)
    vec4 color;
    vec4 p0; vec4 p1; vec4 p2; vec4 p3; vec4 p4;
    vec4 n0; vec4 n1; vec4 n2; vec4 n3; vec4 n4;
};

float pickP(int b) {
    int q = b / 4;
    vec4 v = q == 0 ? p0 : q == 1 ? p1 : q == 2 ? p2 : q == 3 ? p3 : p4;
    int r = b - q * 4;
    return r == 0 ? v.x : r == 1 ? v.y : r == 2 ? v.z : v.w;
}

float pickN(int b) {
    int q = b / 4;
    vec4 v = q == 0 ? n0 : q == 1 ? n1 : q == 2 ? n2 : q == 3 ? n3 : n4;
    int r = b - q * 4;
    return r == 0 ? v.x : r == 1 ? v.y : r == 2 ? v.z : v.w;
}

void main() {
    float slots = 2.0 * bars - 1.0;  // bars and gaps, the same width
    float i = floor(qt_TexCoord0.x * slots);
    if (bars < 1.0 || i >= slots || mod(i, 2.0) > 0.5) {
        fragColor = vec4(0.0);
        return;
    }
    int b = int(i * 0.5);
    float level = clamp(mix(pickP(b), pickN(b), clamp(t, 0.0, 1.0)), 0.0, 1.0);
    // Whole pixels, like a Rectangle: no soft top edge.
    float top = floor(level * px + 0.5);
    float fromBottom = (1.0 - qt_TexCoord0.y) * px;
    if (fromBottom < top) {
        fragColor = vec4(color.rgb * color.a, color.a) * qt_Opacity;
    } else {
        fragColor = vec4(0.0);
    }
}
