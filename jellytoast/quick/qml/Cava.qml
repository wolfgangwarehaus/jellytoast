// Block bars from a list of levels (0..1), coloured by height: quiet bars
// in the dim ink, mids in the second accent, peaks in the accent.
import QtQuick

Item {
    id: root
    property var levels: []
    property int gap: 3
    property color low: theme.textDim
    property color mid: theme.second
    property color high: theme.accent

    implicitHeight: 48
    readonly property int count: levels ? levels.length : 0
    readonly property real cell: count > 0 ? (width - (count - 1) * gap) / count : 0

    Row {
        anchors.fill: parent
        spacing: root.gap
        Repeater {
            model: root.levels
            Rectangle {
                required property real modelData
                anchors.bottom: parent.bottom
                width: root.cell
                height: Math.max(2, Math.round(modelData * root.height))
                color: modelData > 0.7 ? root.high : (modelData > 0.4 ? root.mid : root.low)
            }
        }
    }
}
