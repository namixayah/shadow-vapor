import QtQuick

// The top bar: a thin line of 23 pixels. The whole strip from the screen's edge
// to a little below the line reacts to fingers, so it is still easy to hit.
Item {
    id: root
    property var workspaces: []     // [{ idx, active }]
    property string title: ""
    property string date: ""
    property string time: ""
    property bool hasBattery: false
    property alias battery: power   // level, mode and seconds, see BatteryView
    signal workspaceClicked(int idx)

    readonly property int line: 23
    readonly property int gap: 8
    height: 39

    Glyph { id: mark; y: root.gap; width: implicitWidth; height: root.line; text: "S"; color: "#F4B9CB" }

    Slab {
        id: left
        x: mark.width + root.gap; y: root.gap; height: root.line
        width: right.x - root.gap - x
        flip: true; cut: 9
    }
    Row {
        id: spaces
        x: left.x + 8; height: root.height
        Repeater {
            model: root.workspaces
            Item {
                required property var modelData
                readonly property bool lit: hover.hovered || spot.pressed
                width: Math.max(44, number.implicitWidth + 16); height: root.height
                HoverHandler { id: hover; acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad | PointerDevice.Stylus }
                Rectangle { y: root.gap + 1; width: parent.width; height: root.line - 2; color: "#F4B9CB"; visible: parent.lit }
                Label {
                    id: number
                    y: root.gap; height: root.line; width: parent.width; horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: 16
                    text: (parent.modelData.active ? "[%1]" : "%1").arg(String(parent.modelData.idx).padStart(2, "0"))
                    color: parent.lit ? "#120C10" : parent.modelData.active ? "#F4B9CB" : "#C2B2BA"
                }
                MouseArea { id: spot; anchors.fill: parent; onClicked: root.workspaceClicked(parent.modelData.idx) }
            }
        }
    }
    Rectangle { x: spaces.x + spaces.width + 14; y: root.gap + 1; width: 1.5; height: root.line - 2; color: "#ffffff"; antialiasing: true; transform: Matrix4x4 { matrix: Qt.matrix4x4(1, -0.577, 0, 5, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1) } }
    Label {
        x: spaces.x + spaces.width + 32; y: root.gap; height: root.line
        width: right.x - root.gap - 16 - x
        font.pixelSize: 16
        text: root.title || "Empty workspace"
    }

    Slab {
        id: right
        x: root.width - ending.width - root.gap - width; y: root.gap; width: when.x + when.implicitWidth + 16; height: root.line
        cut: 9
        // The slanted line between the battery and the date, as after the workspaces.
        Rectangle { x: power.x + power.width + 12; y: 1; width: 1.5; height: root.line - 2; visible: root.hasBattery; antialiasing: true; transform: Matrix4x4 { matrix: Qt.matrix4x4(1, -0.577, 0, 6, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1) } }
        BatteryView { id: power; x: 16; height: root.line; visible: root.hasBattery }
        Label { id: when; x: root.hasBattery ? power.x + power.width + 26 : 16; height: root.line; font.pixelSize: 16; text: root.date + "  " + root.time }
    }
    Row {
        id: ending
        x: root.width - width; y: root.gap; spacing: 5
        Glyph { width: implicitWidth; height: root.line; text: "A" }
        Glyph { width: implicitWidth; height: root.line; text: "k" }
    }
}
