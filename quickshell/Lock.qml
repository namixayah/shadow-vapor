import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Services.Pam

// The lock screen. The password check is the same one the login console uses.
Scope {
    id: root
    property string time: ""
    property string date: ""
    property string message: ""
    property string secret: ""

    function lock() { message = ""; session.locked = true; }
    function check(password) {
        if (pam.active) return;
        if (!password) { message = "Type your password first."; return; }
        secret = password;
        message = "";
        if (!pam.start()) { secret = ""; message = "The password check did not start. Try again."; }
    }

    PamContext {
        id: pam
        config: "login"
        onPamMessage: if (responseRequired) respond(root.secret)
        onCompleted: result => {
            root.secret = "";
            if (result === PamResult.Success) session.locked = false;
            else root.message = "That password did not work. Try again.";
        }
    }

    WlSessionLock {
        id: session
        WlSessionLockSurface {
            id: surface
            color: "#0A0709"
            LoginView {
                id: view
                anchors.fill: parent
                wallpaper: Qt.resolvedUrl("shadow-sakura.png")
                time: root.time; date: root.date
                user: Quickshell.env("USER") ?? ""
                message: root.message
                busy: pam.active
                action: "Unlock"
                onSubmitted: password => root.check(password)
                onBusyChanged: if (!busy) clear()
                Component.onCompleted: clear()
            }
        }
    }
}
