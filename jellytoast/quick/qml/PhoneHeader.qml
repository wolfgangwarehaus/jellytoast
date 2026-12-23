// The page's header on the phone (its DESIGN.md, Header): one read-only row —
// the title at the left, at most one dim value at the right (a count). In the
// layered feel a floating bar like the bottom one, the page scrolling under
// it; flat, a strip on the ground with a line under it.
import QtQuick
import QtQuick.Controls
import QtQuick.Effects

Item {
    id: head
    property string title
    property string value
    property color valueColor: theme.textDim
    readonly property int gap: theme.layered ? 8 : 0

    implicitHeight: theme.layered ? 48 + gap : theme.pitch + 1

    // Takes what lands on it: a row scrolled under it shouldn't.
    MouseArea { anchors.fill: parent }

    Item {
        id: shell
        anchors.fill: parent
        anchors.topMargin: head.gap
        anchors.leftMargin: theme.floatInset
        anchors.rightMargin: theme.floatInset

        // Starts lower down, so it has faded out by the window's top: the
        // status strip above is another window, and a cut shadow showed.
        RectangularShadow {
            anchors.fill: parent
            anchors.topMargin: Math.max(0, Math.min(shell.height / 2, theme.shadowBlur - Math.round(theme.shadowY / 2) - head.gap))
            visible: theme.layered && theme.shadowColor.a > 0
            radius: theme.radiusBar
            offset: Qt.vector2d(0, Math.round(theme.shadowY / 2))
            blur: theme.shadowBlur
            color: theme.shadowColor
        }
        // Solid, not glass: at the header's tint the blur is hardly seen, and
        // it would cost the 6T another blurred layer on every page.
        Rectangle {
            anchors.fill: parent
            radius: theme.radiusBar
            color: theme.layered ? theme.panel : theme.background
            border.width: theme.layered ? theme.outline : 0
            border.color: theme.line
        }
        Label {
            objectName: "headerTitle"
            anchors.left: parent.left
            anchors.right: worth.left
            anchors.leftMargin: 12
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            text: head.title
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: theme.text
            font.pixelSize: theme.sizeHeading
            font.weight: Font.Normal
        }
        Label {
            id: worth
            objectName: "headerValue"
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: head.value
            textFormat: Text.PlainText
            color: head.valueColor
            font.pixelSize: theme.sizeLabel
        }
        Rectangle {
            visible: !theme.layered
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: theme.line
        }
    }
}
