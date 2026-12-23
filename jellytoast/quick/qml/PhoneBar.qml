// The page's bar on the phone (its DESIGN.md, Bottom bar): glyph buttons in
// one row — back (only where the edge swipe doesn't go back), the page's own
// actions, search, more — and the page's one main action at the right end, a
// word on the accent. Layered: a floating glass bar with nothing between its
// cells; flat: cells sharing their lines across the foot. With nothing to
// hold it isn't there. On the search page it is the field you type in.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: bar
    // { name, icon, phoneIcon, text, run, current, danger, enabled }
    property var actions: []
    property var primary: null  // { name, text, run, enabled }
    property bool canBack: false
    property bool canMenu: false   // the places' button (≡), for a mouse
    property bool canSearch: true
    property bool canMore: true
    property bool searching: false
    property bool joined: false    // something stands at its left: flat, they share a line
    property alias text: field.text
    property alias field: field
    property Item frostBehind: null
    signal back()
    signal nav()
    signal search()
    signal more()
    signal submitted(string text)
    signal edited(string text)

    function focusField() { field.forceActiveFocus() }
    // Hidden, a field keeps the focus: the phone's keyboard stayed up over every
    // page after a search, and a closing dialog handed the focus back to it.
    onSearchingChanged: if (!searching) field.focus = false
    function clear() { field.text = "" }

    readonly property bool bare: !searching && !canBack && !canMenu && !canSearch && !canMore
                                 && actions.length === 0 && primary === null
    readonly property bool lone: canSearch && !searching && actions.length === 0 && primary === null
    readonly property bool onlyBack: canBack && !searching && !canSearch && !canMore && actions.length === 0 && primary === null
    readonly property int inset: theme.layered ? 4 : 0
    // As wide as its keys need (beside the mini player): 48 px each, the main one its word's.
    implicitWidth: ((canBack ? 1 : 0) + (canMenu ? 1 : 0) + actions.length + (canSearch ? 1 : 0) + (canMore ? 1 : 0)) * 48
                   + (primary !== null ? main.Layout.preferredWidth : 0)
    implicitHeight: bare ? 0 : theme.layered ? 48 : theme.pitch
    visible: !bare

    MouseArea { anchors.fill: parent }  // nothing on it reaches the row under it

    FloatPane {
        anchors.fill: parent
        radius: theme.radiusBar
        behind: bar.frostBehind
    }
    Rectangle {  // flat: the panel across, a line on top
        visible: !theme.layered
        anchors.fill: parent
        color: theme.panel
        Rectangle { width: parent.width; height: 1; color: theme.line }
        Rectangle { visible: bar.joined; width: 1; height: parent.height; color: theme.line }
    }

    // A cell's line to its left neighbour (flat).
    component Cut: Rectangle {
        visible: !theme.layered && parent && parent.x > 0
        width: 1
        height: parent ? parent.height : 0
        color: theme.line
    }
    component Key: GlyphKey {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 1
        fillInset: bar.inset
        Cut {}
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        visible: !bar.searching
        Key {
            objectName: "termBack"
            Layout.fillWidth: !bar.lone && !bar.onlyBack
            Layout.preferredWidth: bar.lone || bar.onlyBack ? 56 : 1
            visible: bar.canBack
            iconName: "back"
            text: qsTr("Back")
            onClicked: bar.back()
        }
        Key {
            objectName: "promptPath"
            Layout.fillWidth: !bar.lone
            Layout.preferredWidth: bar.lone ? 56 : 1
            visible: bar.canMenu
            iconName: "menu"
            text: qsTr("Places")
            onClicked: bar.nav()
        }
        Repeater {
            // By number: a value that changes (a heart, a toggle) updates its
            // key, it doesn't build the row anew under the finger.
            // (GlyphKey itself, not Key: Python walking the items, as the test
            // rig does, crashed on an inline component made by a Repeater.)
            model: bar.actions.length
            GlyphKey {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                fillInset: bar.inset
                Cut {}
                required property int index
                readonly property var modelData: bar.actions[index] || ({ text: "" })
                objectName: modelData.name || ""
                iconName: modelData.icon || ""
                phoneName: modelData.phoneIcon || iconName
                text: modelData.text
                current: modelData.current === true
                danger: modelData.danger === true
                enabled: modelData.enabled !== false
                onClicked: modelData.run()
            }
        }
        // Nothing else on the bar: the search is its field, across (it opens
        // the search page, where you type in the same place).
        AbstractButton {
            id: wide
            objectName: bar.lone ? "termSearch" : ""
            visible: bar.lone
            Layout.fillWidth: true
            Layout.fillHeight: true
            focusPolicy: Qt.NoFocus
            hoverEnabled: false
            Accessible.name: qsTr("Search")
            onClicked: bar.search()
            background: Item {
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: bar.inset
                    radius: theme.radiusControl
                    color: theme.raised
                    visible: wide.pressed
                }
            }
            contentItem: Item {
                Label {
                    id: mark
                    x: 12
                    height: parent.height
                    verticalAlignment: Text.AlignVCenter
                    text: "❯"
                    color: theme.second
                    font.pixelSize: theme.sizeBody
                }
                Label {
                    x: 12 + mark.implicitWidth + 8
                    height: parent.height
                    verticalAlignment: Text.AlignVCenter
                    text: qsTr("search…")
                    color: theme.textFaint
                    font.pixelSize: theme.sizeBody
                }
            }
        }
        Key {
            objectName: bar.lone ? "" : "termSearch"
            visible: bar.canSearch && !bar.lone
            iconName: "search"
            text: qsTr("Search")
            onClicked: bar.search()
        }
        Key {
            objectName: "termMore"
            Layout.fillWidth: !bar.lone
            Layout.preferredWidth: bar.lone ? 56 : 1
            visible: bar.canMore
            iconName: "more_vert"
            phoneName: "more"
            text: qsTr("More")
            onClicked: bar.more()
        }
        AbstractButton {
            id: main
            objectName: bar.primary ? (bar.primary.name || "barPrimary") : ""
            visible: bar.primary !== null
            enabled: bar.primary !== null && bar.primary.enabled !== false
            text: bar.primary ? bar.primary.text : ""
            Layout.fillHeight: true
            Layout.preferredWidth: Math.max(96, words.advanceWidth + 36) + 2 * bar.inset
            focusPolicy: Qt.NoFocus
            hoverEnabled: false
            onClicked: bar.primary.run()
            TextMetrics { id: words; font.family: mainLabel.font.family; font.pixelSize: theme.sizeBody; font.weight: Font.Bold; text: main.text }
            background: Item {
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: bar.inset
                    radius: theme.radiusControl
                    color: main.pressed || !main.enabled ? theme.raised : theme.accent
                }
            }
            contentItem: Label {
                id: mainLabel
                text: main.text
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                color: !main.enabled ? theme.textFaint : main.pressed ? theme.accent : theme.onAccent
                font.pixelSize: theme.sizeBody
                font.weight: main.pressed ? Font.Bold : Font.Normal
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        visible: bar.searching
        GlyphKey {
            objectName: "termBack"
            visible: bar.canBack
            Layout.fillHeight: true
            fillInset: bar.inset
            iconName: "back"
            text: qsTr("Back")
            onClicked: bar.back()
        }
        AppField {
            id: field
            objectName: "promptField"
            Layout.fillWidth: true
            Layout.fillHeight: true
            bare: true
            placeholderText: qsTr("search…")
            onAccepted: bar.submitted(text)
            onTextEdited: bar.edited(text)
        }
        GlyphKey {
            objectName: "searchClear"
            visible: field.text !== ""
            Layout.fillHeight: true
            Layout.preferredWidth: 48
            fillInset: bar.inset
            iconName: "win_close"
            phoneName: "close"
            tint: theme.textDim
            text: qsTr("Clear")
            onClicked: { field.text = ""; bar.edited(""); field.forceActiveFocus() }
        }
    }
}
