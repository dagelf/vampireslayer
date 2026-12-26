import QtQuick
import Quickshell
import Quickshell.Io

Item {
    id: root
    property var shell: null
    property var manifest: null
    readonly property string controller: decodeURIComponent(Qt.resolvedUrl("plugin-service").toString().replace(/^file:\/\//, ""))
    property string mode: "suspended"
    property string iconStyle: "banner"
    property string activeState: "unknown"
    property int idleMinutes: 15
    property int gamingSeconds: 30
    property var gamingIgnore: []
    property bool protectVisible: true
    property bool respectInhibitors: false
    property bool started: false
    property string error: ""
    property bool initialized: false
    readonly property bool busy: control.running || activeState === "activating" || activeState === "deactivating"

    function setMode(next) {
        if (!["watching", "gaming", "suspended"].includes(next)) return "invalid mode";
        if (!initialized) return "status unavailable";
        if (busy) return "busy";
        error = "";
        control.command = ["/usr/bin/python3", controller, next];
        control.running = true;
        return "requested " + next;
    }
    function cycle() {
        return setMode(mode === "watching" ? "gaming" : mode === "gaming" ? "suspended" : "watching");
    }
    function editConfig() {
        if (editor.running || editGuard.running) return;
        editGuard.start();
        error = "";
        editor.running = true;
    }
    function acceptStatus(line) {
        try {
            const state = JSON.parse(line);
            if (!["watching", "gaming", "suspended", "failed"].includes(state.mode)) throw new Error("Invalid mode");
            mode = state.mode;
            iconStyle = typeof state.iconStyle === "string" ? state.iconStyle : "banner";
            activeState = state.activeState;
            idleMinutes = state.idleMinutes || 15;
            gamingSeconds = typeof state.gamingSeconds === "number" ? state.gamingSeconds : 30;
            gamingIgnore = Array.isArray(state.gamingIgnore) ? state.gamingIgnore : [];
            protectVisible = state.protectVisible !== false;
            respectInhibitors = state.respectInhibitors === true;
            if (!initialized) error = "";
            initialized = true;
            if (!started) {
                started = true;
                if (activeState === "inactive" && state.automatic === true) setMode("watching");
            }
        } catch (e) { error = String(e); }
    }

    Timer { id: editGuard; interval: Qt.styleHints.mouseDoubleClickInterval }
    Timer { id: reconnect; interval: 5000; onTriggered: observer.running = true }
    Process {
        id: observer
        command: ["/usr/bin/python3", root.controller, "observe"]
        running: true
        stdout: SplitParser { onRead: function(line) { root.acceptStatus(line); } }
        stderr: SplitParser { onRead: function(line) { root.error = line; } }
        onExited: {
            root.initialized = false;
            root.error = "Service status unavailable. Retrying.";
            reconnect.start();
        }
    }
    Process {
        id: control
        stdout: SplitParser { onRead: function(line) { console.log("Vampire Slayer:", line); } }
        stderr: SplitParser { onRead: function(line) { console.warn("Vampire Slayer:", line); } }
        onExited: function(exitCode) {
            if (exitCode !== 0) root.error = "Mode change failed. Check the shell log.";
            else if (control.command[2] === "suspended" && root.activeState === "inactive")
                root.mode = "suspended";
        }
    }
    Process {
        id: editor
        command: ["/usr/bin/python3", root.controller, "edit-config"]
        stderr: SplitParser { onRead: function(line) { console.warn("Vampire Slayer editor:", line); } }
        onExited: function(exitCode) {
            if (exitCode !== 0) root.error = "Editor launch failed; see the shell log.";
        }
    }
    IpcHandler {
        target: "dagelf.vampireslayer"
        function cycle(): string { return root.cycle(); }
        function gaming(): string { return root.setMode("gaming"); }
        function watching(): string { return root.setMode("watching"); }
        function suspended(): string { return root.setMode("suspended"); }
        function edit(): void { root.editConfig(); }
        function status(): string { return JSON.stringify({mode: root.mode, iconStyle: root.iconStyle, activeState: root.activeState, idleMinutes: root.idleMinutes, gamingSeconds: root.gamingSeconds, gamingIgnore: root.gamingIgnore, protectVisible: root.protectVisible, respectInhibitors: root.respectInhibitors, busy: root.busy, error: root.error}); }
    }
    Component.onDestruction: Quickshell.execDetached(["systemctl", "--user", "stop", "vampireslayer.service"])
}
