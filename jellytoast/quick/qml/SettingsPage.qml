// Phone settings: account, playback, about.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    // The top bar and mini player float over the page as frosted glass, so
    // content scrolls under them; these keep it clear at rest (see Main).
    readonly property real insetTop: StackView.view ? StackView.view.insetTop : 0
    readonly property real insetBottom: StackView.view ? StackView.view.insetBottom : 0
    id: page
    objectName: "settingsPage"
    property string title: qsTr("Settings")
    readonly property bool loading: false
    readonly property bool alone: true    // the whole width, sideways too (see Main)
    readonly property bool barless: true  // nothing for the phone's bar here
    // Where the words start, and what a row (12 px of its own) adds to it.
    readonly property int edge: theme.phone ? theme.listInset : 24
    readonly property int side: theme.phone ? theme.listInset - 12 : 8

    // A section heading. Terminal look: like the desktop's settings — the
    // page is one block cut into sections, each title centred in
    // `┤ name ├` with a 1 px line above it closing the section before
    // (`rule: false` on the first).
    component Heading: Label {
        id: heading
        property bool rule: true
        Layout.fillWidth: true
        // The phone: small, faint and lowercase at the left (its DESIGN.md,
        // Section heading), half a row of air over it.
        Layout.topMargin: theme.phone ? (rule ? 20 : 4) : theme.terminal ? (rule ? 14 : 0) : 18
        leftPadding: theme.phone ? page.edge : theme.terminal ? 0 : 24
        topPadding: theme.terminal && !theme.phone ? 10 : 0
        bottomPadding: theme.phone ? 6 : theme.terminal ? 4 : 0
        horizontalAlignment: theme.terminal && !theme.phone ? Text.AlignHCenter : Text.AlignLeft
        color: theme.phone ? theme.textFaint : theme.textDim
        // Terminal look: the section titles run bigger than their rows.
        font.pixelSize: theme.phone ? theme.sizeLabel : theme.terminal ? theme.px(16) : theme.px(12)
        font.weight: theme.terminal ? Font.Normal : Font.DemiBold
        font.letterSpacing: theme.terminal ? 0 : 1
        font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
        property string name
        text: theme.terminal && !theme.phone ? "┤ " + name + " ├" : name
        Rectangle {
            visible: theme.terminal && !theme.phone && heading.rule
            anchors.top: parent.top
            // the layered feel: a hairline, in from the sides
            x: theme.layered ? 12 : 0
            width: parent.width - 2 * x
            height: 1
            color: theme.layered ? theme.hairline : theme.line
        }
    }

    // A row showing a choice; tap to pick from `options` ({label, value}).
    component ChoiceRow: ItemDelegate {
        id: choice
        property string label
        property var options: []
        property string value
        signal picked(string value)
        Layout.fillWidth: true
        Layout.preferredHeight: theme.phone ? theme.pitch : 56
        focusPolicy: Qt.NoFocus
        hoverEnabled: false
        topPadding: theme.phone ? 0 : 12
        bottomPadding: topPadding
        background: Rectangle {
            color: theme.phone ? theme.raised : theme.text
            opacity: choice.pressed ? (theme.phone ? 1 : 0.08) : 0
        }
        RowLine {}
        contentItem: RowLayout {
            Label {
                text: choice.label
                color: theme.text
                font.pixelSize: theme.terminal ? theme.px(14) : theme.px(16)
                font.capitalization: theme.phone ? Font.AllLowercase : Font.MixedCase
                Layout.fillWidth: true
                leftPadding: theme.phone ? 0 : 4
            }
            Label {
                font.capitalization: theme.phone ? Font.AllLowercase : Font.MixedCase
                text: (choice.options.find(o => o.value === choice.value) || { label: choice.value }).label
                color: theme.textDim
                font.pixelSize: theme.terminal ? theme.px(13) : theme.px(15)
            }
            Icon { visible: !theme.phone; name: "chevron_down"; tint: theme.textDim; size: 16 }
        }
        onClicked: theme.phone ? choices.show(choice.label, choice.options, choice.value, v => choice.picked(v))
                               : menu.popup(choice, choice.width - menu.width, choice.height)
        BackKey { popup: menu }  // beside the menu: inside it an Item would be an entry
        Menu {
            id: menu
            margins: 0  // stays inside the window: a row near the bottom opens its menu upward
            Repeater {
                model: choice.options
                MenuItem {
                    required property var modelData
                    text: modelData.label
                    checkable: true
                    checked: modelData.value === choice.value
                    onTriggered: choice.picked(modelData.value)
                }
            }
        }
    }

    // The phone: the line under a row, in from the words' edge.
    component RowLine: Rectangle {
        visible: theme.phone
        anchors.bottom: parent ? parent.bottom : undefined
        x: 12
        width: parent ? parent.width - 24 : 0
        height: 1
        color: theme.layered ? theme.hairline : theme.line
    }
    // The phone: something to do, as a row like the others, its glyph at the right.
    component ActionRow: SheetRow {
        visible: theme.phone
        divided: false
        Layout.fillWidth: true
        Layout.preferredHeight: visible ? theme.pitch : 0
        Layout.leftMargin: page.edge
        Layout.rightMargin: page.edge
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: theme.layered ? theme.hairline : theme.line
        }
    }
    ChoiceSheet { id: choices; objectName: "choiceSheet" }

    BlockFrame {
        id: frame
        objectName: "settingsFrame"
        insetTop: page.insetTop
        insetBottom: page.insetBottom
        title: qsTr("settings")
    }

    Flickable {
        objectName: "settingsFlick"
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        maximumFlickVelocity: theme.scrollMaxVelocity
        anchors.fill: parent
        anchors.topMargin: frame.contentTop
        anchors.bottomMargin: frame.contentBottom
        anchors.leftMargin: frame.contentSide
        anchors.rightMargin: frame.contentSide
        contentHeight: frame.listTop + col.implicitHeight + 32 + frame.listBottom
        boundsBehavior: Flickable.DragAndOvershootBounds
        clip: true

        ColumnLayout {
            id: col
            y: frame.listTop
            width: parent.width
            spacing: 0

            Heading { name: qsTr("ACCOUNT"); rule: false }
            Label {
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge; topPadding: 8
                horizontalAlignment: theme.terminal && !theme.phone ? Text.AlignHCenter : Text.AlignLeft
                text: session.username
                color: theme.text
                font.pixelSize: theme.terminal ? theme.px(14) : theme.px(17)
                font.weight: Font.Medium
                elide: Text.ElideRight
            }
            Label {
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge; bottomPadding: 12
                horizontalAlignment: theme.terminal && !theme.phone ? Text.AlignHCenter : Text.AlignLeft
                text: (session.serverKind === "subsonic" ? "Navidrome / Subsonic" : "Jellyfin") + " · " + session.serverUrl
                color: theme.textDim
                font.pixelSize: theme.px(13)
                elide: Text.ElideMiddle
            }
            ActionRow {
                objectName: theme.phone ? "signOutButton" : ""
                iconName: "forward"
                phoneIcon: "logout"
                text: qsTr("Sign out")
                onClicked: confirm.open()
            }
            PillButton {
                visible: !theme.phone
                objectName: theme.phone ? "" : "signOutButton"
                // Terminal look: centred under the section's title, a step smaller.
                Layout.alignment: theme.terminal ? Qt.AlignHCenter : Qt.AlignLeft
                Layout.leftMargin: theme.terminal ? 0 : 24
                textSize: theme.terminal ? theme.px(13) : 15
                text: qsTr("Sign out")
                bracket: true
                onClicked: confirm.open()
            }

            Heading { name: qsTr("LOOK") }
            ChoiceRow {
                objectName: "lookRow"
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Look")
                options: prefs.looks
                value: prefs.look
                onPicked: v => prefs.setLook(v)
            }
            Label {
                visible: prefs.look !== theme.look
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge; bottomPadding: 6
                text: qsTr("Takes effect next time jellytoast starts.")
                wrapMode: Text.Wrap
                color: theme.textDim
                font.pixelSize: theme.px(12)
            }
            ChoiceRow {
                objectName: "asciiArtRow"
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Album art")
                options: prefs.asciiArtStyles
                value: prefs.asciiArt
                onPicked: v => prefs.setAsciiArt(v)
            }
            ChoiceRow {
                objectName: "themeRow"
                // The system look takes its colours from the platform.
                visible: !theme.system
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Theme")
                options: prefs.themes
                value: prefs.theme
                onPicked: v => prefs.setTheme(v)
            }
            SwitchRow {
                objectName: "followPhoneLookSwitch"
                // only where the phone has a theme to follow (fajita-look)
                visible: prefs.phoneLookAvailable
                Layout.fillWidth: true
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                text: qsTr("Follow the phone's theme")
                checked: prefs.followPhoneLook
                onToggled: prefs.setFollowPhoneLook(checked)
            }
            ChoiceRow {
                objectName: "themeModeRow"
                visible: prefs.themeHasModes && !theme.system
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Appearance")
                options: prefs.themeModes
                value: prefs.themeMode
                onPicked: v => prefs.setThemeMode(v)
            }
            // Accent: the desktop's swatches (built-in theme only — a preset
            // family brings its own accent).
            // Each swatch is a 44 px target around a 32 px mark (square
            // under the terminal look); on a narrow phone the row of them
            // drops under its label.
            GridLayout {
                id: accentRow
                objectName: "accentRow"
                visible: prefs.theme === "jellytoast" && !theme.system
                Layout.fillWidth: true
                Layout.leftMargin: page.edge; Layout.rightMargin: page.edge
                Layout.topMargin: 6; Layout.bottomMargin: 6
                readonly property bool stacked: col.width - 48 < accentLabel.implicitWidth + 12 + accentSwatches.implicitWidth
                columns: stacked ? 1 : 2
                rowSpacing: 0
                Label {
                    id: accentLabel
                    Layout.fillWidth: true
                    text: qsTr("Accent")
                    color: theme.text
                    font.pixelSize: theme.px(16)
                }
                Row {
                    id: accentSwatches
                    Layout.leftMargin: accentRow.stacked ? -6 : 0
                    Repeater {
                        model: prefs.accentPresets
                        AbstractButton {
                            id: swatch
                            required property var modelData
                            objectName: "accent_" + modelData.label
                            readonly property bool current: prefs.accent === modelData.value.toLowerCase()
                            width: 44; height: 44
                            focusPolicy: Qt.NoFocus
                            Accessible.name: modelData.label
                            background: Item {
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: 32; height: 32
                                    radius: theme.phone ? theme.radiusControl : theme.terminal ? 0 : width / 2
                                    color: "transparent"
                                    border.width: swatch.current ? (theme.terminal ? 1 : 2) : 0
                                    border.color: theme.text
                                    Rectangle {
                                        anchors.centerIn: parent
                                        width: parent.width - 8; height: width
                                        radius: theme.phone ? Math.max(0, theme.radiusControl - 4) : theme.terminal ? 0 : width / 2
                                        color: swatch.modelData.value
                                    }
                                }
                            }
                            onClicked: prefs.setAccent(modelData.value)
                        }
                    }
                }
            }
            SwitchRow {
                objectName: "frostedSwitch"
                Layout.fillWidth: true
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                text: qsTr("Frosted glass")
                checked: prefs.frosted
                // Blur needs a GPU renderer; without one the panes are solid
                // whatever this says (the line below explains).
                enabled: GraphicsInfo.api !== GraphicsInfo.Software
                onToggled: prefs.setFrosted(checked)
            }
            Label {
                objectName: "frostNeedsGpu"
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge
                visible: GraphicsInfo.api === GraphicsInfo.Software
                wrapMode: Text.WordWrap
                text: qsTr("Frosted glass needs a GPU. This device is drawing without one, so panes are solid.")
                color: theme.textDim
                font.pixelSize: theme.px(12)
            }

            Heading { name: qsTr("PLAYBACK") }
            ChoiceRow {
                objectName: "qualityRow"
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Streaming quality")
                options: prefs.qualities
                value: prefs.quality
                onPicked: v => prefs.setQuality(v)
            }
            ChoiceRow {
                objectName: "downloadQualityRow"
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Download quality")
                options: prefs.qualities
                value: prefs.downloadQuality
                onPicked: v => prefs.setDownloadQuality(v)
            }
            ChoiceRow {
                objectName: "normalizationRow"
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Normalization")
                options: prefs.normalizations
                value: prefs.normalization
                onPicked: v => prefs.setNormalization(v)
            }
            SwitchRow {
                objectName: "mediaKeysSwitch"
                Layout.fillWidth: true
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                text: qsTr("Lock screen & media controls")
                checked: prefs.mediaKeys
                onToggled: prefs.setMediaKeys(checked)
            }
            Label {
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge
                text: qsTr("Takes effect next time jellytoast starts.")
                wrapMode: Text.WordWrap
                color: theme.textDim
                font.pixelSize: theme.px(12)
            }

            Heading { name: qsTr("SOUND") }
            Label {
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge
                visible: prefs.bitPerfect
                wrapMode: Text.WordWrap
                text: qsTr("Bit-perfect playback is on, so the equalizer and crossfade are off.")
                color: theme.textDim
                font.pixelSize: theme.px(12)
            }
            SwitchRow {
                objectName: "eqSwitch"
                Layout.fillWidth: true
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                enabled: !prefs.bitPerfect
                text: qsTr("Equalizer")
                checked: prefs.eqEnabled
                onToggled: prefs.setEqEnabled(checked)
            }
            ChoiceRow {
                objectName: "eqPresetRow"
                visible: prefs.eqEnabled
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Preset")
                options: prefs.eqPresets.map(n => ({ label: n === "Custom" ? qsTr("Custom") : n, value: n }))
                value: prefs.eqPreset
                onPicked: v => prefs.setEqPreset(v)
            }
            // Ten bands, ±12 dB. Release a slider to apply it.
            // Each band is at least 44 px wide to the finger: ten across
            // where they fit, otherwise two rows of five.
            Grid {
                id: eqGrid
                objectName: "eqBands"
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 4
                visible: prefs.eqEnabled
                readonly property int bandWidth: 44
                columns: col.width - 16 >= 10 * bandWidth ? 10 : 5
                columnSpacing: columns === 5 ? Math.max(0, Math.min(16, Math.floor((col.width - 48 - 5 * bandWidth) / 4))) : 0
                rowSpacing: 8
                Repeater {
                    model: 10
                    Column {
                        required property int index
                        spacing: 2
                        AppSlider {
                            id: band
                            objectName: "eqBand" + index
                            orientation: Qt.Vertical
                            width: eqGrid.bandWidth
                            height: 150
                            from: -12; to: 12; stepSize: 0.5
                            value: prefs.eqBands[index] || 0
                            focusPolicy: Qt.NoFocus
                            onPressedChanged: if (!pressed) prefs.setEqBand(index, value)
                        }
                        Label {
                            width: eqGrid.bandWidth
                            horizontalAlignment: Text.AlignHCenter
                            text: {
                                var f = prefs.eqFrequencies[index]
                                return f >= 1000 ? (f / 1000) + "k" : String(f)
                            }
                            color: theme.textDim
                            font.pixelSize: theme.px(10)
                        }
                    }
                }
            }
            SwitchRow {
                objectName: "crossfadeSwitch"
                Layout.fillWidth: true
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                enabled: !prefs.bitPerfect
                text: qsTr("Crossfade between songs")
                checked: prefs.crossfade
                onToggled: prefs.setCrossfade(checked)
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: page.edge; Layout.rightMargin: page.edge
                visible: prefs.crossfade
                AppSlider {
                    id: xf
                    objectName: "crossfadeSlider"
                    Layout.fillWidth: true
                    from: 1; to: 10; stepSize: 0.5
                    value: prefs.crossfadeSeconds
                    focusPolicy: Qt.NoFocus
                    onPressedChanged: if (!pressed) prefs.setCrossfadeSeconds(value)
                }
                Label {
                    text: qsTr("%1 s").arg(xf.value.toFixed(1))
                    color: theme.textDim
                    font.pixelSize: theme.px(14)
                    font.features: { "tnum": 1 }
                }
            }
            ChoiceRow {
                objectName: "lyricsSizeRow"
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                label: qsTr("Lyrics size")
                options: prefs.lyricsSizes
                value: prefs.lyricsSize
                onPicked: v => prefs.setLyricsSize(v)
            }

            Heading { name: qsTr("SCROBBLING") }
            // Last.fm
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: page.edge; Layout.rightMargin: theme.phone ? page.edge : 12
                Layout.preferredHeight: theme.phone ? 48 : 52
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Label { Layout.fillWidth: true; text: "Last.fm"; color: theme.text; font.pixelSize: theme.terminal ? theme.px(14) : theme.px(16) }
                    Label {
                        Layout.fillWidth: true
                        visible: text !== ""
                        text: scrobbling.lastfmConnected ? qsTr("Connected as %1").arg(scrobbling.lastfmUser)
                                                         : scrobbling.lastfmStatus
                        color: theme.textDim
                        font.pixelSize: theme.px(12)
                        wrapMode: Text.WordWrap
                    }
                }
                PillButton {
                    objectName: "lastfmButton"
                    bracket: true
                    text: scrobbling.lastfmConnected ? qsTr("Disconnect")
                          : scrobbling.lastfmWaiting ? qsTr("Cancel") : qsTr("Connect")
                    onClicked: scrobbling.lastfmConnected ? scrobbling.disconnectLastfm()
                               : scrobbling.lastfmWaiting ? scrobbling.cancelLastfm() : scrobbling.connectLastfm()
                }
            }
            // ListenBrainz
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: page.edge; Layout.rightMargin: theme.phone ? page.edge : 12
                Layout.preferredHeight: theme.phone ? 48 : 52
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Label { Layout.fillWidth: true; text: "ListenBrainz"; color: theme.text; font.pixelSize: theme.terminal ? theme.px(14) : theme.px(16) }
                    Label {
                        Layout.fillWidth: true
                        visible: text !== ""
                        text: scrobbling.listenbrainzConnected
                              ? qsTr("Connected as %1").arg(scrobbling.listenbrainzUser)
                              : scrobbling.listenbrainzStatus
                        color: theme.textDim
                        font.pixelSize: theme.px(12)
                        wrapMode: Text.WordWrap
                    }
                }
                PillButton {
                    objectName: "listenbrainzDisconnect"
                    visible: scrobbling.listenbrainzConnected
                    text: qsTr("Disconnect")
                    onClicked: scrobbling.disconnectListenbrainz()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: page.edge; Layout.rightMargin: theme.phone ? page.edge : 12
                visible: !scrobbling.listenbrainzConnected
                spacing: 8
                TextField {
                    id: lbToken
                    objectName: "listenbrainzToken"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 44
                    placeholderText: qsTr("User token (listenbrainz.org/settings)")
                    placeholderTextColor: theme.terminal ? theme.textDim : theme.textFaint
                    color: theme.text
                    font.pixelSize: theme.px(14)
                    leftPadding: 12
                    selectionColor: theme.selection
                    selectedTextColor: theme.selectionText
                    echoMode: TextInput.PasswordEchoOnEdit
                    inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
                    // Terminal look: a square outlined field, like desktop's.
                    background: Rectangle {
                        radius: theme.phone ? theme.radiusBar : theme.terminal ? 0 : 10
                        color: theme.phone && theme.layered ? theme.raised : theme.terminal ? "transparent" : theme.surface
                        border.width: theme.phone ? (lbToken.activeFocus ? 1 : theme.outline) : theme.terminal ? 1 : 0
                        border.color: lbToken.activeFocus ? theme.accent : theme.line
                    }
                }
                PillButton {
                    objectName: "listenbrainzConnect"
                    text: qsTr("Connect")
                    bracket: true
                    enabled: lbToken.text.trim() !== ""
                    onClicked: scrobbling.connectListenbrainz(lbToken.text)
                }
            }

            Heading { name: qsTr("OFFLINE") }
            SwitchRow {
                objectName: "offlineModeSwitch"
                Layout.fillWidth: true
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                text: qsTr("Offline mode — only play downloads")
                checked: prefs.offlineMode
                onToggled: prefs.setOfflineMode(checked)
            }
            SwitchRow {
                objectName: "wifiOnlySwitch"
                Layout.fillWidth: true
                Layout.leftMargin: page.side; Layout.rightMargin: page.side
                text: qsTr("Download on Wi-Fi only")
                checked: prefs.wifiOnly
                onToggled: prefs.setWifiOnly(checked)
            }

            Heading { name: qsTr("CASTING") }
            Repeater {
                model: prefs.castTypes
                SwitchRow {
                    required property var modelData
                    objectName: "cast_" + modelData.key
                    Layout.fillWidth: true
                    Layout.leftMargin: page.side; Layout.rightMargin: page.side
                    text: modelData.label
                    checked: modelData.on
                    onToggled: prefs.setCastType(modelData.key, checked)
                }
            }

            Heading { name: qsTr("INTERFACE") }
            Label {
                horizontalAlignment: theme.terminal && !theme.phone ? Text.AlignHCenter : Text.AlignLeft
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge; topPadding: 6
                wrapMode: Text.WordWrap
                text: qsTr("This is the phone interface. You can go back to the classic one any time.")
                color: theme.textDim
                font.pixelSize: theme.px(13)
            }
            ActionRow {
                objectName: theme.phone ? "classicUiButton" : ""
                iconName: "refresh"
                text: qsTr("Use the classic interface")
                onClicked: { prefs.useClassicUi(); toast.show(qsTr("Restart jellytoast to switch")) }
            }
            PillButton {
                visible: !theme.phone
                objectName: theme.phone ? "" : "classicUiButton"
                // Terminal look: centred under the section's title, a step smaller.
                Layout.alignment: theme.terminal ? Qt.AlignHCenter : Qt.AlignLeft
                Layout.leftMargin: theme.terminal ? 0 : 24
                textSize: theme.terminal ? theme.px(13) : 15
                Layout.topMargin: 8
                text: qsTr("Use the classic interface")
                bracket: true
                onClicked: {
                    prefs.useClassicUi()
                    toast.show(qsTr("Restart jellytoast to switch"))
                }
            }
            Label {
                horizontalAlignment: theme.terminal && !theme.phone ? Text.AlignHCenter : Text.AlignLeft
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge; topPadding: 14
                wrapMode: Text.WordWrap
                text: qsTr("Closing the window while music plays keeps it playing in the background. Quit stops it and closes jellytoast fully.")
                color: theme.textDim
                font.pixelSize: theme.px(13)
            }
            ActionRow {
                objectName: theme.phone ? "quitButton" : ""
                iconName: "win_close"
                text: qsTr("Quit jellytoast")
                onClicked: prefs.quitApp()
            }
            PillButton {
                visible: !theme.phone
                objectName: theme.phone ? "" : "quitButton"
                // Terminal look: centred under the section's title, a step smaller.
                Layout.alignment: theme.terminal ? Qt.AlignHCenter : Qt.AlignLeft
                Layout.leftMargin: theme.terminal ? 0 : 24
                textSize: theme.terminal ? theme.px(13) : 15
                Layout.topMargin: 8
                text: qsTr("Quit jellytoast")
                bracket: true
                onClicked: prefs.quitApp()
            }

            Heading { name: qsTr("ABOUT") }
            Label {
                Layout.fillWidth: true
                leftPadding: page.edge; rightPadding: page.edge; topPadding: 8
                text: "jellytoast " + prefs.version()
                wrapMode: Text.Wrap
                color: theme.textDim
                font.pixelSize: theme.px(14)
            }
        }
    }

    AppDialog {
        id: confirm
        objectName: "signOutDialog"
        title: qsTr("Sign out?")
        verb: qsTr("Sign out")
        destructive: true
        standardButtons: Dialog.Cancel | Dialog.Ok
        Label {
            width: confirm.availableWidth
            wrapMode: Text.WordWrap
            color: theme.phone ? theme.textDim : theme.text
            // Only while open: wrapping this in a dialog that isn't laid
            // out yet was a binding loop on its height at start.
            text: confirm.visible ? qsTr("Playback stops, the queue is cleared and pending downloads are cancelled.") : ""
        }
        onAccepted: session.signOut()
    }
}
