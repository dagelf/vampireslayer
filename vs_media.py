"""MPRIS playback snapshots and event stream."""
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

from vs_helpers import lines_from, stop_helper


def start_media():
    backend = Path(__file__).with_name('background-suspend')
    return subprocess.Popen([sys.executable, str(backend), 'media-watch'],
                            stdout=subprocess.PIPE, bufsize=0)


def media_watch():
    """Stream Playing PIDs on changes; isolate D-Bus I/O from input handling."""
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib

    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    daemon = dbus.Interface(bus.get_object('org.freedesktop.DBus', '/org/freedesktop/DBus'),
                            'org.freedesktop.DBus')
    loop = GLib.MainLoop()
    prefix = 'org.mpris.MediaPlayer2.'
    interface = 'org.mpris.MediaPlayer2.Player'
    players = {}
    last = object()
    failed = False
    starting = True

    def publish():
        nonlocal last
        if starting or failed:
            return
        active = (None if any(p['status'] is None for p in players.values()) else
                  sorted({p['pid'] for p in players.values() if p['status'] == 'Playing'}))
        if active != last:
            print(json.dumps(active), flush=True)
            last = active

    def fail(error):
        nonlocal failed
        print(f'Media monitoring failed: {error}', file=sys.stderr, flush=True)
        failed = True
        loop.quit()

    def query(name, player):
        # A later signal/removal must win over an outstanding property query.
        generation = player['generation'] = player['generation'] + 1

        def current():
            return players.get(name) is player and player['generation'] == generation

        def reply(status):
            if current():
                if status not in ('Playing', 'Paused', 'Stopped'):
                    fail(f'Unexpected playback status: {status}')
                    return
                player['status'] = str(status)
                publish()

        def error(exc):
            if current():
                fail(exc)

        obj = bus.get_object(player['owner'], '/org/mpris/MediaPlayer2', introspect=False)
        obj.Get(interface, 'PlaybackStatus', dbus_interface='org.freedesktop.DBus.Properties',
                reply_handler=reply, error_handler=error, timeout=3)

    def owner_changed(name, old, new):
        if not name.startswith(prefix):
            return
        players.pop(name, None)
        if new:
            try:
                pid = int(daemon.GetConnectionUnixProcessID(new, timeout=3))
                player = {'owner': str(new), 'pid': pid, 'status': None, 'generation': 0}
                players[name] = player
                query(name, player)
            except dbus.DBusException as error:
                fail(error)
        publish()

    def properties_changed(iface, changed, invalidated, sender=None):
        if iface != interface:
            return
        for name, player in list(players.items()):
            if player['owner'] != sender:
                continue
            if 'PlaybackStatus' in changed:
                status = str(changed['PlaybackStatus'])
                if status not in ('Playing', 'Paused', 'Stopped'):
                    fail(f'Unexpected playback status: {status}')
                    return
                player['generation'] += 1
                player['status'] = status
            elif 'PlaybackStatus' in invalidated:
                player['status'] = None
                query(name, player)
        publish()

    bus.add_signal_receiver(owner_changed, signal_name='NameOwnerChanged',
                            dbus_interface='org.freedesktop.DBus')
    bus.add_signal_receiver(properties_changed, signal_name='PropertiesChanged',
                            dbus_interface='org.freedesktop.DBus.Properties',
                            path='/org/mpris/MediaPlayer2', sender_keyword='sender')
    bus.call_on_disconnection(lambda _bus: fail('Session bus disconnected'))
    for name in bus.list_names():
        if name.startswith(prefix):
            try:
                owner_changed(name, '', bus.get_name_owner(name))
            except dbus.DBusException as error:
                if error.get_dbus_name() != 'org.freedesktop.DBus.Error.NameHasNoOwner':
                    raise
    starting = False
    publish()
    if not failed:
        loop.run()
    return 1


def media_snapshot():
    """Bounded read-only snapshot for inspect/gaming; watch uses the event stream."""
    process = start_media()
    deadline, buffer = time.monotonic() + 5, b''
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([process.stdout], [], [], left)[0]:
                raise RuntimeError('Media status timed out; no apps suspended')
            buffer, playing = read_media(process.stdout.fileno(), buffer)
            if playing is not None:
                return playing
    finally:
        stop_helper(process)


def read_media(fd, buffer):
    """The newest snapshot wins. A partial last message means playback is unknown."""
    data = os.read(fd, 65536)
    if not data:
        raise RuntimeError('Media watcher ended')
    buffer, lines = lines_from(buffer, data)
    return buffer, None if buffer or not lines else parse_media(lines[-1])


def parse_media(line):
    pids = json.loads(line)
    if pids is not None and (not isinstance(pids, list) or
                            any(type(p) is not int or p <= 0 for p in pids)):
        raise ValueError('Invalid media PID list')
    return None if pids is None else set(pids)
