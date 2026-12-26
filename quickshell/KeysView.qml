import QtQuick

// The row of buttons along the bottom edge.
Row {
    id: root
    signal picked(string action)
    readonly property var binds: [
        ["Mod+←", "Left", "focus-column-left"], ["Mod+→", "Right", "focus-column-right"],
        ["Mod+R", "Width", "switch-preset-column-width"], ["Mod+F", "Fill", "maximize-column"],
        ["Mod+O", "Overview", "toggle-overview"], ["Mod+D", "Apps", "apps"], ["Mod+Q", "Close", "close-window"]
    ]
    height: 48
    spacing: 8
    Repeater {
        model: root.binds
        SlabButton {
            required property var modelData
            required property int index
            width: (root.width - 48) / 7; height: 48
            flip: index % 2 === 0
            fontSize: 15
            text: modelData[0] + " " + modelData[1]
            activeFocusOnTab: false
            onClicked: root.picked(modelData[2])
        }
    }
}
