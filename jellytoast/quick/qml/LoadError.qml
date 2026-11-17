// A list that couldn't load and has nothing to show: say so and offer
// "Try again" (the model keeps retrying on its own too). `failed` is the
// model's `error && count === 0`; `retry()` asks for another go.
import QtQuick
import QtQuick.Controls

Column {
    id: root
    property bool failed: false
    signal retry()
    objectName: "loadError"
    anchors.centerIn: parent
    spacing: 14
    visible: session.signedIn && failed
    Label {
        anchors.horizontalCenter: parent.horizontalCenter
        color: theme.textDim
        text: qsTr("Couldn't reach the server")
        font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
    }
    PillButton {
        objectName: "retryButton"
        anchors.horizontalCenter: parent.horizontalCenter
        text: qsTr("Try again")
        onClicked: root.retry()
    }
}
