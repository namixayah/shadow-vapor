import QtQuick

// The app menu. `apps` is a list of desktop entries with `name` and `keywords`.
Slab {
    id: root
    property var apps: []
    readonly property var found: {
        const q = input.text.trim().toLowerCase();
        const all = apps.filter(a => !q || (a.name + " " + (a.genericName || "")).toLowerCase().includes(q));
        // Names that start with the search come first.
        return all.sort((a, b) => (q && b.name.toLowerCase().startsWith(q) ? 1 : 0) - (q && a.name.toLowerCase().startsWith(q) ? 1 : 0) || a.name.localeCompare(b.name));
    }
    signal launched(var app)
    signal closed
    signal keyboardWanted              // the search field was tapped with a finger
    property int maxRows: 8

    function reset() { input.text = ""; list.currentIndex = 0; input.forceActiveFocus(); }

    width: 460
    height: 64 + (found.length ? Math.min(found.length, maxRows) * 56 : 56) + 22
    cut: 30
    flip: true
    line: "#F4B9CB"
    fill: "#120C10"
    stepY: 63

    Label { x: 20; height: 64; text: ">" ; font.pixelSize: 20 }
    TextInput {
        id: input
        x: 44; width: parent.width - 110; height: 64
        verticalAlignment: TextInput.AlignVCenter
        clip: true
        focus: true
        color: "#ffffff"
        selectionColor: "#F4B9CB"
        selectedTextColor: "#120C10"
        font.family: "Kagezakura Mono"
        font.pixelSize: 20
        Accessible.name: "Search apps"
        onTextChanged: list.currentIndex = 0
        Keys.onDownPressed: list.incrementCurrentIndex()
        Keys.onUpPressed: list.decrementCurrentIndex()
        Keys.onEscapePressed: root.closed()
        onAccepted: if (root.found[list.currentIndex]) root.launched(root.found[list.currentIndex])
        TapHandler { acceptedDevices: PointerDevice.TouchScreen; onTapped: root.keyboardWanted() }
        Label { anchors.fill: parent; text: "Find an app"; color: "#C2B2BA"; font.pixelSize: 20; visible: !input.text }
    }
    ListView {
        id: list
        x: 2; y: 65; width: parent.width - 4; height: parent.height - 65 - 22
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: root.found
        delegate: Rectangle {
            id: row
            required property var modelData
            required property int index
            readonly property bool on: ListView.isCurrentItem
            width: ListView.view.width; height: 56
            color: on ? "#F4B9CB" : "transparent"
            Label { x: 20; width: parent.width - 40; height: 56; text: row.modelData.name; color: row.on ? "#120C10" : "#ffffff" }
            MouseArea { anchors.fill: parent; hoverEnabled: true; onPositionChanged: list.currentIndex = row.index; onClicked: root.launched(row.modelData) }
        }
    }
    Label { x: 26; y: 65; height: 56; text: "Nothing found"; visible: root.found.length === 0 }
}
