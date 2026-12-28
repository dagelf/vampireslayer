.pragma library
// Reads the watcher's stats.json for the heatmap and the tooltip.
// Days are keyed by local date; each holds 24 hourly values per series.

var SERIES = ["watched", "away", "gaming", "pauses"];
var MAX_TEXT = 2 * 1024 * 1024;

function pad(n) { return n < 10 ? "0" + n : "" + n; }

function dayKey(date) {
    return date.getFullYear() + "-" + pad(date.getMonth() + 1) + "-" + pad(date.getDate());
}

function emptyDay() {
    return { watched: zeros(), away: zeros(), gaming: zeros(), pauses: zeros(), periods: [], apps: {} };
}

function zeros() {
    var out = [];
    for (var i = 0; i < 24; i++) out.push(0);
    return out;
}

// Untrusted file: keep only well-formed numbers and short app names.
function parse(text) {
    var result = { updated: 0, days: {} };
    if (typeof text !== "string" || text.length === 0 || text.length > MAX_TEXT) return result;
    var raw;
    try { raw = JSON.parse(text); } catch (e) { return result; }
    if (!raw || typeof raw !== "object" || !raw.days || typeof raw.days !== "object") return result;
    if (typeof raw.updated === "number" && isFinite(raw.updated)) result.updated = raw.updated;
    var count = 0;
    for (var key in raw.days) {
        if (++count > 400) break;
        if (!/^\d{4}-\d{2}-\d{2}$/.test(key)) continue;
        var src = raw.days[key];
        if (!src || typeof src !== "object") continue;
        var day = emptyDay();
        for (var s = 0; s < SERIES.length; s++) {
            var values = src[SERIES[s]];
            if (!Array.isArray(values) || values.length !== 24) continue;
            for (var h = 0; h < 24; h++) {
                var v = values[h];
                day[SERIES[s]][h] = typeof v === "number" && isFinite(v) ? Math.max(0, Math.min(3600, v)) : 0;
            }
        }
        if (Array.isArray(src.periods)) {
            var periods = src.periods.slice(-500);
            for (var p = 0; p < periods.length; p++)
                if (typeof periods[p] === "number" && periods[p] > 0 && periods[p] < 4e7) day.periods.push(periods[p]);
        }
        if (src.apps && typeof src.apps === "object") {
            var apps = 0;
            for (var app in src.apps) {
                if (++apps > 64) break;
                var secs = src.apps[app];
                if (app.length > 0 && app.length <= 64 && typeof secs === "number" && isFinite(secs) && secs > 0)
                    day.apps[app] = Math.min(86400, secs);
            }
        }
        result.days[key] = day;
    }
    return result;
}

// Add the interval still open in the watcher, from its last save to now.
function withLive(stats, nowMs, live) {
    if (!live || !(stats.updated > 0)) return stats.days;
    var days = {};
    for (var k in stats.days) days[k] = stats.days[k];
    var t = stats.updated * 1000;
    var end = Math.min(nowMs, t + 8 * 86400000);
    var copied = {};
    while (t < end) {
        var d = new Date(t);
        var next = new Date(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours() + 1).getTime();
        if (next <= t) next = t + 60000;
        var upto = Math.min(end, next);
        var secs = (upto - t) / 1000;
        var key = dayKey(d);
        if (!copied[key]) {
            var old = days[key] || emptyDay();
            days[key] = { watched: old.watched.slice(), away: old.away.slice(), gaming: old.gaming.slice(),
                          pauses: old.pauses, periods: old.periods, apps: Object.assign({}, old.apps) };
            copied[key] = true;
        }
        var h = d.getHours(), day = days[key];
        day.watched[h] = Math.min(3600, day.watched[h] + secs);
        if (live.away) day.away[h] = Math.min(3600, day.away[h] + secs);
        if (live.gaming) day.gaming[h] = Math.min(3600, day.gaming[h] + secs);
        for (var i = 0; i < live.apps.length; i++)
            day.apps[live.apps[i]] = Math.min(86400, (day.apps[live.apps[i]] || 0) + secs);
        t = upto;
    }
    return days;
}

function sum(values) {
    var total = 0;
    for (var i = 0; i < values.length; i++) total += values[i];
    return total;
}

function summary(day) {
    if (!day) return { watched: 0, away: 0, active: 0, gaming: 0, pauses: 0, apps: [] };
    var watched = sum(day.watched), away = sum(day.away);
    var apps = [];
    for (var app in day.apps) apps.push({ name: app, seconds: day.apps[app] });
    apps.sort(function(a, b) { return b.seconds - a.seconds; });
    return { watched: watched, away: away, active: Math.max(0, watched - away),
             gaming: sum(day.gaming), pauses: sum(day.pauses), apps: apps };
}

// Totals across several days (missing days are skipped).
function week(list) {
    var out = { watched: 0, away: 0, active: 0, gaming: 0, pauses: 0, periods: [], longest: 0, median: 0, apps: [] };
    var apps = {};
    for (var i = 0; i < list.length; i++) {
        if (!list[i]) continue;
        var s = summary(list[i]);
        out.watched += s.watched; out.away += s.away; out.gaming += s.gaming; out.pauses += s.pauses;
        out.periods = out.periods.concat(list[i].periods || []);
        for (var a = 0; a < s.apps.length; a++) apps[s.apps[a].name] = (apps[s.apps[a].name] || 0) + s.apps[a].seconds;
    }
    out.active = Math.max(0, out.watched - out.away);
    var sorted = out.periods.slice().sort(function(x, y) { return x - y; });
    if (sorted.length) {
        out.longest = sorted[sorted.length - 1];
        out.median = sorted[Math.floor(sorted.length / 2)];
    }
    for (var name in apps) out.apps.push({ name: name, seconds: apps[name] });
    out.apps.sort(function(x, y) { return y.seconds - x.seconds; });
    return out;
}

function duration(seconds) {
    var minutes = Math.round(seconds / 60);
    if (minutes < 1) return seconds > 0 ? "<1 min" : "0 min";
    var h = Math.floor(minutes / 60), m = minutes % 60;
    return h ? (m ? h + " h " + m + " min" : h + " h") : m + " min";
}

// One cell's look: brightness from time active, a hue from the mode, and
// the hue's strength from how many apps were paused.
function cell(watched, away, gaming, pauses, scale) {
    if (!(watched > 0)) return { empty: true };
    return {
        empty: false,
        active: Math.max(0, Math.min(1, (watched - away) / scale)),
        gaming: gaming / watched > 0.5,
        tint: Math.min(1, pauses / 6)
    };
}
