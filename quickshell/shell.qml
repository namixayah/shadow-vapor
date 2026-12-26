import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.UPower
import Quickshell.Wayland

ShellRoot {
    id: root
    property bool menu: false
    property bool keys: true
    property bool typing: false        // the on-screen keyboard is open
    onTypingChanged: keyboard.signal(typing ? 12 : 10)   // SIGUSR2 shows it, SIGUSR1 hides it
    readonly property string time: Qt.formatDateTime(clock.date, "HH:mm")

    SystemClock { id: clock; precision: SystemClock.Minutes }
    Niri { id: niri }

    // The battery. Computers without one show nothing.
    readonly property var power: UPower.displayDevice
    readonly property string powerMode: {
        switch (power.state) {
        case UPowerDeviceState.Charging: return "charging";
        case UPowerDeviceState.FullyCharged: return "full";
        case UPowerDeviceState.PendingCharge: return "plugged";   // for example, held at a charge limit
        default: return "using";
        }
    }
    Lock { id: lock; time: root.time; date: Qt.formatDateTime(clock.date, "dddd d MMMM") }

    IpcHandler { target: "launcher"; function toggle(): void { root.menu = !root.menu; } }
    IpcHandler { target: "keys"; function toggle(): void { root.keys = !root.keys; } }
    IpcHandler { target: "touch"; function toggle(): void { root.setTouch(!root.touch); } }

    // The touchscreen switch. niri reads this small file and applies it at once.
    property bool touch: true
    function setTouch(on) {
        touch = on;
        if (!on) typing = false;
        touchFile.setText("// Written by the Touch button.\n" + (on ? "" : "input {\n    touch {\n        off\n    }\n}\n"));
    }
    FileView {
        id: touchFile
        path: (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/niri/shadow-vapor-touch.kdl"
        printErrors: false
        onLoaded: root.touch = !/^\s*off\s*$/m.test(text())
    }

    IpcHandler { target: "keyboard"; function toggle(): void { root.typing = !root.typing; } }

    // The on-screen keyboard for apps. It starts hidden.
    Process {
        id: keyboard
        running: true
        command: ["wvkbd-mobintl", "--hidden", "-L", "300", "-H", "300", "--fn", "Kagezakura Mono 18",
            "--landscape-layers", "full,special,emoji", "--bg", "0a0709ff", "--fg", "1c1318ff", "--fg-sp", "2e2229ff",
            "--press", "f4b9cbff", "--press-sp", "f4b9cbff", "--text", "ffffffff", "--text-sp", "f4b9cbff"]
        onExited: root.typing = false
    }

    IpcHandler { target: "lock"; function lock(): void { root.menu = false; root.typing = false; lock.lock(); } }

    function launch(app) {
        menu = false;
        const command = app.runInTerminal ? ["foot", "-e", ...app.command] : [...app.command];
        Quickshell.execDetached({ command, workingDirectory: app.workingDirectory || Quickshell.env("HOME") });
    }

    Variants {
        model: Quickshell.screens
        Scope {
            id: screen
            required property var modelData
            readonly property string output: modelData.name

            PanelWindow {
                screen: screen.modelData
                anchors { top: true; bottom: true; left: true; right: true }
                exclusionMode: ExclusionMode.Ignore
                WlrLayershell.layer: WlrLayer.Background
                WlrLayershell.namespace: "shadow-vapor-wallpaper"
                color: "#0A0709"
                Image { anchors.fill: parent; source: Qt.resolvedUrl("shadow-sakura.png"); fillMode: Image.PreserveAspectCrop; asynchronous: true }
            }

            // The two big words, only on an empty workspace.
            PanelWindow {
                screen: screen.modelData
                visible: !niri.overview && !(niri.active(screen.output)?.active_window_id)
                anchors { bottom: true; left: true }
                margins { left: 32; bottom: 16 }
                exclusionMode: ExclusionMode.Normal
                exclusiveZone: 0
                implicitWidth: words.implicitWidth; implicitHeight: words.implicitHeight
                WlrLayershell.layer: WlrLayer.Bottom
                WlrLayershell.namespace: "shadow-vapor-words"
                mask: Region {}
                color: "transparent"
                Column {
                    id: words
                    spacing: 9
                    Glyph { height: 66; text: "ShaDOw"; outline: true }
                    Glyph { height: 66; text: "SakUrA"; color: "#F4B9CB" }
                }
            }

            PanelWindow {
                screen: screen.modelData
                anchors { top: true; left: true; right: true }
                margins { left: 32; right: 32 }
                implicitHeight: 39
                exclusiveZone: 39
                WlrLayershell.namespace: "shadow-vapor-bar"
                color: "transparent"
                BarView {
                    width: parent.width
                    workspaces: niri.on(screen.output).map(w => ({ idx: w.idx, active: w.is_active }))
                    title: niri.title(screen.output)
                    date: Qt.formatDateTime(clock.date, "ddd d MMM")
                    time: root.time
                    hasBattery: root.power.ready && root.power.isLaptopBattery && root.power.isPresent
                    battery.level: root.power.percentage
                    battery.mode: root.powerMode
                    battery.seconds: root.powerMode === "charging" ? root.power.timeToFull : root.power.timeToEmpty
                    onWorkspaceClicked: idx => { niri.act("focus-monitor", screen.output); niri.act("focus-workspace", String(idx)); }
                }
            }

            PanelWindow {
                screen: screen.modelData
                visible: root.keys
                anchors { bottom: true; left: true; right: true }
                margins { bottom: 20; left: 32; right: 32 }
                implicitHeight: 48
                exclusiveZone: 48
                WlrLayershell.namespace: "shadow-vapor-keys"
                color: "transparent"
                mask: Region { item: buttons }
                KeysView {
                    id: buttons
                    anchors.right: parent.right
                    onPicked: action => { if (action === "apps") root.menu = !root.menu; else if (action === "keyboard") root.typing = !root.typing; else if (action === "touch") root.setTouch(!root.touch); }
                    typing: root.typing
                    touch: root.touch
                }
            }

            // Clicking or tapping anywhere else closes the app menu.
            PanelWindow {
                screen: screen.modelData
                visible: root.menu
                anchors { top: true; bottom: true; left: true; right: true }
                exclusiveZone: 0
                WlrLayershell.namespace: "shadow-vapor-backdrop"
                color: "transparent"
                MouseArea { anchors.fill: parent; onClicked: root.menu = false }
            }

            PanelWindow {
                id: menuWindow
                screen: screen.modelData
                visible: root.menu && (niri.focused?.output ?? screen.output) === screen.output
                anchors { bottom: true; right: true }
                margins { right: 32; bottom: 16 }
                exclusiveZone: 0
                implicitWidth: launcher.width; implicitHeight: launcher.height
                WlrLayershell.layer: WlrLayer.Overlay
                WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
                WlrLayershell.namespace: "shadow-vapor-launcher"
                color: "transparent"
                onVisibleChanged: if (visible) launcher.reset()
                LauncherView {
                    id: launcher
                    apps: [...DesktopEntries.applications.values]
                    onLaunched: app => root.launch(app)
                    onClosed: root.menu = false
                    onKeyboardWanted: root.typing = true
                    // What is left between the bars, and the keyboard when it is open.
                    maxRows: Math.max(2, Math.min(8, Math.floor((screen.modelData.height - 240 - (root.typing ? 300 : 0)) / 56)))
                }
            }
        }
    }
}
