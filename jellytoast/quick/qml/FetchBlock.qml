// key : value facts, the fastfetch way — teal keys, plain values.
//   rows: [{ k: "artist", v: "B.L. Underwood" }, …]
import QtQuick
import QtQuick.Controls

Column {
    id: root
    property var rows: []
    property int keyWidth: 64
    spacing: 2

    Repeater {
        model: root.rows.filter(r => r.v !== undefined && r.v !== null && r.v !== "")
        Row {
            required property var modelData
            spacing: 8
            width: root.width
            Label {
                width: root.keyWidth
                text: modelData.k
                color: theme.second
                font.pixelSize: theme.sizeCaption
                elide: Text.ElideRight
            }
            Label {
                width: parent.width - root.keyWidth - 8
                text: modelData.v
                color: theme.text
                font.pixelSize: theme.sizeCaption
                elide: Text.ElideRight
            }
        }
    }
}
