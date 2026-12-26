import QtQuick

// A see-through frame shaped like a letter of Kagezakura Cut: two cut corners,
// and optionally one line that runs along and then climbs to the top edge.
Item {
    id: root
    property color line: "#ffffff"
    property color fill: "transparent"
    property bool flip: false      // cut the other two corners
    property real cut: 22          // height of a cut corner
    property real stepY: 0         // height of the inner line, 0 for none
    property real stepRight: 24    // where the inner line meets the top edge
    default property alias content: inner.data

    readonly property real slope: 0.577

    onLineChanged: art.requestPaint()
    onFillChanged: art.requestPaint()
    onFlipChanged: art.requestPaint()

    Canvas {
        id: art
        anchors.fill: parent
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const c = getContext("2d"), w = width - 1, h = height - 1, y = root.cut, x = y * root.slope;
            c.reset();
            c.lineWidth = 1.5;
            c.strokeStyle = root.line;
            c.fillStyle = root.fill;
            const p = root.flip
                ? [[1, 1], [w - x, 1], [w, y], [w, h], [x, h], [1, h - y]]
                : [[1, y], [x, 1], [w, 1], [w, h - y], [w - x, h], [1, h]];
            c.beginPath();
            p.forEach((q, i) => i ? c.lineTo(q[0], q[1]) : c.moveTo(q[0], q[1]));
            c.closePath();
            c.fill();
            c.stroke();
            if (root.stepY > 0) {
                c.beginPath();
                c.moveTo(1, root.stepY);
                c.lineTo(width - root.stepRight - root.stepY * root.slope, root.stepY);
                c.lineTo(width - root.stepRight, 1);
                c.stroke();
            }
        }
    }
    Item { id: inner; anchors.fill: parent }
}
