import QtQuick

Slab {
    id: root
    property string text: ""
    property bool filled: false
    property int fontSize: 16
    readonly property bool lit: filled || area.containsMouse || activeFocus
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
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: root.clicked() }
}
