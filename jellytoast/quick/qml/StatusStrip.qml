// The status strip: a context badge (NOR · SEL · OFF), a playback badge
// (PLAY · PAUSE · CAST …), the breadcrumb, and a right-hand readout. On the
// phone the same strip is the tab bar: put the tabs in `extra`.
import QtQuick
import QtQuick.Controls

Item {
    id: root
    // (`context` and `right` are taken on QML items — hence mode / readout.)
    property string mode: "NOR"
    property string playback: ""
    property string crumb: ""
    property string readout: ""
    default property alias extra: extraRow.data

    implicitHeight: 26

    Rectangle {
        anchors.fill: parent
        color: theme.panel
        border.width: theme.border
        border.color: theme.line
        radius: theme.radius
    }
    Row {
        id: left
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: 1
        Rectangle {
            objectName: "stripMode"
            visible: root.mode !== ""
            width: ctxLabel.implicitWidth + 20
            height: parent.height
            color: theme.accent
            Label {
                id: ctxLabel
                anchors.centerIn: parent
                text: root.mode
                color: theme.onAccent
                font.pixelSize: theme.sizeLabel
                font.weight: Font.DemiBold
            }
        }
        Rectangle {
            objectName: "stripPlayback"
            visible: root.playback !== ""
            width: pbLabel.implicitWidth + 20
            height: parent.height
            color: Qt.rgba(theme.second.r, theme.second.g, theme.second.b, 0.22)
            Label {
                id: pbLabel
                anchors.centerIn: parent
                text: root.playback
                color: theme.second
                font.pixelSize: theme.sizeLabel
            }
        }
        Label {
            visible: root.crumb !== ""
            height: parent.height
            verticalAlignment: Text.AlignVCenter
            leftPadding: 12
            rightPadding: 12
            text: root.crumb
            color: theme.textDim
            font.pixelSize: theme.sizeLabel
        }
        Row {
            id: extraRow
            height: parent.height
        }
    }
    Label {
        visible: root.readout !== ""
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        verticalAlignment: Text.AlignVCenter
        leftPadding: 12
        rightPadding: 12
        text: root.readout
        color: theme.textDim
        font.pixelSize: theme.sizeLabel
    }
}
