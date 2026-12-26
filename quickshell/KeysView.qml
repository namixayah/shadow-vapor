import QtQuick

// The buttons in the bottom right corner. Keyboard only shows while touch is on.
Row {
    id: root
    signal picked(string action)
    property bool typing: false        // the on-screen keyboard is open
    property bool touch: true          // the touchscreen is on
    height: 48
    spacing: 8

    component Button: SlabButton { width: 152; height: 48; fontSize: 15; activeFocusOnTab: false }

    Button { visible: root.touch; text: "Keyboard"; filled: root.typing; flip: true; onClicked: root.picked("keyboard") }
    Button { text: root.touch ? "Touch: on" : "Touch: off"; onClicked: root.picked("touch") }
    Button { text: "Apps"; flip: true; onClicked: root.picked("apps") }
}
