import QtQuick

// The login screen in the look of Vapor. It only shows things and reports what was typed.
Item {
    id: root
    property url picture
    property string time: ""
    property string date: ""
    property string user: ""
    property string message: ""
    property bool busy: false
    property bool form: true            // other screens only show the clock
    property var buttons: []            // [{ text, act }]
    property bool typing: false         // show the on-screen keyboard
    readonly property color ice: "#e6f7ff"
    readonly property color mist: "#9cc3d6"
    readonly property color ember: "#8ff5d0"
    readonly property real edge: Math.round(width * 0.36)
    signal submitted(string password)

    function clear() { input.text = ""; input.forceActiveFocus(); }

    component Words: Label {
        color: root.ice
        font.family: "M PLUS 1 Code"
    }

    Rectangle { anchors.fill: parent; color: "#01050a" }
    Image { anchors.fill: parent; source: root.picture; fillMode: Image.PreserveAspectCrop }

    Column {
        x: root.edge
        y: root.typing ? Math.max(12, pad.y - 16 - height) : Math.round((root.height - height) / 2)
        width: root.width - root.edge - 32
        spacing: 8
        Words { text: root.time; font.pixelSize: 96; font.weight: Font.Thin; visible: !root.typing || root.height > 700 }
        Words { text: root.date; color: root.mist }
        Item { width: 1; height: root.typing ? 0 : 32 }
        Words { text: root.user; font.pixelSize: 24; font.weight: Font.Light; visible: root.form }
        Item {
            width: Math.min(420, parent.width); height: 44; visible: root.form
            TextInput {
                id: input
                anchors.fill: parent
                verticalAlignment: TextInput.AlignVCenter
                clip: true
                focus: true
                enabled: !root.busy
                echoMode: TextInput.Password
                color: root.ice
                selectionColor: "#6cd3ff"
                font.family: "M PLUS 1 Code"
                font.pixelSize: 22
                Accessible.name: "Password"
                onAccepted: root.submitted(text)
                TapHandler { acceptedDevices: PointerDevice.TouchScreen; onTapped: root.typing = true }
            }
            Words { anchors.fill: parent; text: "Password"; font.pixelSize: 22; color: root.mist; visible: !input.text }
        }
        Words {
            width: parent.width; visible: root.form; wrapMode: Text.WordWrap; font.pixelSize: 14
            text: root.busy ? "Checking\u2026" : root.message || "Enter signs in"
            color: root.message && !root.busy ? "#ffb596" : root.mist
        }
    }

    Row {
        x: root.edge - 12; y: root.height - 76; spacing: 8
        visible: root.form && !root.typing
        Repeater {
            // A count, so that a new label does not rebuild the buttons and lose the keyboard focus.
            model: root.buttons.length + 1
            Words {
                id: button
                required property int index
                readonly property var entry: root.buttons[index] ?? { text: "Keyboard", act: () => root.typing = true }
                function press() { entry.act(); }
                leftPadding: 12; rightPadding: 12; height: 48
                text: entry.text
                color: activeFocus || hover.hovered || area.pressed ? root.ember : root.mist
                activeFocusOnTab: true
                Keys.onReturnPressed: press()
                Keys.onEnterPressed: press()
                Keys.onSpacePressed: press()
                Keys.onEscapePressed: input.forceActiveFocus()
                Accessible.role: Accessible.Button
                Accessible.name: text
                HoverHandler { id: hover; acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad | PointerDevice.Stylus }
                MouseArea { id: area; anchors.fill: parent; onClicked: { button.press(); input.forceActiveFocus(); } }
            }
        }
    }

    TouchKeys {
        id: pad
        x: 32; y: root.height - height - 20; width: root.width - 64
        visible: root.form && root.typing
        family: "M PLUS 1 Code"; accent: root.ember; letter: root.ice; cut: 0
        keyFill: "#cc01050a"; keyLine: "#2a5469"; otherLine: "#2a5469"
        onTyped: text => { if (!root.busy) input.insert(input.cursorPosition, text); }
        onErased: if (input.cursorPosition > 0) input.remove(input.cursorPosition - 1, input.cursorPosition)
        onEntered: if (!root.busy) root.submitted(input.text)
        onHidden: root.typing = false
    }
}
