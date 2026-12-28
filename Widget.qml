import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "stats.js" as Stats

BarWidget {
    id: root
    moduleName: "dagelf.vampireslayer"
    property var shell: null
    readonly property var service: shell ? shell.serviceFor(moduleName) : (bar && bar.shell ? bar.shell.serviceFor(moduleName) : null)
    readonly property string mode: service ? service.mode : "suspended"
    readonly property bool available: !!service && service.initialized && mode !== "failed"
    readonly property bool paused: available && service.activity === "paused"
    readonly property bool idle: available && mode === "watching" && service.activity === "idle"
    function count(n, one, many) { return n + " " + (n === 1 ? one : many); }
    readonly property string label: !service || !service.initialized ? "status unavailable"
        : mode === "failed" ? "failed" : service.busy ? "changing mode"
        : mode === "gaming" ? "Gaming" : mode === "watching" ? "Watching" : "Suspended"
    // What the mode does, then which apps it leaves running.
    readonly property string operation: !service || !service.initialized ? "Waiting for the service."
        : mode === "failed" ? "Check the user journal. Click to retry Watching."
        : mode === "gaming" ? "Pauses apps off screen for " + count(service.gamingSeconds, "second", "seconds")
            + ", even while you play.\nSwitching to a paused app resumes it."
        : mode === "watching" ? "Pauses apps after " + count(service.idleMinutes, "minute", "minutes")
            + " without input. Input resumes them."
            + (service.protect === "visible" ? "\nApps on screen keep running."
                : service.protect === "focused" ? "\nThe focused app keeps running." : "")
            + (service.respectInhibitors ? "\nKeep-awake requests and Stay Awake are respected."
                : "\nApp keep-awake requests are overridden.")
        : "Nothing is paused automatically."
    readonly property var alwaysRunning: !available || mode === "suspended" ? []
        : mode === "gaming" ? service.ignore.concat(service.gamingIgnore.filter(a => service.ignore.indexOf(a) < 0))
        : service.ignore
    readonly property string exceptions: !available || mode === "suspended" ? ""
        : (alwaysRunning.length ? "\nAlways running: " + alwaysRunning.join(", ") : "")
            + (service.protectMedia.indexOf("*") >= 0 ? "\nApps playing media keep running."
                : service.protectMedia.length ? "\nKept running while playing media: " + service.protectMedia.join(", ") : "")
    readonly property string pausedNow: !available || mode === "suspended" ? ""
        : paused ? "\nPaused now: " + service.pausedApps.join(", ") + " (" + count(service.pausedProcesses, "process", "processes") + ")"
        : idle ? "\nIdle, nothing paused. The journal lists why." : ""
    // Read when the tooltip or the heatmap opens, never on a timer.
    property double statsNow: 0
    property bool popupOpen: false
    function close() { popupOpen = false }
    function openStats() {
        if (!service) return;
        statsNow = Date.now();
        service.refreshStats();
    }
    // Today and yesterday, each: active and away time, apps paused, longest paused.
    function dayStats(title, s) {
        if (!s.watched) return "";
        let text = "\n" + title + ": active " + Stats.duration(s.active)
            + (s.away ? ", away " + Stats.duration(s.away) : "")
            + (s.pauses ? ", apps paused " + count(s.pauses, "time", "times") : "")
            + (s.gaming ? ", Gaming " + Stats.duration(s.gaming) : "");
        if (s.apps.length)
            text += "\n    Paused longest: " + s.apps.slice(0, 3).map(a => a.name + " " + Stats.duration(a.seconds)).join(", ");
        return text;
    }
    readonly property string todayStats: {
        if (!service || statsNow === 0) return "";
        const days = service.statsDays(statsNow);
        const now = new Date(statsNow);
        const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
        return dayStats("Today", Stats.summary(days[Stats.dayKey(now)]))
            + dayStats("Yesterday", Stats.summary(days[Stats.dayKey(yesterday)]));
    }
    readonly property string tooltip: ("Vampire Slayer: " + label + "\n" + operation + exceptions + pausedNow
        + todayStats
        + "\nClick: Watching → Gaming → Suspended"
        + "\nDouble-click: edit settings" + (clickViews.length ? "\nRight-click: activity heatmap" : "")
        + (service && service.error ? "\n" + service.error : "")).replace(/</g, "‹").replace(/>/g, "›")
    readonly property var hoverViews: service ? service.hoverView : []
    readonly property var clickViews: service ? service.clickView : []
    property bool hoverOpen: false
    // Popup content width that leaves the card's padding, border and a margin.
    function fitWidth(card) {
        return card.availableCardWidth > 0
            ? card.availableCardWidth - 2 * card.padding - 2 * Math.max(1, Style.space(2)) - 2 * Style.space(12)
            : Style.space(640);
    }
    function cardWidth(card, content) {
        return card.fittedContentWidth(content + 2 * card.padding + 2 * Math.max(1, Style.space(2)) + 2 * Style.space(6));
    }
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
        // With hover views set, the hover card below replaces the plain tooltip.
        tooltipText: root.hoverViews.length ? "" : root.tooltip
        onTooltipHoveredChanged: {
            if (tooltipHovered) {
                root.openStats();
                if (root.hoverViews.length && !root.popupOpen) hoverDelay.restart();
            } else {
                hoverDelay.stop();
                hoverClose.restart();
            }
        }
        // WidgetButton registers with Omarchy's bar drag/click routing.
        // Delay a single click so a double-click never changes modes first.
        onPressed: function(buttonCode) {
            if (!root.service) return;
            if (buttonCode === Qt.RightButton) {
                click.stop();
                hoverDelay.stop();
                root.hoverOpen = false;
                if (!root.clickViews.length) return;
                if (!root.popupOpen) root.openStats();
                root.popupOpen = !root.popupOpen;
            }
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
    Connections {
        target: root.service
        function onHeatmapRequested() {
            root.hoverOpen = false;
            if (!root.popupOpen) root.openStats();
            root.popupOpen = !root.popupOpen;
        }
    }
    Timer { id: hoverDelay; interval: 400; onTriggered: root.hoverOpen = true }
    Timer {
        id: hoverClose
        interval: 250
        onTriggered: if (!button.tooltipHovered && !hoverCard.containsMouse) root.hoverOpen = false
    }
    PopupCard {
        id: hoverCard
        anchorItem: root
        bar: root.bar
        owner: root
        triggerMode: "hover"
        open: root.hoverOpen && !root.popupOpen
        contentWidth: root.cardWidth(hoverCard, hoverColumn.width)
        contentHeight: hoverCard.fittedContentHeight(hoverColumn.implicitHeight)
        onContainsMouseChanged: if (!containsMouse) hoverClose.restart()
        Column {
            id: hoverColumn
            x: Style.space(6)
            width: Math.max(hoverText.implicitWidth, hoverMap.width)
            spacing: Style.space(10)
            Text {
                id: hoverText
                textFormat: Text.PlainText
                text: root.tooltip
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
            }
            Heatmap {
                id: hoverMap
                visible: root.hoverOpen
                views: root.hoverViews
                maxWidth: root.fitWidth(hoverCard)
                now: root.statsNow
                days: root.service ? root.service.statsDays(root.statsNow) : ({})
                service: root.service ? root.service.serviceInfo : null
            }
        }
    }
    PopupCard {
        id: popup
        anchorItem: root
        bar: root.bar
        owner: root
        open: root.popupOpen
        contentWidth: root.cardWidth(popup, heatmap.width)
        contentHeight: popup.fittedContentHeight(heatmap.implicitHeight)
        Heatmap {
            id: heatmap
            x: Style.space(6)
            views: root.clickViews
            maxWidth: root.fitWidth(popup)
            now: root.statsNow
            days: root.service ? root.service.statsDays(root.statsNow) : ({})
            service: root.service ? root.service.serviceInfo : null
        }
    }
}
