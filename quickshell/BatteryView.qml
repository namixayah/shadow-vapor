import QtQuick

// The battery in the top bar: a solid gauge, how full it is, and how long it lasts.
Row {
    id: root
    property real level: 0          // 0 to 1
    property string mode: "using"   // "using", "charging", "full" or "plugged"
    property real seconds: 0        // time until empty or full, 0 when not known yet
    property int size: 16

    readonly property int percent: Math.round(level * 100)
    readonly property bool low: mode === "using" && percent <= 15
    readonly property color tint: low ? "#FF5C6C" : "#F4B9CB"
    readonly property string lasts: {
        const minutes = Math.round(seconds / 60);
        if (minutes < 1) return "";
        return minutes < 60 ? minutes + "m" : Math.floor(minutes / 60) + "h " + String(minutes % 60).padStart(2, "0") + "m";
    }
    readonly property string note: mode === "full" ? "Full" : mode === "plugged" ? "Plugged in"
        : mode === "charging" ? (lasts ? "Full in " + lasts : "Charging") : lasts ? lasts + " left" : low ? "Low" : ""

    spacing: 10

    Item {
        width: 38; height: root.height
        Canvas {
            id: gauge
            anchors.verticalCenter: parent.verticalCenter
            width: 38; height: 13
            property real level: Math.max(0, Math.min(1, root.level))
            property color tint: root.tint
            onLevelChanged: requestPaint()
            onTintChanged: requestPaint()
            onPaint: {
                const c = getContext("2d"), w = width - 1, h = height - 1, x = 5;
                c.reset();
                const frame = () => { c.beginPath(); c.moveTo(1 + x, 1); c.lineTo(w, 1); c.lineTo(w - x, h); c.lineTo(1, h); c.closePath(); };
                c.save();
                frame();
                c.clip();
                c.fillStyle = tint;
                // The end of the fill leans like the sides.
                const end = 1 + (w - 1) * level;
                c.beginPath();
                c.moveTo(0, 0); c.lineTo(end + x * (1 - level), 0); c.lineTo(end - x * level, height); c.lineTo(0, height); c.closePath();
                c.fill();
                c.restore();
                frame();
                c.lineWidth = 1.5;
                c.strokeStyle = "#ffffff";
                c.stroke();
            }
        }
    }
    Label { height: root.height; font.pixelSize: root.size; text: root.percent + "%"; color: root.low ? root.tint : "#ffffff" }
    Label { height: root.height; font.pixelSize: root.size; text: root.note; visible: text; color: root.low ? root.tint : "#C2B2BA" }
}
