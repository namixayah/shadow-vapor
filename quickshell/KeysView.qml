import QtQuick

// The row of buttons along the bottom edge.
Row {
    id: root
    signal picked(string action)
    property bool typing: false        // the on-screen keyboard is open
    property bool touch: true          // the touchscreen is on
    readonly property var binds: [
        ["Mod+←", "Left", "focus-column-left"], ["Mod+→", "Right", "focus-column-right"],
        ["Mod+R", "Width", "switch-preset-column-width"], ["Mod+F", "Fill", "maximize-column"],
        ["Mod+O", "Overview", "toggle-overview"], ["Mod+D", "Apps", "apps"], ["Mod+Q", "Close", "close-window"],
        ["", "Keyboard", "keyboard"], ["", "Touch", "touch"]
    ]
    height: 48
    spacing: 8
    Repeater {
        model: root.binds
        SlabButton {
            required property var modelData
            required property int index
            width: (root.width - 64) / 9; height: 48
            flip: index % 2 === 0
            fontSize: 13
            filled: modelData[2] === "keyboard" && root.typing
            text: modelData[2] === "touch" ? (root.touch ? "Touch: on" : "Touch: off") : (modelData[0] + " " + modelData[1]).trim()
            activeFocusOnTab: false
            onClicked: root.picked(modelData[2])
        }
    }
}
