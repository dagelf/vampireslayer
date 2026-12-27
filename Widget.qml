import QtQuick
import qs.Ui

BarWidget {
    id: root
    moduleName: "dagelf.vampireslayer"
    property var shell: null
    readonly property var service: shell ? shell.serviceFor(moduleName) : (bar && bar.shell ? bar.shell.serviceFor(moduleName) : null)
    readonly property string mode: service ? service.mode : "suspended"
    readonly property bool available: !!service && service.initialized && mode !== "failed"
    readonly property bool paused: available && service.activity === "paused"
    readonly property bool idle: available && mode === "watching" && service.activity === "idle"
    readonly property string details: !available || mode === "suspended" ? ""
        : (paused ? "\nPaused " + service.pausedProcesses + " processes across " + service.pausedApps.join(", ")
            : idle ? "\nIdle with no apps paused. See the journal for reasons." : "")
            + (service.ignore.length ? "\nAlways running in both modes — " + service.ignore.join(", ") : "")
            + (service.protectMedia.length ? "\nProtected during playback — " + service.protectMedia.join(", ")
                : "\nPlayback protection off. Media monitoring off.")
    readonly property string label: !service || !service.initialized ? "Status unavailable"
        : mode === "failed" ? "Slayer failed" : service.busy ? "Changing mode"
        : mode === "gaming" ? "Gaming mode" : mode === "watching" ? "Slayer watching" : "Slayer suspended"
    readonly property string operation: !service || !service.initialized ? "Waiting for the service."
        : mode === "failed" ? "Check the user journal. Click to retry Watching."
        : mode === "gaming" ? "Pause apps off screen for " + service.gamingSeconds + " s, even while you play."
            + "\nSwitching to a paused app resumes it."
            + (service.gamingIgnore.length ? "\nAlways running: " + service.gamingIgnore.join(", ") : "")
        : mode === "watching" ? "Pause apps after " + service.idleMinutes + " min without input."
            + (service.protect === "visible" ? "\nApps on screen keep running."
                : service.protect === "focused" ? "\nThe focused app keeps running." : "")
            + (service.respectInhibitors ? "\nKeep-awake requests and Stay Awake are respected."
                : "\nApp keep-awake requests are overridden.")
        : "Automatic suspension is off."
    implicitWidth: button.implicitWidth
    implicitHeight: barSize

    WidgetButton {
        id: button
        bar: root.bar
        hasVisualContent: true
        labelVisible: false
        fixedWidth: root.barSize
        fixedHeight: root.barSize
        dimmed: root.mode === "suspended"
        tooltipText: ("Vampire Slayer — " + root.label + root.details + "\n" + root.operation
            + "\nClick: Watching → Gaming → Suspended"
            + "\nDouble-click or right-click: edit TOML"
            + (root.service && root.service.error ? "\n" + root.service.error : "")).replace(/</g, "‹").replace(/>/g, "›")
        // WidgetButton registers with Omarchy's bar drag/click routing.
        // Delay a single click so a double-click never changes modes first.
        onPressed: function(buttonCode) {
            if (!root.service) return;
            if (buttonCode === Qt.RightButton) { click.stop(); root.service.editConfig(); }
            else if (buttonCode === Qt.LeftButton) {
                if (click.running) { click.stop(); root.service.editConfig(); }
                else click.start();
            }
        }
        // The bar forwards single clicks through WidgetButton, but propagates
        // composed double-clicks to the widget's MouseAreas. Accept that event
        // here so it does not reach the bar's transparency gesture beneath us.
        // Qt reports a double-click on the second press. Open the editor only
        // once the button is up: a window opening mid-click can leave the bar
        // tracking a drag, and a drag let go off the bar removes the widget.
        MouseArea {
            property bool editOnRelease: false
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton
            propagateComposedEvents: true
            onClicked: function(mouse) { mouse.accepted = false; }
            onDoubleClicked: function(mouse) {
                click.stop();
                editOnRelease = true;
                mouse.accepted = true;
            }
            onReleased: function(mouse) {
                if (!editOnRelease) return;
                editOnRelease = false;
                if (root.service && containsMouse) root.service.editConfig();
            }
            onCanceled: editOnRelease = false
        }
        Text {
            anchors.centerIn: parent
            visible: !root.available || root.paused || root.idle
            textFormat: Text.PlainText
            text: !root.available ? "!" : root.paused ? "Ⅱ" : "○"
            font.bold: true
            color: root.bar ? root.bar.foreground : "white"
        }
        PixelVampire {
            visible: root.available && !root.paused && !root.idle
            anchors.centerIn: parent
            width: Math.max(16, Math.floor((root.barSize - 8) / 16) * 16)
            height: width
            mode: root.mode
            iconStyle: root.service ? root.service.iconStyle : "banner"
            colorful: root.setting("colorIcons", false)
            foreground: root.bar ? root.bar.foreground : "white"
            opacity: root.service && root.service.busy ? 0.5 : 1
        }
    }
    Timer {
        id: click
        interval: Qt.styleHints.mouseDoubleClickInterval
        onTriggered: if (root.service) root.service.cycle()
    }
}
