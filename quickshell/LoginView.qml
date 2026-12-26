import QtQuick

// The login and lock screens. It only shows things and reports what was typed.
Item {
    id: root
    property url wallpaper
    property string time: ""
    property string date: ""
    property string user: ""
    property string message: ""
    property bool busy: false
    property bool form: true            // other screens only show the clock
    property string action: "Log in"
    property var buttons: []            // [{ text, act }]
    signal submitted(string password)
    signal userClicked

    function clear() { input.text = ""; input.forceActiveFocus(); }

    Rectangle { anchors.fill: parent; color: "#0A0709" }
    Image { anchors.fill: parent; source: root.wallpaper; fillMode: Image.PreserveAspectCrop; sourceSize.width: 3840 }
    Glyph { x: 32; y: 28; width: 197; height: 80; text: "S"; color: "#F4B9CB" }

    Column {
        x: 32
        y: Math.max(140, root.height * 0.19)
        width: 520
        Label { x: -10; text: root.time; font.pixelSize: 168; font.letterSpacing: -10; height: 150 }
        Item { width: 1; height: 20 }
        Label { text: root.date; font.pixelSize: 20 }
        Item { width: 1; height: 64 }
        Label {
            text: "Password for " + root.user; font.pixelSize: 20; visible: root.form
            MouseArea { anchors.fill: parent; onClicked: root.userClicked() }
        }
        Item { width: 1; height: 12 }
        Slab {
            width: 520; height: 72; visible: root.form
            TextInput {
                id: input
                x: 28; width: 300; height: 72
                verticalAlignment: TextInput.AlignVCenter
                clip: true
                focus: true
                enabled: !root.busy
                echoMode: TextInput.Password
                passwordCharacter: "*"
                color: "#ffffff"
                font.family: "Kagezakura Mono"
                font.pixelSize: 20
                Accessible.name: "Password"
                onAccepted: root.submitted(text)
            }
            Canvas {
                id: go
                readonly property bool lit: goArea.containsMouse
                x: 330; width: 190; height: 72
                onLitChanged: requestPaint()
                onPaint: {
                    const c = getContext("2d"), w = width - 1, h = height - 1;
                    c.reset();
                    c.fillStyle = lit ? "#ffffff" : "#F4B9CB";
                    c.beginPath();
                    c.moveTo(41.5, 1); c.lineTo(w, 1); c.lineTo(w, h - 22); c.lineTo(w - 12.7, h); c.lineTo(0, h);
                    c.closePath(); c.fill();
                }
                Label { x: 41; width: parent.width - 41; height: 72; horizontalAlignment: Text.AlignHCenter; text: root.busy ? "Wait" : root.action; font.pixelSize: 20; color: "#120C10" }
                MouseArea { id: goArea; anchors.fill: parent; hoverEnabled: true; enabled: !root.busy; onClicked: root.submitted(input.text) }
            }
        }
        Item { width: 1; height: 14 }
        Label { width: 520; text: root.message; visible: root.form; wrapMode: Text.WordWrap }
    }

    Row {
        x: 32; y: root.height - 68; spacing: 8
        visible: root.form
        Repeater {
            model: root.buttons
            SlabButton {
                required property var modelData
                required property int index
                width: 256; height: 48; flip: index % 2 === 0
                text: modelData.text
                onClicked: modelData.act()
            }
        }
    }
}
