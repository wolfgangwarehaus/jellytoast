// The status strip as the phone's tab bar (PLAN.md §1.4): home · the
// library section · PLAY (opens Now Playing; reads PAUSE / — when idle) ·
// search · ⋯. The lit cell is the accent; the rest is dim ink.
import QtQuick
import QtQuick.Controls

Item {
    id: tabs
    property string section: "album"
    property string sectionLabel: ""
    property bool searching: false      // the search page is up
    property bool playingShown: false   // Now Playing is up
    property bool offline: false
    signal home()
    signal library()
    signal playing()
    signal search()
    signal more()

    implicitHeight: 44
    // (`onX` names are signal handlers in QML — hence the *Lit spelling.)
    readonly property bool homeLit: section === "home" && !searching && !playingShown
    readonly property bool libraryLit: section !== "home" && !searching && !playingShown
    readonly property real unit: (width - 2) / 5

    component Tab: AbstractButton {
        id: tab
        property bool lit: false
        property color inkColor: theme.textDim
        height: parent.height
        focusPolicy: Qt.NoFocus
        hoverEnabled: false
        background: Rectangle {
            color: tab.lit ? theme.accent : "transparent"
            opacity: tab.pressed ? 0.75 : 1
        }
        contentItem: Label {
            text: tab.text
            color: tab.lit ? theme.onAccent : tab.inkColor
            font.pixelSize: theme.sizeLabel
            font.weight: tab.lit ? Font.DemiBold : Font.Normal
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }

    Rectangle {
        anchors.fill: parent
        color: theme.terminal && prefs.frosted ? Qt.rgba(theme.panel.r, theme.panel.g, theme.panel.b, 0.72) : theme.panel
        border.width: 1
        border.color: theme.line
    }
    Row {
        anchors.fill: parent
        anchors.margins: 1
        Tab {
            objectName: "tabHome"
            width: tabs.unit
            text: tabs.offline ? "OFF" : qsTr("home")
            lit: tabs.homeLit
            inkColor: tabs.offline ? theme.second : theme.textDim
            onClicked: tabs.home()
        }
        Tab {
            objectName: "tabLibrary"
            width: tabs.unit * 1.2
            text: tabs.sectionLabel !== "" && tabs.section !== "home" ? tabs.sectionLabel : qsTr("lib")
            lit: tabs.libraryLit
            onClicked: tabs.library()
        }
        Tab {
            objectName: "tabPlaying"
            width: tabs.unit * 1.1
            text: player.playing ? "PLAY" : (player.hasTrack ? "PAUSE" : "—")
            lit: tabs.playingShown
            inkColor: player.hasTrack ? theme.second : theme.textFaint
            enabled: player.hasTrack
            onClicked: tabs.playing()
        }
        Tab {
            objectName: "tabSearch"
            width: tabs.unit
            text: qsTr("search")
            lit: tabs.searching
            onClicked: tabs.search()
        }
        Tab {
            objectName: "tabMore"
            width: tabs.unit * 0.7
            text: "⋯"
            onClicked: tabs.more()
        }
    }
}
