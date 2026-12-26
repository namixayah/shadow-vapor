import QtQuick

Slab {
    id: root
    property string text: ""
    property bool filled: false
    property int fontSize: 16
    readonly property bool lit: filled || hover.hovered || area.pressed || activeFocus
    signal clicked

    cut: 16
    line: lit ? "#F4B9CB" : "#ffffff"
    fill: lit ? "#F4B9CB" : "transparent"
    activeFocusOnTab: true
    Keys.onReturnPressed: clicked()
    Keys.onSpacePressed: clicked()
    Accessible.role: Accessible.Button
    Accessible.name: text

    Label {
        anchors.fill: parent
        anchors.margins: 8
        horizontalAlignment: Text.AlignHCenter
        text: root.text
        font.pixelSize: root.fontSize
        color: root.lit ? "#120C10" : "#ffffff"
    }
    // A finger lights the button only while it is down.
    HoverHandler { id: hover; acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad | PointerDevice.Stylus }
    MouseArea { id: area; anchors.fill: parent; onClicked: root.clicked() }
}
