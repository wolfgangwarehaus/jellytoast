// The kit gallery (JT_GALLERY=1): every part with sample data, in the live
// theme — what the rig screenshots per preset during the redesign.
import QtQuick
import QtQuick.Controls

ApplicationWindow {
    id: win
    objectName: "gallery"
    width: 402
    height: 874
    visible: true
    title: "jellytoast · kit"
    color: theme.background

    Flickable {
        anchors.fill: parent
        contentHeight: col.implicitHeight + 32
        clip: true
        Column {
            id: col
            x: 12
            y: 16
            width: parent.width - 24
            spacing: 22

            PromptBar {
                width: parent.width
                path: "albums"
                IconButton { iconName: "cast"; iconSize: 18; implicitWidth: 40; implicitHeight: 40; tint: theme.textDim }
                IconButton { iconName: "more_vert"; iconSize: 18; implicitWidth: 40; implicitHeight: 40; tint: theme.textDim }
            }

            Panel {
                width: parent.width
                height: 118
                title: qsTr("buttons")
                Row {
                    spacing: 8
                    SquareButton { text: qsTr("play"); iconName: "play"; filled: true }
                    SquareButton { text: qsTr("shuffle"); iconName: "shuffle" }
                    SquareButton { text: qsTr("more"); ghost: true }
                    SquareButton { iconName: "download" }
                }
            }

            Panel {
                width: parent.width
                height: 150
                title: qsTr("meters")
                Column {
                    width: parent.width
                    spacing: 12
                    BlockMeter { objectName: "galleryMeter"; width: parent.width; value: 0.5; segments: 36; height: 12; interactive: true }
                    BlockMeter { width: parent.width; value: 0.64; segments: 20; height: 8; fill: theme.second }
                    Row {
                        width: parent.width
                        Label { text: "2:56"; color: theme.textDim; font.pixelSize: theme.sizeCaption }
                        Label { width: parent.width - 80; horizontalAlignment: Text.AlignHCenter; text: "──── 50% ────"; color: theme.textFaint; font.pixelSize: theme.sizeCaption }
                        Label { text: "5:54"; color: theme.textDim; font.pixelSize: theme.sizeCaption }
                    }
                }
            }

            Panel {
                width: parent.width
                height: 96
                title: qsTr("transport")
                TransportRow { width: parent.width; playing: true }
            }

            StatusStrip {
                width: parent.width
                mode: "NOR"
                playback: "PLAY"
                crumb: "albums"
                readout: "piserver · 12 ms"
            }

            Panel {
                width: parent.width
                height: 150
                title: qsTr("now playing")
                Row {
                    spacing: 12
                    Rectangle { width: 96; height: 96; color: theme.line; radius: theme.radius > 0 ? 6 : 0 }
                    FetchBlock {
                        width: 220
                        rows: [
                            { k: "artist", v: "B.L. Underwood" },
                            { k: "album", v: "Geo-Sync Deluxe" },
                            { k: "year", v: "2012" },
                            { k: "codec", v: "flac · 44.1k" },
                            { k: "out", v: "phone" }
                        ]
                    }
                }
            }

            Panel {
                width: parent.width
                height: 96
                title: qsTr("cava")
                Cava {
                    width: parent.width
                    height: 48
                    levels: [0.1, 0.25, 0.4, 0.6, 0.5, 0.75, 1.0, 0.85, 0.45, 0.65, 0.9, 0.55, 0.3, 0.2, 0.4, 0.7, 0.35, 0.2, 0.3, 0.5, 0.45, 0.15, 0.25, 0.6, 0.8, 0.5, 0.3, 0.15]
                }
            }

            Panel {
                width: parent.width
                height: 230
                title: qsTr("type")
                Column {
                    spacing: 4
                    Label { text: "Voyager"; color: theme.text; font.pixelSize: theme.sizeDisplay; font.weight: Font.DemiBold }
                    Label { text: "Geo-Sync Deluxe"; color: theme.text; font.pixelSize: theme.sizeTitle; font.weight: Font.DemiBold }
                    Label { text: qsTr("Recently added"); color: theme.text; font.pixelSize: theme.sizeHeading; font.weight: Font.Medium }
                    Label { text: "B.L. Underwood · 9 songs · 58:12"; color: theme.text; font.pixelSize: theme.sizeBody }
                    Label { text: "flac · 44.1k · 16bit"; color: theme.textDim; font.pixelSize: theme.sizeCaption }
                    Label { text: "NOW PLAYING · 6/9"; color: theme.textDim; font.pixelSize: theme.sizeLabel; font.letterSpacing: 1 }
                }
            }

            Panel {
                width: parent.width
                height: 76
                title: qsTr("colour roles")
                Row {
                    spacing: 6
                    Repeater {
                        model: [theme.background, theme.panel, theme.line, theme.textDim, theme.text, theme.accent, theme.second]
                        Rectangle { required property color modelData; width: 36; height: 28; color: modelData; border.width: theme.border; border.color: theme.line }
                    }
                }
            }
        }
    }
}
