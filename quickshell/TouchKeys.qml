import QtQuick

// The on-screen keyboard for the lock and login screens, where other keyboards
// cannot appear. It has every sign of a US keyboard.
Item {
    id: root
    property string sheet: "small"     // small, big or signs
    property string family: "Kagezakura Mono"
    property color accent: "#F4B9CB"
    property color letter: "#ffffff"
    property color keyFill: "#CC120C10"
    property color keyLine: "#ffffff"
    property color otherLine: "#C2B2BA"
    property real cut: 12
    signal typed(string text)
    signal erased
    signal entered
    signal hidden

    readonly property int gap: 6
    readonly property real rowHeight: (height - gap * 4) / 5
    readonly property var rows: sheet === "signs"
        ? ["1234567890", "!@#$%^&*()", "-_=+[]{}\\|", "~`;:'\",./<>?"]
        : sheet === "big" ? ["1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"]
        : ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"]
    readonly property var keys: {
        const out = [], unit = (width - gap * 9) / 10;
        rows.forEach((row, r) => {
            const w = Math.min(unit, (width - gap * (row.length - 1)) / row.length);
            const start = (width - w * row.length - gap * (row.length - 1)) / 2;
            [...row].forEach((c, i) => out.push({ text: c, act: "type", x: start + i * (w + gap), row: r, w }));
        });
        let x = 0;
        const last = [["Hide", "hide", 1.3], ["Shift", "shift", 1.5], [sheet === "signs" ? "abc" : "#+=", "signs", 1.2], ["Space", "space", 3.2], ["Delete", "erase", 1.4], ["Enter", "enter", 1.4]];
        const share = (width - gap * (last.length - 1)) / 10;
        for (const [text, act, size] of last) { out.push({ text, act, x, row: 4, w: size * share }); x += size * share + gap; }
        return out;
    }
    property var held: ({})            // which key each finger is on

    height: 304

    function keyAt(x, y) {
        const row = Math.floor(y / (rowHeight + gap));
        return keys.findIndex(k => k.row === row && x >= k.x - gap / 2 && x < k.x + k.w + gap / 2);
    }
    function press(key) {
        switch (key.act) {
        case "type": typed(key.text); if (sheet === "big") sheet = "small"; break;
        case "space": typed(" "); break;
        case "erase": erased(); break;
        case "enter": entered(); break;
        case "hide": hidden(); break;
        case "shift": sheet = sheet === "big" ? "small" : "big"; break;
        case "signs": sheet = sheet === "signs" ? "small" : "signs"; break;
        }
    }

    Repeater {
        model: root.keys.length
        Slab {
            id: cap
            required property int index
            readonly property var key: root.keys[index] ?? { text: "", act: "", x: 0, row: 0, w: 0 }
            readonly property bool lit: Object.values(root.held).includes(index) || (key.act === "shift" && root.sheet === "big") || (key.act === "signs" && root.sheet === "signs")
            x: key.x; y: key.row * (root.rowHeight + root.gap)
            width: key.w; height: root.rowHeight
            cut: root.cut
            flip: index % 2 === 0
            fill: lit ? root.accent : root.keyFill
            line: lit ? root.accent : key.act === "type" ? root.keyLine : root.otherLine
            Accessible.role: Accessible.Button
            Accessible.name: key.text
            Label { anchors.fill: parent; horizontalAlignment: Text.AlignHCenter; text: cap.key.text; font.pixelSize: cap.key.act === "type" ? 22 : 16; font.family: root.family; color: cap.lit ? "#120C10" : root.letter }
        }
    }
    // One area for all keys, so two thumbs can type at once.
    MultiPointTouchArea {
        anchors.fill: parent
        maximumTouchPoints: 10
        function release(points) {
            const now = Object.assign({}, root.held);
            points.forEach(p => delete now[p.pointId]);
            root.held = now;
        }
        onPressed: points => points.forEach(p => {
            const i = root.keyAt(p.x, p.y);
            if (i < 0) return;
            root.held = Object.assign({}, root.held, { [p.pointId]: i });
            root.press(root.keys[i]);
        })
        onReleased: points => release(points)
        onCanceled: points => release(points)
    }
}
