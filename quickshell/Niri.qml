import QtQuick
import Quickshell
import Quickshell.Io

// Follows niri's event stream and keeps the parts the bar needs.
Scope {
    id: root
    property var workspaces: []
    property var windows: ({})
    property bool overview: false
    readonly property var focused: workspaces.find(w => w.is_focused) ?? null

    function on(output) { return workspaces.filter(w => w.output === output).sort((a, b) => a.idx - b.idx); }
    function active(output) { return workspaces.find(w => w.output === output && w.is_active) ?? null; }
    function title(output) {
        const w = windows[active(output)?.active_window_id];
        return w ? (w.title || w.app_id || "") : "";
    }
    function act(...args) { Quickshell.execDetached(["niri", "msg", "action", ...args]); }

    function handle(event) {
        const [kind, e] = Object.entries(event)[0];
        if (kind === "WorkspacesChanged") workspaces = e.workspaces;
        else if (kind === "WorkspaceActivated") {
            const output = workspaces.find(w => w.id === e.id)?.output;
            workspaces = workspaces.map(w => Object.assign({}, w, {
                is_active: w.output === output ? w.id === e.id : w.is_active,
                is_focused: e.focused ? w.id === e.id : w.is_focused
            }));
        } else if (kind === "WorkspaceActiveWindowChanged") {
            workspaces = workspaces.map(w => w.id === e.workspace_id ? Object.assign({}, w, { active_window_id: e.active_window_id }) : w);
        } else if (kind === "WindowsChanged") windows = Object.fromEntries(e.windows.map(w => [w.id, w]));
        else if (kind === "WindowOpenedOrChanged") windows = Object.assign({}, windows, { [e.window.id]: e.window });
        else if (kind === "WindowClosed") {
            const next = Object.assign({}, windows);
            delete next[e.id];
            windows = next;
        } else if (kind === "OverviewOpenedOrClosed") overview = e.is_open;
    }

    Process {
        id: stream
        running: true
        command: ["niri", "msg", "--json", "event-stream"]
        stdout: SplitParser { onRead: line => { if (line.trim()) root.handle(JSON.parse(line)); } }
        onExited: again.start()
    }
    Timer { id: again; interval: 1000; onTriggered: stream.running = true }
}
