// Sign in to Jellyfin or Navidrome / Subsonic.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    // The top bar and mini player float over the page as frosted glass, so
    // content scrolls under them; these keep it clear at rest (see Main).
    readonly property real insetTop: StackView.view ? StackView.view.insetTop : 0
    readonly property real insetBottom: StackView.view ? StackView.view.insetBottom : 0
    id: page
    objectName: "signInPage"
    property string title: qsTr("Sign in")
    readonly property bool loading: session.busy

    property string kind: session.serverKind === "subsonic" ? "subsonic" : "jellyfin"

    // Prefill once — a binding would re-apply on every session change and
    // wipe what was typed (e.g. after a wrong password).
    Component.onCompleted: {
        server.text = session.serverUrl
        user.text = session.username
    }

    function submit() {
        session.signIn(page.kind, server.text, user.text, pass.text)
    }

    BlockFrame {
        id: frame
        objectName: "signInFrame"
        insetTop: page.insetTop
        insetBottom: page.insetBottom
        title: qsTr("sign in")
    }

    Flickable {
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        maximumFlickVelocity: theme.scrollMaxVelocity
        anchors.fill: parent
        anchors.topMargin: frame.contentTop
        anchors.bottomMargin: frame.contentBottom
        anchors.leftMargin: frame.contentSide
        anchors.rightMargin: frame.contentSide
        // as wide as the page: unset, the content takes its widest row's width
        // (the two server pills), and the form ran off a phone's right edge
        contentWidth: width
        contentHeight: frame.listTop + form.implicitHeight + 48 + frame.listBottom
        boundsBehavior: Flickable.DragAndOvershootBounds
        clip: true

        ColumnLayout {
            id: form
            x: theme.phone ? theme.listInset : 24
            y: 24 + frame.listTop
            width: parent.width - 2 * x
            spacing: 14

            Label {
                Layout.fillWidth: true
                text: qsTr("Connect to your music server")
                color: theme.text
                wrapMode: Text.WordWrap
                visible: !theme.phone  // its header says where you are
                font.pixelSize: theme.px(22)
                font.weight: Font.DemiBold
            }

            // Server type: two pills (the second under the first where a
            // narrow screen has no room for both)
            Flow {
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: [{ k: "jellyfin", label: "Jellyfin" }, { k: "subsonic", label: qsTr("Navidrome / Subsonic") }]
                    PillButton {
                        required property var modelData
                        objectName: "kind_" + modelData.k
                        text: modelData.label
                        own: false  // server names keep their case
                        // the phone: one filled button to a page, the one that signs in
                        filled: page.kind === modelData.k && !theme.phone
                        picked: page.kind === modelData.k
                        onClicked: page.kind = modelData.k
                    }
                }
            }

            component Field: TextField {
                Layout.fillWidth: true
                Layout.preferredHeight: theme.phone ? 44 : 48
                color: theme.text
                placeholderTextColor: theme.terminal ? theme.textDim : theme.textFaint
                font.pixelSize: theme.px(16)
                leftPadding: 16
                background: Rectangle {
                    radius: theme.phone ? theme.radiusBar : theme.terminal ? 0 : 12
                    color: theme.phone && theme.layered ? theme.raised : theme.terminal ? theme.background : theme.surface
                    border.width: theme.phone ? (parent.activeFocus ? 1 : theme.outline) : theme.terminal ? 1 : 0
                    border.color: parent.activeFocus ? theme.accent : theme.line
                }
            }

            Field {
                id: server
                objectName: "serverField"
                placeholderText: qsTr("Server address, e.g. music.example.com")
                inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoAutoUppercase
                onAccepted: user.forceActiveFocus()
            }
            Field {
                id: user
                objectName: "userField"
                placeholderText: qsTr("Username")
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
                onAccepted: pass.forceActiveFocus()
            }
            Field {
                id: pass
                objectName: "passwordField"
                placeholderText: qsTr("Password")
                echoMode: TextInput.Password
                onAccepted: page.submit()
            }

            Label {
                objectName: "signInError"
                Layout.fillWidth: true
                visible: session.error !== ""
                text: session.error
                color: theme.danger
                wrapMode: Text.WordWrap
                font.pixelSize: theme.px(14)
            }

            PillButton {
                objectName: "signInButton"
                Layout.fillWidth: true
                filled: true
                enabled: !session.busy
                text: session.busy ? qsTr("Signing in…") : qsTr("Sign in")
                onClicked: page.submit()
            }
            PillButton {
                objectName: "quickConnectButton"
                Layout.fillWidth: true
                visible: page.kind === "jellyfin" && session.quickConnectCode === ""
                enabled: !session.busy
                text: qsTr("Use Quick Connect")
                onClicked: session.quickConnect(server.text)
            }
            // Quick Connect: the code to approve elsewhere.
            ColumnLayout {
                Layout.fillWidth: true
                visible: session.quickConnectCode !== ""
                spacing: 8
                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: theme.textDim
                    text: qsTr("On a device that's already signed in to Jellyfin, open Quick Connect and enter:")
                }
                Label {
                    objectName: "quickConnectCode"
                    Layout.alignment: Qt.AlignHCenter
                    text: session.quickConnectCode
                    color: theme.text
                    font.pixelSize: 40
                    font.weight: Font.Bold
                    font.letterSpacing: 6
                }
                Label {
                    Layout.alignment: Qt.AlignHCenter
                    color: theme.textDim
                    font.pixelSize: theme.px(13)
                    text: qsTr("Waiting for approval…")
                }
                PillButton {
                    Layout.alignment: Qt.AlignHCenter
                    text: qsTr("Cancel")
                    onClicked: session.cancelQuickConnect()
                }
            }
            PillButton {
                objectName: "demoButton"
                Layout.fillWidth: true
                enabled: !session.busy
                text: qsTr("Try a demo server")
                onClicked: {
                    var d = session.demo(page.kind)
                    if (!d.url)
                        return
                    server.text = d.url
                    user.text = d.username
                    pass.text = d.password
                    page.submit()
                }
            }
            Label {
                Layout.fillWidth: true
                text: qsTr("The demo is a public server run by the Jellyfin / Navidrome projects.")
                color: theme.textDim
                wrapMode: Text.WordWrap
                font.pixelSize: theme.px(12)
            }
        }
    }
}
