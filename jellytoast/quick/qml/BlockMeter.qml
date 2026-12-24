// A segmented block meter (seek, volume): `segments` cells, the first
// `value` share lit in `fill`. Interactive: tap or drag picks a fraction.
// The phone (its DESIGN.md, Meter): two rows of dots, a column per step, the
// ones done a little bigger in the accent; one you can move shows its value as
// a square of four, and as words over it (`tip`) while dragged. It reports
// where you let go.
import QtQuick

Item {
    id: root
    property real value: 0  // 0..1
    property int segments: 32
    property color fill: theme.accent
    property color track: theme.line
    property bool interactive: false
    signal picked(real frac)
    // The phone: the value's square, and what to say over it while dragged.
    property bool marker: interactive
    property bool dragged: touch.pressed && interactive
    property real dragFrac: 0
    property var tip: f => Math.round(f * 100) + "%"

    implicitHeight: theme.phone ? 12 : theme.terminal ? 18 : 10
    // Terminal look: one character per cell, as many as fit.
    readonly property int cells: theme.terminal ? Math.max(1, Math.floor(width / Math.max(1, probe.contentWidth))) : segments
    readonly property int lit: Math.round(Math.min(1, Math.max(0, value)) * cells)
    readonly property real cell: segments > 0 ? (width - (segments - 1) * 2) / segments : 0

    Item {
        id: dots
        visible: theme.phone
        readonly property int pitch: 6
        readonly property int count: theme.phone ? Math.max(2, Math.floor(root.width / pitch)) : 0
        readonly property int done: Math.round(Math.min(1, Math.max(0, root.dragged ? root.dragFrac : root.value)) * count)
        readonly property int mark: root.marker ? Math.max(0, Math.min(count - 2, done - 2)) : -9
        width: count * pitch
        height: 2 * pitch
        anchors.centerIn: parent
        Repeater {
            model: dots.count * 2
            Rectangle {
                required property int index
                readonly property int column: index >> 1
                readonly property bool on: column < dots.done
                readonly property bool marked: column === dots.mark || column === dots.mark + 1
                readonly property real size: dots.pitch * (marked ? 0.43 : on ? 0.33 : 0.25)
                width: size
                height: size
                radius: theme.radius === 0 ? 0 : size / 2
                x: (column + 0.5) * dots.pitch - size / 2
                y: ((index & 1) + 0.5) * dots.pitch - size / 2
                color: marked && root.enabled ? theme.accentBright : on ? root.fill : theme.textFaint
            }
        }
        Rectangle {
            visible: root.dragged
            x: Math.max(0, Math.min(dots.width - width, (dots.mark + 1) * dots.pitch - width / 2))
            y: -height - 6
            width: said.implicitWidth + 16
            height: said.implicitHeight + 8
            radius: theme.layered ? theme.radiusControl : 0
            color: theme.raised
            Text {
                id: said
                anchors.centerIn: parent
                text: root.dragged ? root.tip(root.dragFrac) : ""
                color: theme.accent
                font.pixelSize: theme.sizeLabel
            }
        }
    }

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
        visible: theme.terminal && !theme.phone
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
        onPressed: mouse => {
            root.dragFrac = frac(mouse.x)
            if (!theme.phone)
                root.picked(root.dragFrac)
        }
        onPositionChanged: mouse => {
            if (!pressed)
                return
            root.dragFrac = frac(mouse.x)
            if (!theme.phone)
                root.picked(root.dragFrac)
        }
        onReleased: if (theme.phone) root.picked(root.dragFrac)
    }
}
