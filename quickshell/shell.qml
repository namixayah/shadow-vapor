import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root
    property bool menu: false
    property bool keys: true
    readonly property string time: Qt.formatDateTime(clock.date, "HH:mm")

    SystemClock { id: clock; precision: SystemClock.Minutes }
    Niri { id: niri }
    Lock { id: lock; time: root.time; date: Qt.formatDateTime(clock.date, "dddd d MMMM") }

    IpcHandler { target: "launcher"; function toggle(): void { root.menu = !root.menu; } }
    IpcHandler { target: "keys"; function toggle(): void { root.keys = !root.keys; } }
    IpcHandler { target: "lock"; function lock(): void { root.menu = false; lock.lock(); } }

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
                margins { top: 28; left: 32; right: 32 }
                implicitHeight: 80
                exclusiveZone: 80
                WlrLayershell.namespace: "shadow-vapor-bar"
                color: "transparent"
                BarView {
                    width: parent.width
                    workspaces: niri.on(screen.output).map(w => ({ idx: w.idx, active: w.is_active }))
                    title: niri.title(screen.output)
                    date: Qt.formatDateTime(clock.date, "ddd d MMM")
                    time: root.time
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
                KeysView {
                    width: parent.width
                    onPicked: action => { if (action === "apps") root.menu = !root.menu; else niri.act(action); }
                }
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
                }
            }
        }
    }
}
