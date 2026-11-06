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

    implicitHeight: 10
    readonly property int lit: Math.round(Math.min(1, Math.max(0, value)) * segments)
    readonly property real cell: segments > 0 ? (width - (segments - 1) * 2) / segments : 0

    Row {
        anchors.fill: parent
        spacing: 2
        Repeater {
            model: root.segments
            Rectangle {
                required property int index
                width: root.cell
                height: root.height
                color: index < root.lit ? root.fill : root.track
            }
        }
    }
    MouseArea {
        anchors.fill: parent
        anchors.topMargin: -12
        anchors.bottomMargin: -12
        enabled: root.interactive
        preventStealing: true
        function frac(x) { return Math.min(1, Math.max(0, x / root.width)) }
        onPressed: mouse => root.picked(frac(mouse.x))
        onPositionChanged: mouse => { if (pressed) root.picked(frac(mouse.x)) }
    }
}
