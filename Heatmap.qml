import QtQuick
import qs.Commons
import qs.Commons as Commons
import "stats.js" as Stats

// Activity views, any of "year" (53 weeks x 7 days), "week" (the shown week
// by hour) and "stats" (totals for the shown week). Brighter cells mean more
// time active; the tint shows the mode (accent for Watching, the theme's
// yellow for Gaming) and grows stronger with pauses. Hovering a day in the
// year shows its week; leaving the year returns to the current week.
Column {
    id: root
    property var views: ["year", "week", "stats"]
    property var days: ({})
    property var service: null  // { since, cpu, memory } or null
    property double now: Date.now()
    property real maxWidth: Style.space(640)
    readonly property bool showYear: views.indexOf("year") >= 0
    readonly property bool showWeek: views.indexOf("week") >= 0
    readonly property bool showStats: views.indexOf("stats") >= 0
    readonly property var locale: Qt.locale(Commons.I18n.formatLocale)
    readonly property int firstWeekday: locale.firstDayOfWeek % 7  // 0 is Sunday, as Date.getDay().
    readonly property var today: new Date(now)
    readonly property var thisWeek: weekStart(today)
    readonly property var yearStart: addDays(thisWeek, -52 * 7)
    property var shownWeek: thisWeek
    property string hoverText: ""
    readonly property bool currentWeek: shownWeek.getTime() === thisWeek.getTime()
    readonly property color ink: Commons.Color.popups.text
    readonly property color paper: Commons.Color.popups.background
    readonly property int gap: Math.max(1, Style.space(2))
    readonly property int dayCell: Math.max(4, Math.min(Style.space(10), Math.floor((maxWidth + gap) / 53) - gap))
    readonly property int labelWidth: Style.space(64)
    readonly property int hourCell: Math.max(6, Math.min(Style.space(14),
        Math.floor((maxWidth - labelWidth - Style.space(6) + gap) / 24) - gap))
    readonly property real yearWidth: 53 * (dayCell + gap) - gap
    readonly property real weekWidth: labelWidth + Style.space(6) + 24 * (hourCell + gap) - gap
    readonly property real fullWidth: Math.min(maxWidth, Math.max(showYear ? yearWidth : 0,
        showWeek ? weekWidth : 0, Style.space(300)))

    readonly property var rows: showStats ? weekRows() : []
    width: fullWidth
    spacing: Style.space(8)
    onNowChanged: { shownWeek = weekStart(new Date(now)); hoverText = ""; }

    function addDays(date, n) { return new Date(date.getFullYear(), date.getMonth(), date.getDate() + n); }
    function weekStart(date) { return addDays(date, -((date.getDay() - firstWeekday + 7) % 7)); }
    function dayOf(date) { return days[Stats.dayKey(date)]; }
    function withAlpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a); }
    function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
    function colorFor(look) {
        if (look.empty) return withAlpha(ink, 0.06);
        const base = Qt.tint(paper, withAlpha(ink, 0.10 + 0.75 * look.active));
        const hue = look.gaming ? Commons.Color.warning : Commons.Color.accent;
        return Qt.tint(base, withAlpha(hue, 0.18 + 0.6 * look.tint));
    }
    function dayLook(date) {
        const day = dayOf(date);
        if (!day || date > today) return { empty: true };
        const s = Stats.summary(day);
        return Stats.cell(s.watched, s.away, s.gaming, s.pauses, 12 * 3600);
    }
    function hourLook(date, hour) {
        const day = dayOf(date);
        if (!day || date > today) return { empty: true };
        return Stats.cell(day.watched[hour], day.away[hour], day.gaming[hour], day.pauses[hour], 3600);
    }
    // Shown in place of the legend while the pointer is on a cell.
    function describeDay(date) {
        if (date > today) return "";
        const s = Stats.summary(dayOf(date));
        let text = date.toLocaleDateString(locale, "ddd d MMM yyyy") + ": ";
        if (!s.watched) return text + "Vampire Slayer was not running.";
        text += "active " + Stats.duration(s.active) + ", away " + Stats.duration(s.away)
            + (s.pauses ? ", apps paused " + plural(s.pauses, "time", "times") : "");
        if (s.gaming) text += ", Gaming " + Stats.duration(s.gaming);
        if (s.apps.length)
            text += "\nPaused longest: " + s.apps.slice(0, 4).map(a => a.name + " " + Stats.duration(a.seconds)).join(", ");
        return text;
    }
    function describeHour(date, hour) {
        const start = new Date(date.getFullYear(), date.getMonth(), date.getDate(), hour);
        if (start > today) return "";
        const day = dayOf(date);
        let text = date.toLocaleDateString(locale, "ddd d MMM") + ", " + Stats.pad(hour) + ":00–"
            + Stats.pad((hour + 1) % 24) + ":00: ";
        if (!day || !day.watched[hour]) return text + "Vampire Slayer was not running.";
        const away = day.away[hour], watched = day.watched[hour];
        return text + "active " + Stats.duration(watched - away) + ", away " + Stats.duration(away)
            + (day.pauses[hour] ? ", apps paused " + plural(day.pauses[hour], "time", "times") : "")
            + (day.gaming[hour] ? ", Gaming " + Stats.duration(day.gaming[hour]) : "");
    }
    // Totals for the shown week, as label and value pairs.
    function weekRows() {
        const list = [];
        for (let i = 0; i < 7; i++) list.push(dayOf(addDays(shownWeek, i)));
        const w = Stats.week(list);
        const rows = [];
        const last = addDays(shownWeek, 6);
        rows.push(["Week", (currentWeek ? "This week, " : "")
            + shownWeek.toLocaleDateString(locale, "d MMM") + " – " + last.toLocaleDateString(locale, "d MMM")]);
        if (!w.watched) {
            rows.push(["Running", "Vampire Slayer was not running"]);
        } else {
            rows.push(["Running", Stats.duration(w.watched)]);
            rows.push(["Active", Stats.duration(w.active)]);
            rows.push(["Away", Stats.duration(w.away) + " (" + Math.round(100 * w.away / w.watched) + "%)"]);
            rows.push(["Away periods", w.periods.length ? w.periods.length + ", longest " + Stats.duration(w.longest)
                + ", typical " + Stats.duration(w.median) : "none recorded"]);
            rows.push(["Apps paused", plural(w.pauses, "time", "times")]);
            if (w.gaming) rows.push(["Gaming", Stats.duration(w.gaming)]);
            if (w.apps.length)
                rows.push(["Paused longest", w.apps.slice(0, 3).map(a => a.name + " " + Stats.duration(a.seconds)).join(", ")]);
        }
        if (service && currentWeek)
            rows.push(["Service", "running since " + new Date(service.since * 1000).toLocaleString(locale, "ddd d MMM HH:mm")
                + ", CPU " + Commons.I18n.formatNumber(service.cpu, 1) + " s, memory "
                + Commons.I18n.formatNumber(service.memory, 0) + " MB"]);
        return rows;
    }

    Text {
        visible: root.showYear
        textFormat: Text.PlainText
        text: "Activity, last 12 months"
        color: root.ink
        font.family: Style.font.family
        font.pixelSize: Style.font.subtitle
        font.bold: true
    }

    Grid {
        id: year
        visible: root.showYear
        rows: 7
        flow: Grid.TopToBottom
        spacing: root.gap
        HoverHandler {
            id: yearHover
            onHoveredChanged: if (!hovered) { root.shownWeek = root.thisWeek; root.hoverText = ""; }
        }
        Repeater {
            model: root.showYear ? 53 * 7 : 0
            Rectangle {
                required property int index
                readonly property var date: root.addDays(root.yearStart, index)
                readonly property bool inShownWeek: root.weekStart(date).getTime() === root.shownWeek.getTime()
                width: root.dayCell
                height: root.dayCell
                radius: Math.max(1, width / 5)
                opacity: date > root.today ? 0 : 1
                color: root.colorFor(root.dayLook(date))
                border.width: inShownWeek ? 1 : 0
                border.color: root.ink
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    onEntered: {
                        root.shownWeek = root.weekStart(parent.date);
                        root.hoverText = root.describeDay(parent.date);
                    }
                }
            }
        }
    }

    Column {
        visible: root.showWeek
        spacing: root.gap
        Row {
            spacing: Style.space(6)
            Text {
                width: root.labelWidth
                textFormat: Text.PlainText
                text: root.currentWeek ? "This week" : root.shownWeek.toLocaleDateString(root.locale, "d MMM")
                color: root.ink
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
                font.bold: true
            }
            Row {
                spacing: root.gap
                Repeater {
                    model: 24
                    Text {
                        required property int index
                        width: root.hourCell
                        horizontalAlignment: Text.AlignHCenter
                        textFormat: Text.PlainText
                        text: index % 6 === 0 ? String(index) : ""
                        color: root.ink
                        opacity: 0.7
                        font.family: Style.font.family
                        font.pixelSize: Style.font.caption
                    }
                }
            }
        }
        Row {
            spacing: Style.space(6)
            Column {
                spacing: root.gap
                Repeater {
                    model: 7
                    Text {
                        required property int index
                        width: root.labelWidth
                        height: root.hourCell
                        verticalAlignment: Text.AlignVCenter
                        textFormat: Text.PlainText
                        text: root.addDays(root.shownWeek, index).toLocaleDateString(root.locale, "ddd d")
                        color: root.ink
                        opacity: 0.7
                        font.family: Style.font.family
                        font.pixelSize: Style.font.caption
                    }
                }
            }
            Grid {
                columns: 24
                spacing: root.gap
                HoverHandler {
                    onHoveredChanged: if (!hovered && !yearHover.hovered) root.hoverText = ""
                }
                Repeater {
                    model: root.showWeek ? 7 * 24 : 0
                    Rectangle {
                        required property int index
                        readonly property var date: root.addDays(root.shownWeek, Math.floor(index / 24))
                        readonly property int hour: index % 24
                        width: root.hourCell
                        height: root.hourCell
                        radius: Math.max(1, width / 5)
                        color: root.colorFor(root.hourLook(date, hour))
                        MouseArea {
                            anchors.fill: parent
                            hoverEnabled: true
                            onEntered: root.hoverText = root.describeHour(parent.date, parent.hour)
                        }
                    }
                }
            }
        }
    }


    Grid {
        visible: root.showStats
        columns: 2
        columnSpacing: Style.space(10)
        rowSpacing: Style.space(2)
        Repeater {
            model: root.rows.length * 2
            Text {
                required property int index
                readonly property var row: root.rows[Math.floor(index / 2)]
                readonly property bool isLabel: index % 2 === 0
                width: isLabel ? Style.space(110) : root.fullWidth - Style.space(120)
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                text: row ? row[isLabel ? 0 : 1] : ""
                color: root.ink
                opacity: isLabel ? 0.7 : 1
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
            }
        }
    }

    // The legend, or the hovered cell's numbers in its place. Two lines are
    // kept either way so the card does not change size under the pointer.
    Text {
        visible: root.showYear || root.showWeek
        width: root.fullWidth
        height: Math.ceil(fontInfo.pixelSize * 1.4) * 2
        wrapMode: Text.Wrap
        maximumLineCount: 2
        elide: Text.ElideRight
        textFormat: Text.PlainText
        text: root.hoverText || "Brighter: more time active. Dark: away. Empty: not running.\n"
            + "Tint: the theme colour for Watching, yellow for Gaming; stronger with more apps paused."
        color: root.ink
        opacity: root.hoverText ? 1 : 0.6
        font.family: Style.font.family
        font.pixelSize: root.hoverText ? Style.font.bodySmall : Style.font.caption
    }
}
