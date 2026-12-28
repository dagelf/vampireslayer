"""Activity totals for the bar's heatmap.

Only the long-running watcher records. Between two changes it knows whether
you were away (Watching found the display idle), which mode ran and which apps
were paused, so at each change it adds the elapsed time to per-hour totals and
saves once. Per local hour it keeps seconds watched, away and in Gaming, and
how many apps were newly paused, and per day the length of each away period.
Paused seconds per app are kept for a week.
Time asleep is not counted (CLOCK_MONOTONIC stops then).
"""
import json
import os
import re
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

KEEP_DAYS = 53 * 7
APP_DAYS = 7
MAX_APPS = 64
DAY = re.compile(r'\d{4}-\d{2}-\d{2}')

_mark = None  # (monotonic start, away, paused apps) in the watcher only.
_gaming = False
SERIES = ('watched', 'away', 'gaming', 'pauses')
MAX_PERIODS = 500
_away_for = 0.0  # Seconds of the away period still open.


def stats_path():
    base = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state')
    return base / 'vampireslayer' / 'stats.json'


def begin(gaming=False):
    """Start counting in this process: the watcher has started."""
    global _mark, _gaming, _away_for
    _mark, _gaming, _away_for = (time.monotonic(), False, ()), gaming, 0.0
    touch()


def touch(wall=None):
    """Mark where the open interval starts, so the bar can add it live."""
    path = stats_path()
    data = load(path)
    wall = time.time() if wall is None else wall
    prune(data, datetime.fromtimestamp(wall).date())
    data['updated'] = round(wall)
    try:
        save(path, data)
    except OSError as error:
        print(f'Could not save activity stats: {error}', flush=True)


def record(away, apps):
    """Close the interval since the last change and start a new one."""
    global _mark
    if _mark is None:
        return
    newly = set(apps) - set(_mark[2])
    flush(paused=len(newly), back=_mark[1] and not away)
    _mark = (_mark[0], bool(away), tuple(sorted(apps)))


def finish():
    """Count up to now and stop counting: the watcher is exiting."""
    global _mark
    if _mark is not None:
        flush(back=_mark[1])
    _mark = None
    touch()  # Nothing is open any more; the bar adds nothing live.


def flush(now=None, wall=None, paused=0, back=False):
    """paused: apps newly paused at the end of this interval.
    back: an away period ends here, so record its length."""
    global _mark, _away_for
    if _mark is None:
        return
    now = time.monotonic() if now is None else now
    wall = time.time() if wall is None else wall
    start, away, apps = _mark
    elapsed = min(max(0.0, now - start), KEEP_DAYS * 86400.0)
    _mark = (now, away, apps)
    if away:
        _away_for += elapsed
    period = round(_away_for) if back else 0
    if back:
        _away_for = 0.0
    if elapsed < 1 and not paused and not period:
        return
    path = stats_path()
    data = load(path)
    add(data, wall - elapsed, wall, away, apps, _gaming)
    moment = datetime.fromtimestamp(wall)
    if paused:
        day = data['days'].setdefault(moment.date().isoformat(), empty_day())
        day['pauses'][moment.hour] = min(3600, day['pauses'][moment.hour] + paused)
    if period > 0:
        day = data['days'].setdefault(moment.date().isoformat(), empty_day())
        day.setdefault('periods', []).append(period)
        del day['periods'][:-MAX_PERIODS]
    prune(data, datetime.fromtimestamp(wall).date())
    data['updated'] = round(wall)
    try:
        save(path, data)
    except OSError as error:
        print(f'Could not save activity stats: {error}', flush=True)


def empty_day():
    return {name: [0] * 24 for name in SERIES}


def load(path):
    """Read what is valid; anything malformed starts over for that day."""
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        raw = None
    days = {}
    if isinstance(raw, dict) and isinstance(raw.get('days'), dict):
        for key, day in raw['days'].items():
            if not (isinstance(key, str) and DAY.fullmatch(key) and isinstance(day, dict)):
                continue
            clean = empty_day()
            for name in SERIES:
                values = day.get(name)
                if (isinstance(values, list) and len(values) == 24
                        and all(type(v) in (int, float) and 0 <= v <= 3600 for v in values)):
                    clean[name] = list(values)
            periods = day.get('periods')
            if isinstance(periods, list):
                clean['periods'] = [p for p in periods[-MAX_PERIODS:]
                                    if type(p) is int and 0 < p <= KEEP_DAYS * 86400]
            apps = day.get('apps')
            if isinstance(apps, dict):
                clean['apps'] = {name: seconds for name, seconds in list(apps.items())[:MAX_APPS]
                                 if isinstance(name, str) and 0 < len(name) <= 64
                                 and type(seconds) in (int, float) and 0 <= seconds <= 86400}
            days[key] = clean
    return {'version': 1, 'days': days}


def add(data, start, end, away, apps, gaming=False):
    """Split [start, end) at local hour boundaries."""
    t = start
    while t < end:
        moment = datetime.fromtimestamp(t)
        hour = moment.replace(minute=0, second=0, microsecond=0)
        upto = min(end, (hour + timedelta(hours=1)).timestamp())
        if upto <= t:  # A clock change; move on by a minute.
            upto = min(end, t + 60)
        seconds = upto - t
        day = data['days'].setdefault(moment.date().isoformat(), empty_day())
        day['watched'][moment.hour] = min(3600, day['watched'][moment.hour] + seconds)
        if away:
            day['away'][moment.hour] = min(3600, day['away'][moment.hour] + seconds)
        if gaming:
            day['gaming'][moment.hour] = min(3600, day['gaming'][moment.hour] + seconds)
        if apps:
            totals = day.setdefault('apps', {})
            for app in apps[:MAX_APPS]:
                totals[app] = min(86400, totals.get(app, 0) + seconds)
        t = upto


def prune(data, today):
    oldest = (today - timedelta(days=KEEP_DAYS - 1)).isoformat()
    apps_from = (today - timedelta(days=APP_DAYS - 1)).isoformat()
    for key in list(data['days']):
        if key < oldest or key > today.isoformat():
            del data['days'][key]
        elif key < apps_from:
            data['days'][key].pop('apps', None)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    out = {'version': 1, 'updated': data.get('updated', 0), 'days': {}}
    for key in sorted(data['days']):
        day = data['days'][key]
        entry = {name: [round(v) for v in day[name]] for name in SERIES}
        if day.get('periods'):
            entry['periods'] = [round(p) for p in day['periods']]
        if day.get('apps'):
            entry['apps'] = {app: round(s) for app, s in sorted(day['apps'].items())}
        out['days'][key] = entry
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False, prefix='.stats-') as file:
        json.dump(out, file, separators=(',', ':'))
    os.replace(file.name, path)

