import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Services.Greetd

// The login screen, started by greetd.
ShellRoot {
    id: root
    property var users: []
    property var sessions: [{ name: "Niri", command: ["niri-session"], desktops: "niri" }]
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
        command: ["sh", "-c", "for f in /usr/share/wayland-sessions/*.desktop /usr/local/share/wayland-sessions/*.desktop; do [ -e \"$f\" ] || continue; awk -F= '/^\\[/{s=$0} s==\"[Desktop Entry]\" && $1==\"Name\"{n=$2} s==\"[Desktop Entry]\" && $1==\"Exec\"{sub(/^Exec=/,\"\"); e=$0} s==\"[Desktop Entry]\" && $1==\"DesktopNames\"{d=$2} END{sub(/;$/,\"\",d); gsub(/;/,\":\",d); print n \"\\t\" e \"\\t\" d}' \"$f\"; done"]
        stdout: StdioCollector {
            onStreamFinished: {
                const found = text.trim().split("\n").map(l => l.split("\t")).filter(l => l[1]).map(l => ({ name: l[0], command: l[1].split(" ").filter(a => a && !a.startsWith("%")), desktops: l[2] || "" }));
                const first = ["Vapor", "Niri"], rank = s => (first.indexOf(s.name) + 3) % 3;
                found.sort((a, b) => rank(a) - rank(b));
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
        // After a wrong password greetd also reports that the closed attempt cannot be canceled.
        function onError(error) { if (root.busy) root.failed("Login is not available: " + error); }
        function onReadyToLaunch() {
            root.secret = "";
            const s = root.sessions[root.session], env = ["XDG_SESSION_TYPE=wayland", "XDG_SESSION_CLASS=user"];
            if (s.desktops) env.push("XDG_CURRENT_DESKTOP=" + s.desktops, "XDG_SESSION_DESKTOP=" + s.desktops.split(":")[0]);
            Greetd.launch(s.command, env);
        }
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
            color: "#01050a"
            // Tells login-guard that the login screen is really there.
            Timer {
                interval: 500; repeat: true; running: win.main
                onTriggered: if (win.backingWindowVisible) { running = false; Quickshell.execDetached(["touch", "/run/shadow-vapor/ready"]); }
            }
            VaporLogin {
                anchors.fill: parent
                form: win.main
                picture: Qt.resolvedUrl("city.jpg")
                time: Qt.formatDateTime(clock.date, "HH:mm")
                date: Qt.formatDateTime(clock.date, "dddd d MMMM")
                user: root.userName
                message: root.message
                busy: root.busy
                buttons: [
                    ...(root.users.length > 1 ? [{ text: "Change user", act: () => { root.user = (root.user + 1) % root.users.length; root.message = ""; } }] : []),
                    { text: "Desktop: " + root.sessions[root.session].name, act: () => root.session = (root.session + 1) % root.sessions.length },
                    { text: "Restart", act: () => Quickshell.execDetached(["systemctl", "reboot"]) },
                    { text: "Shut down", act: () => Quickshell.execDetached(["systemctl", "poweroff"]) }
                ]
                onSubmitted: password => root.submit(password)
                onBusyChanged: if (!busy) clear()
            }
        }
    }
}
