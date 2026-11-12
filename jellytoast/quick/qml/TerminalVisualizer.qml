// The spectrum (Now Playing, terminal look): solid bars across the box, the
// gaps as wide as the bars (`visualizer.levels`, `visualizer.count`); they
// sink when paused. The engine runs while `running` (the `visualizer`
// bridge's `wanted`). GPU renderer: one shader item gliding at 60 fps.
// Qt Quick's software renderer (no GPU, QT_QUICK_BACKEND=software) can't run
// shaders, so there the bars are plain Rectangles stepping at the FFT rate.
import QtQuick

Item {
    id: root
    objectName: "termVisualizer"
    property bool running: false
    onRunningChanged: running ? visualizer.acquire() : visualizer.release()
    Component.onCompleted: if (running) visualizer.acquire()
    Component.onDestruction: if (running) visualizer.release()

    Text {
        objectName: "visUnavailable"
        visible: !visualizer.available
        anchors.centerIn: parent
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: qsTr("no visualizer here: it needs numpy (python-numpy)")
        color: theme.textDim
        font.pixelSize: theme.sizeCaption
    }
    // The bridge works out the heights (warped, smoothed across
    // neighbours, eased over time) 20 times a second. The bars are ONE
    // shader item (shaders/visbars.frag): per FFT frame the UI thread hands
    // it the previous and the newest heights and restarts ONE
    // UniformAnimator, which blends between them on the render thread —
    // 60 fps motion from 20 fps data, nothing on the UI thread per screen
    // frame, and it keeps moving through a busy UI thread.
    // Measured on the 6T, playing with Now Playing open (2026-11-11):
    //   20 QML bars at 30 fps 66% of a core, at 20 fps 54%;
    //   a per-frame QML easing loop ~+45%; one Python-painted item 73%
    //   (a texture upload per frame); per-bar YAnimator glides 77%
    //   (20 animator restarts per frame).
    readonly property int bars: Math.min(20, visualizer.count)
    // Which renderer Qt is using: shaders need a GPU one.
    readonly property bool gpu: GraphicsInfo.api !== GraphicsInfo.Software
    // The FFT frame interval (jellytoast/quick/visualizer.py
    // _EMIT_INTERVAL_S): one glide per frame, landing as the next arrives.
    readonly property int frameMs: 50

    function vec(l, i) {
        return Qt.vector4d(l[i] || 0, l[i + 1] || 0, l[i + 2] || 0, l[i + 3] || 0)
    }
    Connections {
        target: visualizer
        enabled: root.gpu
        function onLevelsChanged() {
            var l = visualizer.levels
            // Start from where the last glide was heading (it has landed,
            // or nearly: the glide is as long as a frame).
            fx.p0 = fx.n0; fx.p1 = fx.n1; fx.p2 = fx.n2; fx.p3 = fx.n3; fx.p4 = fx.n4
            fx.n0 = root.vec(l, 0); fx.n1 = root.vec(l, 4); fx.n2 = root.vec(l, 8)
            fx.n3 = root.vec(l, 12); fx.n4 = root.vec(l, 16)
            glide.restart()
        }
    }
    ShaderEffect {
        id: fx
        objectName: "visBars"
        anchors.fill: parent
        visible: visualizer.available && root.gpu
        fragmentShader: "shaders/visbars.frag.qsb"
        property real t: 1
        property real bars: root.bars
        property real px: height
        property color color: theme.accent
        property vector4d p0: Qt.vector4d(0, 0, 0, 0)
        property vector4d p1: Qt.vector4d(0, 0, 0, 0)
        property vector4d p2: Qt.vector4d(0, 0, 0, 0)
        property vector4d p3: Qt.vector4d(0, 0, 0, 0)
        property vector4d p4: Qt.vector4d(0, 0, 0, 0)
        property vector4d n0: Qt.vector4d(0, 0, 0, 0)
        property vector4d n1: Qt.vector4d(0, 0, 0, 0)
        property vector4d n2: Qt.vector4d(0, 0, 0, 0)
        property vector4d n3: Qt.vector4d(0, 0, 0, 0)
        property vector4d n4: Qt.vector4d(0, 0, 0, 0)
    }
    UniformAnimator {
        id: glide
        target: fx
        uniform: "t"
        from: 0
        to: 1
        duration: root.frameMs
    }
    // No GPU: the same bars as plain Rectangles, each full height and
    // scaled from the bottom (a transform, not a geometry change). Measured
    // at 54% of a 6T core at 20 fps with the GPU renderer; the software
    // renderer draws them on the UI thread.
    readonly property var shown: root.gpu ? [] : visualizer.levels
    readonly property real cellW: Math.max(1, width / (2 * bars - 1))
    Repeater {
        model: visualizer.available && !root.gpu ? root.bars : 0
        Rectangle {
            required property int index
            objectName: "visBarRect"
            x: index * 2 * root.cellW
            width: root.cellW
            height: root.height
            color: theme.accent
            transform: Scale {
                origin.y: root.height
                yScale: Math.min(1, Math.max(0, root.shown[index] || 0))
            }
        }
    }
}
