import QtQuick

// Letters of Kagezakura Cut, drawn exactly as tall as this item.
Canvas {
    id: root
    property string text: ""
    property color color: "#ffffff"
    property bool outline: false
    readonly property real size: (height - 2) / 0.7

    implicitWidth: metrics.advanceWidth - size * 0.12 + 2
    onTextChanged: requestPaint()
    onColorChanged: requestPaint()
    onOutlineChanged: requestPaint()
    onSizeChanged: requestPaint()
    onWidthChanged: requestPaint()

    TextMetrics { id: metrics; text: root.text; font.family: "Kagezakura Cut"; font.pixelSize: Math.max(1, root.size) }

    onPaint: {
        const c = getContext("2d");
        c.reset();
        c.font = Math.max(1, Math.round(size)) + 'px "Kagezakura Cut"';
        c.lineWidth = 1.5;
        c.strokeStyle = color;
        c.fillStyle = color;
        if (outline) c.strokeText(text, 1 - size * 0.06, height - 1);
        else c.fillText(text, 1 - size * 0.06, height - 1);
    }
}
