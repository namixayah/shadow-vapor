import QtQuick

// The top bar. Give it a width; it is 80 pixels tall.
Item {
    id: root
    property var workspaces: []     // [{ idx, active, name }]
    property string title: ""
    property string date: ""
    property string time: ""
    signal workspaceClicked(int idx)

    readonly property int tile: 197
    readonly property int gap: 10
    readonly property real slab: (width - tile * 3 - gap * 4) / 2
    height: 80

    Glyph { x: 0; width: root.tile; height: 80; text: "S"; color: "#F4B9CB" }

    Slab {
        x: root.tile + root.gap; width: root.slab; height: 80
        flip: true; stepY: 40
        Label { x: 20; width: parent.width - 80; height: 40; text: root.title || "Empty workspace" }
        Row {
            x: 12; y: 41; height: 36
            Repeater {
                model: root.workspaces
                Item {
                    required property var modelData
                    width: number.implicitWidth + 16; height: 36
                    Rectangle { anchors.fill: parent; anchors.topMargin: 1; color: "#F4B9CB"; visible: spot.containsMouse }
                    Label {
                        id: number
                        anchors.centerIn: parent
                        text: (parent.modelData.active ? "[%1]" : "%1").arg(String(parent.modelData.idx).padStart(2, "0"))
                        color: spot.containsMouse ? "#120C10" : parent.modelData.active ? "#F4B9CB" : "#B4A6AD"
                    }
                    MouseArea { id: spot; anchors.fill: parent; hoverEnabled: true; onClicked: root.workspaceClicked(parent.modelData.idx) }
                }
            }
        }
    }

    Slab {
        x: root.tile + root.slab + root.gap * 2; width: root.slab; height: 80
        stepY: 40
        Label { x: 28; width: parent.width - 88; height: 40; text: root.date }
        Label { x: 20; y: 40; height: 38; text: root.time }
    }

    Glyph { x: root.width - root.tile * 2 - root.gap; width: root.tile; height: 80; text: "A"; outline: true }
    Glyph { x: root.width - root.tile; width: root.tile; height: 80; text: "k"; outline: true }
}
