// A segmented block meter (seek, volume): `segments` cells, the first
// `value` share lit in `fill`. Interactive: tap or drag picks a fraction.
import QtQuick

Item {
    id: root
    property real value: 0  // 0..1
    property int segments: 32
    property color fill: theme.accent
    property color track: theme.line
    property bool interactive: false
    signal picked(real frac)

    implicitHeight: theme.terminal ? 18 : 10
    // Terminal look: one character per cell, as many as fit.
    readonly property int cells: theme.terminal ? Math.max(1, Math.floor(width / Math.max(1, probe.contentWidth))) : segments
    readonly property int lit: Math.round(Math.min(1, Math.max(0, value)) * cells)
    readonly property real cell: segments > 0 ? (width - (segments - 1) * 2) / segments : 0

    Text { id: probe; visible: false; text: "·"; font.pixelSize: theme.sizeBody }
    Row {
        visible: !theme.terminal
        anchors.fill: parent
        spacing: 2
        Repeater {
            model: theme.terminal ? 0 : root.segments
            Rectangle {
                required property int index
                width: root.cell
                height: root.height
                color: index < root.lit ? root.fill : root.track
            }
        }
    }
    Row {
        visible: theme.terminal
        anchors.verticalCenter: parent.verticalCenter
        Text {
            text: "x".repeat(Math.max(0, root.lit - 1)) + (root.lit > 0 ? ">" : "")
            color: root.fill
            font.pixelSize: theme.sizeBody
        }
        Text {
            text: "·".repeat(Math.max(0, root.cells - root.lit))
            color: theme.textFaint
            font.pixelSize: theme.sizeBody
        }
    }
    readonly property real touchHeight: touch.height
    MouseArea {
        id: touch
        anchors.fill: parent
        // At least 44 px tall to the finger, however thin the meter.
        anchors.topMargin: -Math.max(0, (44 - root.height) / 2)
        anchors.bottomMargin: -Math.max(0, (44 - root.height) / 2)
        enabled: root.interactive
        preventStealing: true
        function frac(x) { return Math.min(1, Math.max(0, x / root.width)) }
        onPressed: mouse => root.picked(frac(mouse.x))
        onPositionChanged: mouse => { if (pressed) root.picked(frac(mouse.x)) }
    }
}
