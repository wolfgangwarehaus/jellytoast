// A selectable chip (filter / choice). `selected` fills it with the accent.
import QtQuick
import QtQuick.Controls

AbstractButton {
    id: chip
    property bool selected: false
    property string iconName: ""
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    implicitHeight: 38
    implicitWidth: row.implicitWidth + 28
    background: Rectangle {
        visible: !theme.terminal  // the terminal look: just the word, accent when selected
        radius: height / 2
        color: chip.selected ? theme.accent : "transparent"
        border.width: chip.selected ? 0 : 1
        border.color: theme.terminal ? theme.line : theme.textFaint
        opacity: chip.pressed ? 0.75 : 1
    }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 6
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                visible: !theme.terminal && (chip.selected || chip.iconName !== "")
                name: chip.iconName !== "" ? chip.iconName : "check"
                size: 16
                tint: chip.selected ? theme.onAccent : theme.textDim
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                text: chip.text
                color: theme.terminal
                    ? (chip.selected || chip.pressed ? theme.accent : theme.text)
                    : (chip.selected ? theme.onAccent : theme.text)
                font.pixelSize: theme.px(14)
                font.weight: chip.selected ? Font.DemiBold : Font.Normal
            }
        }
    }
}
