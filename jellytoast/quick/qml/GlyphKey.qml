// The phone's glyph button (its DESIGN.md, Glyph button): the glyph alone, a
// row high and at least 44 px wide, raised with the glyph in the accent while
// pressed. Its word is spoken, and shows above the finger while held.
import QtQuick
import QtQuick.Controls

AbstractButton {
    id: key
    property string iconName
    property string phoneName: iconName
    property color tint: theme.text
    property int glyphSize: theme.sizeGlyph
    property bool current: false   // on: the glyph in the accent
    property bool danger: false
    // Characters in the glyph's place (a player's "+30"), or beside it.
    property string word
    // In a floating bar the fill stays 4 px in, concentric with its corner.
    property int fillInset: 0
    property bool held: false

    implicitWidth: Math.max(44, inner.implicitWidth + 16)
    implicitHeight: theme.pitch
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    Accessible.name: text
    onPressAndHold: held = true
    onPressedChanged: if (!pressed) held = false

    readonly property color ink: !enabled ? theme.textFaint
        : pressed || current ? theme.accent : danger ? theme.danger : tint

    background: Item {
        Rectangle {
            anchors.fill: parent
            anchors.margins: key.fillInset
            radius: Math.min(height / 2, theme.radiusControl)
            color: theme.raised
            visible: key.pressed
        }
    }
    contentItem: Item {
        Row {
            id: inner
            anchors.centerIn: parent
            spacing: 6
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                visible: key.iconName !== ""
                name: key.iconName
                phoneName: key.phoneName
                size: key.glyphSize
                phoneSize: key.glyphSize
                tint: key.ink
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                visible: text !== ""
                text: key.word
                color: key.ink
                font.pixelSize: theme.sizeBody
                font.weight: key.pressed ? Font.Bold : Font.Normal
                font.features: { "tnum": 1 }
            }
        }
    }
    Rectangle {
        visible: key.held && key.text !== ""
        z: 10
        anchors.bottom: parent.top
        anchors.bottomMargin: 4
        x: {
            var mid = (key.width - width) / 2
            void (key.x + key.width)
            var left = key.mapToItem(null, 0, 0).x, room = key.Window.width
            return Math.max(4 - left, Math.min(room - left - width - 4, mid))
        }
        width: hold.implicitWidth + 16
        height: 30
        radius: theme.radiusControl
        color: theme.raised
        border.width: theme.outline
        border.color: theme.line
        Label {
            id: hold
            anchors.centerIn: parent
            text: key.text.toLowerCase()
            color: theme.text
            font.pixelSize: theme.sizeLabel
        }
    }
}
