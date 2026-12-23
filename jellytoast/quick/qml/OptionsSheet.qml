// The ⋮ sheet, as a short settings-style list: each row shows its current
// value; Library and Sort by expand in place (one at a time) to pick, View
// is a two-icon toggle, then Shuffle all / Settings.
// Terminal look: one box cut into cells, View as `[grd] lst` (the
// brackets mark the one that's on), sort direction as `asc` / `desc`.
import QtQuick
import QtQuick.Controls

Sheet {
    id: sheet
    objectName: "optionsSheet"
    property var lib: null  // the page's LibraryModel (null when not a library page)
    readonly property bool albumGrid: lib !== null && lib.sortable
    readonly property bool artists: lib !== null && lib.kind === "artist"
    // Which grid / list setting the View toggle drives.
    readonly property bool listView: artists ? prefs.artistViewMode === "list" : prefs.viewMode === "list"
    property bool viewFixed: false  // the page shows as a list whatever is picked here
    readonly property bool viewRow: (albumGrid || artists) && !viewFixed
    function setView(mode) { artists ? prefs.setArtistViewMode(mode) : prefs.setViewMode(mode) }
    property string expanded: ""  // "" | "libraries" | "sort"
    signal openSettings()

    // An artist's own page sorts its albums by name or year; the library
    // grids have the full set.
    readonly property bool artistPage: lib !== null && lib.kind === "artistAlbums"
    readonly property var sorts: artistPage ? [
        { key: "SortName", label: qsTr("Name") },
        { key: "PremiereDate", label: qsTr("Release year") }
    ] : [
        { key: "SortName", label: qsTr("Name") },
        { key: "AlbumArtist,SortName", label: qsTr("Album artist") },
        { key: "PremiereDate,SortName", label: qsTr("Release date") },
        { key: "DateCreated,SortName", label: qsTr("Date added") },
        { key: "DatePlayed,SortName", label: qsTr("Recently played") }
    ]

    // The page's title — names the scoped shuffle ("Shuffle Indie").
    property string pageTitle: ""
    // Shuffle follows the page: a genre or artist page shuffles just that
    // (it used to always shuffle the whole library, august 2026-10-27).
    readonly property string shuffleKind: lib === null ? ""
        : lib.kind === "genreAlbums" ? "genre" : lib.kind === "artistAlbums" ? "artist" : ""

    function show(model, title) {
        lib = model
        pageTitle = title || ""
        expanded = ""
        open()
    }
    function toggle(section) { expanded = expanded === section ? "" : section }

    function libraryValue() {
        if (libraries.allSelected)
            return theme.phone ? qsTr("all") : qsTr("All")
        var on = libraries.items.filter(l => l.checked).map(l => l.name)
        return on.length <= 2 ? on.join(", ") : qsTr("%1 libraries").arg(on.length)
    }
    function sortValue() {
        if (!albumGrid)
            return ""
        var s = sorts.find(o => o.key === lib.sortBy)
        return s ? s.label : qsTr("Name")
    }

    // A row: label on the left, current value + chevron on the right.
    component ValueRow: ItemDelegate {
        id: vrow
        property string label
        property string value
        property bool open: false
        width: parent ? parent.width : 300
        height: visible ? (theme.phone ? theme.pitch : 52) : 0
        focusPolicy: Qt.NoFocus
        hoverEnabled: false
        leftPadding: theme.phone ? 0 : 4
        rightPadding: theme.phone ? 0 : 4
        // The cell's divider; an open row's choices close the cell instead.
        property bool divided: !open
        SheetLine { anchors.bottom: parent.bottom; visible: theme.terminal && vrow.divided }
        background: Rectangle { radius: theme.radius; color: theme.phone ? theme.raised : theme.text; opacity: vrow.pressed ? (theme.phone ? 1 : 0.08) : 0 }
        contentItem: Item {
            Label {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: vrow.label
                color: theme.text
                font.pixelSize: theme.terminal ? theme.sizeBody : theme.px(16)
                font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
            }
            Row {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    text: vrow.value
                    color: theme.textDim
                    font.pixelSize: theme.terminal ? theme.sizeBody : theme.px(15)
                    elide: Text.ElideRight
                    width: Math.min(implicitWidth, vrow.width * 0.5)
                }
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !theme.phone || vrow.open
                    name: theme.phone ? "expand" : "chevron_down"
                    size: 18
                    tint: theme.textDim
                    // Glyphs don't turn over: the look keeps its `v`.
                    rotation: vrow.open && !theme.terminal ? 180 : 0
                    Behavior on rotation { NumberAnimation { duration: 150 } }
                }
            }
        }
    }

    // A choice inside an expanded row: indented, check on the right.
    component ChoiceRow: ItemDelegate {
        id: crow
        property bool selected: false
        property bool own: true
        width: parent ? parent.width : 300
        height: theme.phone ? theme.pitch : 46
        focusPolicy: Qt.NoFocus
        hoverEnabled: false
        leftPadding: theme.phone ? 16 : 20
        rightPadding: theme.phone ? 3 : 8
        background: Rectangle { radius: theme.radius; color: theme.phone ? theme.raised : theme.text; opacity: crow.pressed ? (theme.phone ? 1 : 0.08) : 0 }
        contentItem: Item {
            Label {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: crow.text
                // Sort names are the app's words; library names aren't.
                font.capitalization: theme.terminal && crow.own ? Font.AllLowercase : Font.MixedCase
                color: crow.selected ? theme.accent : theme.text
                font.pixelSize: theme.terminal ? theme.sizeBody : theme.px(15)
                font.weight: crow.selected && !theme.terminal ? Font.DemiBold : Font.Normal
            }
            Icon {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                visible: crow.selected
                name: "check"
                size: 18
                tint: theme.accent
            }
        }
    }

    // ── Library ──
    ValueRow {
        objectName: "libraryRow"
        visible: libraries.multiple
        label: qsTr("Library")
        value: sheet.libraryValue()
        open: sheet.expanded === "libraries"
        onClicked: sheet.toggle("libraries")
    }
    Column {
        width: parent.width
        visible: libraries.multiple && sheet.expanded === "libraries"
        bottomPadding: theme.terminal ? 4 : 0
        ChoiceRow {
            objectName: "libAll"
            text: qsTr("All libraries")
            selected: libraries.allSelected
            onClicked: libraries.selectAll()
        }
        Repeater {
            model: libraries.items
            ChoiceRow {
                required property var modelData
                text: modelData.name
                own: false
                selected: !libraries.allSelected && modelData.checked
                onClicked: libraries.toggle(modelData.id)
            }
        }
    }

    SheetLine { visible: theme.terminal && libraries.multiple && sheet.expanded === "libraries" }

    // ── Sort by (+ direction) ──
    Item {
        width: parent.width
        height: sheet.albumGrid ? (theme.phone ? theme.pitch : 52) : 0
        visible: sheet.albumGrid
        ValueRow {
            objectName: "sortRow"
            anchors.left: parent.left
            anchors.right: theme.terminal ? parent.right : dirButton.left
            anchors.rightMargin: theme.terminal ? 64 : 0
            label: qsTr("Sort by")
            value: theme.terminal ? sheet.sortValue().toLowerCase() : sheet.sortValue()
            open: sheet.expanded === "sort"
            divided: false
            onClicked: sheet.toggle("sort")
        }
        SheetLine { anchors.bottom: parent.bottom; visible: theme.terminal && sheet.expanded !== "sort" }
        IconButton {
            id: dirButton
            objectName: "sortDirection"
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            visible: !theme.terminal
            iconName: "sort"
            tint: theme.accent
            // Flip the glyph for descending — A↓Z vs Z↓A at a glance.
            rotation: sheet.albumGrid && sheet.lib.sortDescending ? 180 : 0
            Behavior on rotation { NumberAnimation { duration: 150 } }
            onClicked: sheet.lib.setSort(sheet.lib.sortBy, !sheet.lib.sortDescending)
        }
        // Terminal look: the direction in words (a glyph can't turn over).
        AbstractButton {
            objectName: theme.terminal ? "sortDirection" : "sortDirectionText"
            visible: theme.terminal
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: theme.terminal ? Math.max(48, dirLabel.implicitWidth + 16) : 0
            height: parent.height
            focusPolicy: Qt.NoFocus
            hoverEnabled: false
            onClicked: sheet.lib.setSort(sheet.lib.sortBy, !sheet.lib.sortDescending)
            contentItem: Label {
                id: dirLabel
                text: sheet.albumGrid && sheet.lib.sortDescending ? "desc" : "asc"
                color: theme.accent
                font.pixelSize: theme.sizeBody
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
            }
            background: null
        }
    }
    Column {
        width: parent.width
        visible: sheet.albumGrid && sheet.expanded === "sort"
        bottomPadding: theme.terminal ? 4 : 0
        Repeater {
            model: sheet.sorts
            ChoiceRow {
                required property var modelData
                text: modelData.label
                selected: sheet.albumGrid && sheet.lib.sortBy === modelData.key
                onClicked: {
                    sheet.lib.setSort(modelData.key, sheet.lib.sortDescending)
                    sheet.expanded = ""
                }
            }
        }
    }

    SheetLine { visible: theme.terminal && sheet.albumGrid && sheet.expanded === "sort" }

    // ── View: grid / list ──
    Item {
        width: parent.width
        height: sheet.viewRow ? (theme.phone ? theme.pitch : 52) : 0
        visible: sheet.viewRow
        SheetLine { anchors.bottom: parent.bottom }
        Label {
            anchors.left: parent.left
            anchors.leftMargin: theme.phone ? 0 : 4
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("View")
            color: theme.text
            font.pixelSize: theme.terminal ? theme.sizeBody : theme.px(16)
            font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
        }
        // Terminal look: `[grd] lst` — the brackets sit on the one that's
        // on (the other keeps spaces in their place, so nothing shifts).
        Row {
            visible: theme.terminal
            anchors.right: parent.right
            anchors.rightMargin: theme.phone ? -10 : 0  // the glyph, not its cell, at the edge
            anchors.verticalCenter: parent.verticalCenter
            // the phone: both glyphs, the one that's on in the accent
            Repeater {
                model: theme.phone ? [{ mode: "grid", icon: "grid" }, { mode: "list", icon: "list" }] : []
                GlyphKey {
                    required property var modelData
                    objectName: "view_" + modelData.mode
                    height: theme.pitch
                    iconName: modelData.icon
                    text: modelData.mode === "grid" ? qsTr("Grid") : qsTr("List")
                    tint: theme.textDim
                    current: sheet.listView === (modelData.mode === "list")
                    onClicked: sheet.setView(modelData.mode)
                }
            }
            Repeater {
                model: theme.phone ? [] : [{ mode: "grid", icon: "grid" }, { mode: "list", icon: "list" }]
                AbstractButton {
                    id: tseg
                    required property var modelData
                    objectName: theme.terminal ? "view_" + modelData.mode : ""
                    readonly property bool on: sheet.listView === (modelData.mode === "list")
                    readonly property string word: theme.glyphs[modelData.icon] || modelData.mode
                    width: Math.max(48, tsegLabel.implicitWidth + 8)
                    height: 48
                    focusPolicy: Qt.NoFocus
                    hoverEnabled: false
                    onClicked: sheet.setView(modelData.mode)
                    background: null
                    contentItem: Label {
                        id: tsegLabel
                        text: tseg.on ? "[" + tseg.word + "]" : " " + tseg.word + " "
                        color: tseg.on ? theme.accent : theme.textDim
                        font.pixelSize: theme.sizeBody
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }
        }
        Rectangle {  // a two-icon segmented toggle
            visible: !theme.terminal
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: 92
            height: 38
            radius: 19
            color: "transparent"
            border.width: theme.border
            border.color: theme.textFaint
            Row {
                anchors.centerIn: parent
                Repeater {
                    model: [{ mode: "grid", icon: "grid" }, { mode: "list", icon: "list" }]
                    AbstractButton {
                        id: seg
                        required property var modelData
                        objectName: theme.terminal ? "" : "view_" + modelData.mode
                        readonly property bool on: sheet.listView === (modelData.mode === "list")
                        width: 44
                        height: 34
                        focusPolicy: Qt.NoFocus
                        hoverEnabled: false
                        onClicked: sheet.setView(modelData.mode)
                        background: Rectangle { radius: 17; color: seg.on ? theme.accent : "transparent" }
                        contentItem: Item {
                            Icon {
                                anchors.centerIn: parent
                                name: seg.modelData.icon
                                size: 18
                                tint: seg.on ? theme.onAccent : theme.textDim
                            }
                        }
                    }
                }
            }
        }
    }

    Item { width: 1; height: 4; visible: !theme.terminal }
    Rectangle { width: parent.width; height: 1; color: theme.textFaint; opacity: 0.4; visible: !theme.terminal }

    SheetRow {
        objectName: "shuffleAllRow"
        iconName: "shuffle"
        text: sheet.shuffleKind !== "" && sheet.pageTitle !== ""
              ? qsTr("Shuffle %1").arg(sheet.pageTitle) : qsTr("Shuffle all")
        onClicked: {
            if (sheet.shuffleKind !== "")
                actions.run(sheet.shuffleKind, sheet.lib.parentId, sheet.pageTitle, "shuffle")
            else
                actions.shuffleLibrary()
            sheet.close()
        }
    }
    SheetRow {
        objectName: "settingsItem"
        iconName: "settings"
        text: qsTr("Settings")
        onClicked: { sheet.close(); sheet.openSettings() }
    }
}
