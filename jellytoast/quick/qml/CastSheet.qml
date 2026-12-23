// "Play on…" — pick a speaker / TV to cast to, or come back to this phone.
// While casting, a card up top shows where it's playing, the speaker's own
// volume (each speaker's, for a group) and Stop casting.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Drawer {
    id: sheet
    objectName: "castSheet"
    signal openSettings()
    parent: Overlay.overlay
    edge: Qt.BottomEdge
    width: parent ? parent.width : 400
    // No swipe-to-close: the list scrolls, and a scroll back up that ran
    // past the top closed the sheet. The ×, a tap above the sheet or Esc /
    // Back close it. A non-interactive Drawer ignores taps outside itself,
    // so it covers the whole window and its top `gap` is a clear strip
    // (over the dim) that closes it.
    interactive: false
    height: parent ? parent.height : 800
    // Fixed sheet height: devices are discovered while it's open, and a
    // sheet that grew with them would move rows under the finger.
    readonly property int gap: Math.round(height * 0.22)
    modal: true
    dim: true
    Overlay.modal: Rectangle { color: theme.scrim }
    Shortcut {
        sequences: [StandardKey.Cancel]
        enabled: sheet.opened
        onActivated: sheet.close()
    }
    BackKey { popup: sheet }  // Back: Main.qml's one shortcut closes the newest popup
    onOpened: {
        if (cast.enabled)
            cast.scan()
        if (cast.activeKind === "group")
            cast.loadMembers()
    }
    onClosed: { cast.stopScan(); membersOpen = false }

    property bool membersOpen: false

    function glyphFor(kind, type) {
        if (type === "airplay")
            return "airplay"
        return kind === "group" ? "speaker_group" : kind === "display" ? "tv" : "speaker"
    }
    function typeLabel(type) {
        return ({ chromecast: "Chromecast", dlna: "DLNA", sonos: "Sonos", airplay: "AirPlay" })[type] || ""
    }

    // Frosted glass over the app (the page stack, or Now Playing while it's
    // up — both layers, so this is one quad per frame; the sheet lives in
    // the overlay, outside them). Runs past the bottom edge so only the top
    // corners are rounded; `track` follows the slide-in.
    background: Item {
        FrostedPane {
            anchors.fill: parent
            anchors.topMargin: sheet.gap
            anchors.bottomMargin: -18
            // Only while open: a sheet keeping the window's content as its
            // texture source crashed window teardown.
            // (The window is null until the sheet is parented into the overlay.)
            behind: !theme.phone && sheet.visible && ApplicationWindow.window ? ApplicationWindow.window.frostBehind : null
            track: sheet.position
            radius: theme.layered ? theme.radiusLarge : theme.terminal ? 0 : 18
            tint: theme.phone ? theme.panel : theme.surface
            tintOpacity: 0.78
        }
        // Terminal look: a 1 px outlined box, like the other sheets.
        Rectangle {
            visible: theme.terminal && !theme.layered
            anchors.fill: parent
            anchors.topMargin: sheet.gap
            color: "transparent"
            border.width: theme.border
            border.color: theme.line
        }
    }

    Item {  // the clear strip above the sheet
        objectName: "castDismiss"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: sheet.gap
        // A MouseArea, not a TapHandler: it keeps the press, which would
        // otherwise go on to Now Playing under it and close that too.
        MouseArea { anchors.fill: parent; onClicked: sheet.close() }
    }

    // ── header ──
    RowLayout {
        id: header
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: sheet.gap + (theme.phone ? 2 : 12)
        anchors.leftMargin: theme.phone ? 12 : 20
        anchors.rightMargin: theme.phone ? 0 : 8
        height: 44
        Label {
            Layout.fillWidth: true
            text: qsTr("Play on")
            color: theme.text
            // Terminal look: a sheet title is a panel title — body size,
            // lowercase ("play on"), like the other sheets' headings.
            font.pixelSize: theme.phone ? theme.sizeHeading : theme.terminal ? theme.sizeBody : theme.px(20)
            font.weight: theme.phone ? Font.Medium : Font.DemiBold
            font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
        }
        BusyIndicator {
            Layout.preferredWidth: 26; Layout.preferredHeight: 26
            running: cast.scanning && !theme.phone
            visible: running
        }
        Label {  // the phone: words, no spinner
            visible: theme.phone && cast.scanning
            Layout.rightMargin: 12
            text: qsTr("looking…")
            color: theme.textDim
            font.pixelSize: theme.sizeLabel
        }
        IconButton {
            objectName: "castRescan"
            visible: cast.enabled && !cast.scanning
            iconName: "refresh"
            onClicked: cast.scan()
        }
        IconButton {
            objectName: "castClose"
            visible: !theme.phone  // back, or a tap over the sheet
            iconName: "win_close"
            onClicked: sheet.close()
        }
    }

    Flickable {
        id: body
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.topMargin: 6
        contentHeight: col.implicitHeight + 24
        boundsBehavior: Flickable.DragAndOvershootBounds
        maximumFlickVelocity: theme.scrollMaxVelocity
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100
        clip: true

        ColumnLayout {
            id: col
            x: theme.phone ? 12 : 16
            width: body.width - 2 * x
            spacing: 2

            // Nothing enabled → nothing can be found.
            ColumnLayout {
                visible: !cast.enabled
                Layout.fillWidth: true
                Layout.topMargin: 8
                spacing: 12
                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: theme.textDim
                    text: qsTr("Turn on the kinds of speakers and TVs you use in Settings → Casting.")
                }
                PillButton {
                    objectName: "castOpenSettings"
                    text: qsTr("Open Settings")
                    onClicked: { sheet.close(); sheet.openSettings() }
                }
            }

            // ── now casting ──
            Rectangle {
                id: card
                objectName: "castCard"
                visible: cast.active !== ""
                Layout.fillWidth: true
                Layout.preferredHeight: cardCol.implicitHeight + 32
                Layout.bottomMargin: 14
                radius: theme.phone ? theme.radiusLarge / 2 : theme.terminal ? 0 : 18
                color: theme.phone && theme.layered ? theme.raised : theme.terminal ? "transparent" : theme.raised
                border.width: theme.phone ? theme.outline : theme.terminal ? 1 : 0
                border.color: theme.line

                ColumnLayout {
                    id: cardCol
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 12

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 14
                        Rectangle {
                            Layout.preferredWidth: 52; Layout.preferredHeight: 52
                            radius: theme.phone ? theme.radiusControl : theme.terminal ? 0 : 26
                            color: theme.phone ? "transparent" : theme.accent
                            Icon {
                                anchors.centerIn: parent
                                name: sheet.glyphFor(cast.activeKind, "")
                                tint: theme.phone ? theme.accent : theme.onAccent
                                size: 26
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Label {
                                text: qsTr("PLAYING ON")
                                color: theme.accent
                                font.pixelSize: theme.px(11)
                                font.letterSpacing: theme.phone ? 0 : 1.2
                                font.weight: theme.phone ? Font.Normal : Font.DemiBold
                                font.capitalization: theme.phone ? Font.AllLowercase : Font.MixedCase
                            }
                            Label {
                                objectName: "castCardName"
                                Layout.fillWidth: true
                                text: cast.active
                                color: theme.text
                                elide: Text.ElideRight
                                font.pixelSize: theme.phone ? theme.sizeHeading : theme.px(18)
                                font.weight: theme.phone ? Font.Medium : Font.DemiBold
                            }
                        }
                    }

                    // The speaker's own volume (never the phone's).
                    RowLayout {
                        Layout.fillWidth: true
                        visible: cast.volumeControl
                        spacing: 10
                        Icon {
                            name: volSlider.value < 1 ? "volume_muted" : "volume"
                            tint: theme.textDim
                            size: 20
                        }
                        AppSlider {
                            id: volSlider
                            objectName: "castVolume"
                            Layout.fillWidth: true
                            from: 0; to: 100; stepSize: 1
                            value: cast.volume
                            live: true
                            // A drag sends a level per tick; the device gets
                            // at most a few a second.
                            onMoved: volPush.restart()
                            onPressedChanged: if (!pressed) { volPush.stop(); cast.setVolume(value) }
                            Timer { id: volPush; interval: 150; onTriggered: cast.setVolume(volSlider.value) }
                        }
                        Label {
                            Layout.preferredWidth: 34
                            horizontalAlignment: Text.AlignRight
                            text: Math.round(volSlider.value)
                            color: theme.textDim
                            font.pixelSize: theme.px(13)
                            font.features: { "tnum": 1 }
                        }
                    }

                    // A group: each speaker's own level.
                    ItemDelegate {
                        objectName: "castMembersToggle"
                        visible: cast.activeKind === "group"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 40
                        leftPadding: 0; rightPadding: 0
                        focusPolicy: Qt.NoFocus
                        hoverEnabled: false
                        background: null
                        onClicked: {
                            sheet.membersOpen = !sheet.membersOpen
                            if (sheet.membersOpen && cast.members.length === 0)
                                cast.loadMembers()
                        }
                        contentItem: RowLayout {
                            spacing: 10
                            Icon { name: "speaker"; tint: theme.textDim; size: 20 }
                            Label {
                                Layout.fillWidth: true
                                text: qsTr("Speakers in this group")
                                color: theme.text
                                font.pixelSize: theme.px(14)
                            }
                            BusyIndicator {
                                Layout.preferredWidth: 20; Layout.preferredHeight: 20
                                running: cast.membersLoading && sheet.membersOpen
                                visible: running
                            }
                            Icon {
                                name: "chevron_down"
                                tint: theme.textDim
                                size: 18
                                rotation: sheet.membersOpen ? 180 : 0
                                Behavior on rotation { NumberAnimation { duration: 150 } }
                            }
                        }
                    }
                    Repeater {
                        model: cast.members
                        ColumnLayout {
                            required property var modelData
                            visible: sheet.membersOpen && cast.activeKind === "group"
                            Layout.fillWidth: true
                            Layout.leftMargin: 30
                            spacing: 0
                            Label {
                                Layout.fillWidth: true
                                text: modelData.name
                                color: modelData.available ? theme.text : theme.textFaint
                                elide: Text.ElideRight
                                font.pixelSize: theme.px(13)
                            }
                            AppSlider {
                                id: memberSlider
                                Layout.fillWidth: true
                                enabled: modelData.available
                                from: 0; to: 100; stepSize: 1
                                value: modelData.volume
                                onMoved: memberPush.restart()
                                onPressedChanged: if (!pressed) { memberPush.stop(); cast.setMemberVolume(modelData.uuid, value) }
                                Timer {
                                    id: memberPush
                                    interval: 150
                                    onTriggered: cast.setMemberVolume(modelData.uuid, memberSlider.value)
                                }
                            }
                        }
                    }

                    PillButton {
                        objectName: "castStop"
                        Layout.alignment: Qt.AlignHCenter
                        Layout.topMargin: 2
                        iconName: "stop"
                        text: qsTr("Stop casting")
                        onClicked: cast.disconnect()
                    }
                }
            }

            component SectionLabel: Label {
                Layout.fillWidth: true
                Layout.topMargin: 12
                Layout.bottomMargin: 2
                leftPadding: theme.phone ? 0 : 4
                color: theme.phone ? theme.textFaint : theme.textDim
                font.pixelSize: theme.px(12)
                font.letterSpacing: theme.terminal ? 0 : 1.0
                font.weight: theme.phone ? Font.Normal : Font.DemiBold
                font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
            }

            component DeviceRow: ItemDelegate {
                id: drow
                property string label
                property string detail
                property string glyph: "cast"
                property bool current: false
                property bool busy: false
                Layout.fillWidth: true
                Layout.preferredHeight: theme.phone ? 48 : 60
                focusPolicy: Qt.NoFocus
                hoverEnabled: false
                // Same geometry as SheetRow (the other sheets' rows): 22 px
                // glyph, 16 px gap, 10 px corners — plus a detail line.
                leftPadding: theme.phone ? 0 : 4
                Binding on rightPadding { when: theme.phone; value: 0 }
                Binding on leftInset { when: theme.phone; value: -8 }
                Binding on rightInset { when: theme.phone; value: -8 }
                background: Rectangle {
                    radius: theme.phone ? theme.radiusControl : theme.terminal ? 0 : 10
                    // the phone marks the current one by its colour alone
                    color: theme.phone ? theme.raised : drow.current ? theme.accent : theme.text
                    opacity: theme.phone ? (drow.pressed ? 1 : 0) : drow.current ? 0.12 : (drow.pressed ? 0.08 : 0)
                }
                contentItem: RowLayout {
                    spacing: 16
                    Icon {
                        name: drow.glyph
                        tint: drow.current ? theme.accent : theme.textDim
                        size: theme.phone ? 18 : 22
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Label {
                            Layout.fillWidth: true
                            text: drow.label
                            color: drow.current ? theme.accent : theme.text
                            elide: Text.ElideRight
                            font.pixelSize: theme.px(16)
                            font.weight: drow.current && !theme.phone ? Font.DemiBold : Font.Normal
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: text !== ""
                            text: drow.busy ? qsTr("Connecting…") : drow.detail
                            color: theme.textDim
                            elide: Text.ElideRight
                            font.pixelSize: theme.px(12)
                        }
                    }
                    BusyIndicator {
                        Layout.preferredWidth: 24; Layout.preferredHeight: 24
                        running: drow.busy && !theme.phone
                        visible: running
                    }
                    Icon { visible: drow.current; name: "check"; tint: theme.accent; size: 20 }
                }
            }

            DeviceRow {
                objectName: "castThisDevice"
                visible: cast.enabled
                label: theme.phone ? qsTr("this phone") : qsTr("This phone")
                glyph: "phone"
                current: cast.active === ""
                onClicked: { if (cast.active !== "") cast.disconnect(); sheet.close() }
            }

            SectionLabel {
                visible: cast.enabled && speakerRows.count > 0
                text: qsTr("SPEAKERS & TVS")
            }
            Repeater {
                id: speakerRows
                // Only `devices` here: any other dependency (enabled,
                // scanning…) would re-run the binding and rebuild every row
                // under the finger.
                model: cast.devices.filter(d => d.kind !== "group")
                DeviceRow {
                    required property var modelData
                    objectName: "castDevice_" + modelData.name
                    visible: cast.enabled
                    label: modelData.name
                    detail: sheet.typeLabel(modelData.type)
                    glyph: sheet.glyphFor(modelData.kind, modelData.type)
                    current: cast.active === modelData.name
                    busy: cast.connecting === modelData.uuid
                    onClicked: cast.castTo(modelData.uuid)
                }
            }

            SectionLabel {
                visible: cast.enabled && groupRows.count > 0
                text: qsTr("GROUPS")
            }
            Repeater {
                id: groupRows
                model: cast.devices.filter(d => d.kind === "group")
                DeviceRow {
                    required property var modelData
                    objectName: "castDevice_" + modelData.name
                    visible: cast.enabled
                    label: modelData.name
                    detail: qsTr("Speaker group")
                    glyph: "speaker_group"
                    current: cast.active === modelData.name
                    busy: cast.connecting === modelData.uuid
                    onClicked: cast.castTo(modelData.uuid)
                }
            }

            ColumnLayout {
                visible: cast.enabled && !cast.scanning && cast.devices.length === 0
                Layout.fillWidth: true
                Layout.topMargin: 14
                spacing: 12
                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: theme.textDim
                    text: theme.phone ? qsTr("no speakers or tvs on this network") : qsTr("No speakers or TVs found on this network.")
                }
                PillButton {
                    objectName: "castSearchAgain"
                    text: qsTr("Search again")
                    onClicked: cast.scan()
                }
            }
            Label {
                visible: cast.enabled && cast.scanning && cast.devices.length === 0 && !theme.phone  // its heading says so
                Layout.fillWidth: true
                Layout.topMargin: 14
                color: theme.textDim
                text: qsTr("Looking for speakers and TVs…")
            }
        }
    }
}
