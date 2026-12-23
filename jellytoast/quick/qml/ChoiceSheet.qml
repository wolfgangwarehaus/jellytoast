// One of a few values, on the phone: a sheet with the setting's name and a row
// for each, the current one in the accent. show(name, options, value, picked):
// options are { label, value }, picked gets the value tapped.
import QtQuick

Sheet {
    id: sheet
    property string heading
    property var options: []
    property var current
    property var picked: null

    function show(name, opts, value, fn) {
        heading = name
        options = opts
        current = value
        picked = fn
        open()
    }

    SheetHeading { text: sheet.heading }
    Repeater {
        model: sheet.options
        SheetRow {
            required property var modelData
            objectName: "choice_" + modelData.value
            iconName: modelData.value === sheet.current ? "check" : ""
            text: modelData.label
            own: modelData.own !== false
            tint: modelData.value === sheet.current ? theme.accent : theme.text
            onClicked: {
                sheet.close()
                if (sheet.picked)
                    sheet.picked(modelData.value)
            }
        }
    }
}
