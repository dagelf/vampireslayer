import QtQuick
import Quickshell
import Quickshell.Io
import "stats.js" as Stats

Item {
    id: root
    property var shell: null
    property var manifest: null
    readonly property string controller: decodeURIComponent(Qt.resolvedUrl("plugin-service").toString().replace(/^file:\/\//, ""))
    property string mode: "suspended"
    property string iconStyle: "banner"
    property string activeState: "unknown"
    property int idleMinutes: 0
    property int gamingSeconds: 0
    property var gamingIgnore: []
    property string protect: "focused"
    property var hoverView: ["week"]
    property var clickView: ["year", "week", "stats"]
    property var serviceInfo: null  // { since, cpu, memory } while the watcher runs
    property string activity: "active"
    property var pausedApps: []
    property int pausedProcesses: 0
    property var protectMedia: []
    property var ignore: []
    property bool respectInhibitors: false
    property bool started: false
    property string error: ""
    property bool initialized: false
    // Activity totals the watcher saves at each change; read on demand.
    readonly property string statsPath: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state"))
        + "/vampireslayer/stats.json"
    property var stats: ({ updated: 0, days: {} })
    property double statsReadAt: 0
    signal heatmapRequested()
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
    function validViews(value, fallback) {
        if (!Array.isArray(value)) return fallback;
        return value.filter((v, i) => ["year", "week", "stats"].indexOf(v) >= 0 && value.indexOf(v) === i);
    }
    function refreshStats() {
        statsReadAt = Date.now();
        statsFile.reload();
        if (!unitInfo.running) unitInfo.running = true;
    }
    // Days with the interval still open in the watcher added up to now.
    function statsDays(now) {
        if (mode !== "watching" && mode !== "gaming") return stats.days;
        return Stats.withLive(stats, now, {
            away: mode === "watching" && (activity === "idle" || activity === "paused"),
            gaming: mode === "gaming",
            apps: pausedApps
        });
    }
    function acceptStatus(line) {
        try {
            const state = JSON.parse(line);
            if (!["watching", "gaming", "suspended", "failed"].includes(state.mode)) throw new Error("Invalid mode");
            mode = state.mode;
            iconStyle = typeof state.iconStyle === "string" ? state.iconStyle : "banner";
            activeState = state.activeState;
            if (typeof state.idleMinutes === "number") idleMinutes = state.idleMinutes;
            if (typeof state.gamingSeconds === "number") gamingSeconds = state.gamingSeconds;
            gamingIgnore = Array.isArray(state.gamingIgnore) ? state.gamingIgnore : [];
            protect = ["none", "focused", "visible"].includes(state.protect) ? state.protect
                : typeof state.protectVisible === "boolean" ? (state.protectVisible ? "visible" : "none") : "focused";
            hoverView = validViews(state.hoverView, ["week"]);
            clickView = validViews(state.clickView, ["year", "week", "stats"]);
            activity = state.activity || "active";
            pausedApps = Array.isArray(state.pausedApps) ? state.pausedApps : [];
            pausedProcesses = state.pausedProcesses || 0;
            protectMedia = Array.isArray(state.protectMedia) ? state.protectMedia : [];
            ignore = Array.isArray(state.ignore) ? state.ignore : [];
            respectInhibitors = state.respectInhibitors === true;
            if (!initialized) error = "";
            initialized = true;
            if (!started) {
                started = true;
                if (activeState === "inactive" && state.automatic === true) setMode("watching");
            }
        } catch (e) { error = String(e); }
    }

    // The watcher's start, CPU time and memory, read when stats open.
    Process {
        id: unitInfo
        property var fields: ({})
        command: ["systemctl", "--user", "show", "vampireslayer.service", "--timestamp=unix",
            "-p", "ActiveState", "-p", "ActiveEnterTimestamp", "-p", "CPUUsageNSec", "-p", "MemoryCurrent"]
        stdout: SplitParser {
            onRead: function(line) {
                const at = line.indexOf("=");
                if (at > 0) unitInfo.fields[line.slice(0, at)] = line.slice(at + 1);
            }
        }
        onStarted: fields = {}
        onExited: {
            const since = Number(String(fields.ActiveEnterTimestamp || "").replace(/^@/, ""));
            const cpu = Number(fields.CPUUsageNSec), memory = Number(fields.MemoryCurrent);
            root.serviceInfo = fields.ActiveState === "active" && since > 0 && isFinite(cpu) && isFinite(memory)
                ? { since: since, cpu: cpu / 1e9, memory: memory / 1048576 } : null;
        }
    }
    FileView {
        id: statsFile
        path: root.statsPath
        blockLoading: false
        watchChanges: false
        printErrors: false
        onLoaded: root.stats = Stats.parse(text())
        onLoadFailed: root.stats = { updated: 0, days: {} }
    }
    Timer { id: editGuard; interval: Qt.styleHints.mouseDoubleClickInterval }
    Timer { id: reconnect; interval: 5000; onTriggered: observer.running = true }
    Process {
        id: observer
        command: ["/usr/bin/python3", root.controller, "observe"]
        running: true
        stdout: SplitParser { onRead: function(line) { root.acceptStatus(line); } }
        stderr: SplitParser { onRead: function(line) { console.warn("Vampire Slayer:", line); } }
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
        function heatmap(): void { root.heatmapRequested(); }
        function status(): string {
            return JSON.stringify({
                mode: root.mode, activity: root.activity, pausedApps: root.pausedApps,
                pausedProcesses: root.pausedProcesses, protectMedia: root.protectMedia,
                ignore: root.ignore, iconStyle: root.iconStyle, activeState: root.activeState,
                idleMinutes: root.idleMinutes, gamingSeconds: root.gamingSeconds,
                gamingIgnore: root.gamingIgnore, protect: root.protect,
                protectVisible: root.protect === "visible", hoverView: root.hoverView,
                clickView: root.clickView, respectInhibitors: root.respectInhibitors,
                busy: root.busy, error: root.error
            });
        }
    }
    Component.onDestruction: Quickshell.execDetached(["systemctl", "--user", "stop", "vampireslayer.service"])
}
