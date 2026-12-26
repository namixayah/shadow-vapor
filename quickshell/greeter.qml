import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Services.Greetd

// The login screen, started by greetd.
ShellRoot {
    id: root
    property var users: []
    property var sessions: [{ name: "Niri", command: ["niri-session"] }]
    property int user: 0
    property int session: 0
    property string message: ""
    property string secret: ""
    property bool busy: false
    readonly property string userName: users[user] ?? ""

    function submit(password) {
        if (busy || !userName) return;
        if (!password) { message = "Type your password first."; return; }
        secret = password;
        message = "";
        busy = true;
        Greetd.createSession(userName);
    }
    function failed(text) { secret = ""; busy = false; message = text; }

    SystemClock { id: clock; precision: SystemClock.Minutes }

    Process {
        running: true
        command: ["sh", "-c", "getent passwd | awk -F: '$3 >= 1000 && $3 < 65000 && $7 !~ /(nologin|false)$/ { print $1 }'"]
        stdout: StdioCollector { onStreamFinished: root.users = text.trim().split("\n").filter(u => u) }
    }
    // Every other installed desktop stays reachable from the Desktop button.
    Process {
        running: true
        command: ["sh", "-c", "for f in /usr/share/wayland-sessions/*.desktop; do awk -F= '/^\\[/{s=$0} s==\"[Desktop Entry]\" && $1==\"Name\"{n=$2} s==\"[Desktop Entry]\" && $1==\"Exec\"{sub(/^Exec=/,\"\"); e=$0} END{print n \"\\t\" e}' \"$f\"; done"]
        stdout: StdioCollector {
            onStreamFinished: {
                const found = text.trim().split("\n").map(l => l.split("\t")).filter(l => l[1]).map(l => ({ name: l[0], command: l[1].split(" ").filter(a => a && !a.startsWith("%")) }));
                found.sort((a, b) => (b.name === "Niri") - (a.name === "Niri"));
                if (found.length) root.sessions = found;
            }
        }
    }

    Connections {
        target: Greetd
        function onAuthMessage(message, error, responseRequired, echoResponse) {
            if (responseRequired) Greetd.respond(root.secret);
            else if (error) root.message = message;
        }
        function onAuthFailure(message) { root.failed("That password did not work. Try again."); }
        function onError(error) { root.failed("Login is not available: " + error); }
        function onReadyToLaunch() { root.secret = ""; Greetd.launch(root.sessions[root.session].command); }
    }

    Variants {
        model: Quickshell.screens
        PanelWindow {
            id: win
            required property var modelData
            readonly property bool main: modelData === Quickshell.screens[0]
            screen: modelData
            anchors { top: true; bottom: true; left: true; right: true }
            exclusionMode: ExclusionMode.Ignore
            WlrLayershell.layer: WlrLayer.Top
            WlrLayershell.keyboardFocus: main ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
            WlrLayershell.namespace: "shadow-vapor-greeter"
            color: "#0A0709"
            LoginView {
                anchors.fill: parent
                form: win.main
                wallpaper: Qt.resolvedUrl("shadow-sakura.png")
                time: Qt.formatDateTime(clock.date, "HH:mm")
                date: Qt.formatDateTime(clock.date, "dddd d MMMM")
                user: root.userName + (root.users.length > 1 ? " (click to change)" : "")
                message: root.message
                busy: root.busy
                buttons: [
                    { text: "Desktop: " + root.sessions[root.session].name, act: () => root.session = (root.session + 1) % root.sessions.length },
                    { text: "Restart", act: () => Quickshell.execDetached(["systemctl", "reboot"]) },
                    { text: "Shut down", act: () => Quickshell.execDetached(["systemctl", "poweroff"]) }
                ]
                onSubmitted: password => root.submit(password)
                onUserClicked: root.user = (root.user + 1) % Math.max(1, root.users.length)
                onBusyChanged: if (!busy) clear()
            }
        }
    }
}
