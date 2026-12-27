"""Event-driven Watching and Gaming sessions."""
import ctypes
import os
import re
import select
import selectors
import signal
import socket
import stat
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

from desktop import omarchy_idle_status, visible_clients
from vs_engine import View, app_signal
from vs_helpers import stop_helper
from vs_media import parse_media, start_media
from vs_policy import load_policy
from vs_processes import pin, wayland_scope

XSOCKETS = Path('/tmp/.X11-unix')


class Workers:
    """Keep one pidfd per exempt worker until exit or a policy change."""
    def __init__(self, selector):
        self.selector = selector
        self.fds = {}

    def watch(self, proc):
        identity = (proc.pid, proc.started)
        if identity in self.fds:
            return
        try:
            fd = pin(proc)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            return
        self.fds[identity] = fd
        self.selector.register(fd, selectors.EVENT_READ, ('worker', identity))

    def remove(self, identity):
        fd = self.fds.pop(identity)
        try:
            self.selector.unregister(fd)
        finally:
            os.close(fd)

    def clear(self):
        for identity in list(self.fds):
            self.remove(identity)


class Idle:
    """Own the deadline and paused state; only transitions send signals."""
    def __init__(self, seconds, send=app_signal, clock=time.monotonic, label='Apps'):
        self.seconds, self.send, self.clock = seconds, send, clock
        self.label = label
        self.last_input = clock()
        self.paused = False

    def activity(self):
        self.last_input = self.clock()
        self.resume()

    def resume(self):
        if self.paused:
            self.paused = False
            print(f'{self.label}: active', flush=True)
            self.send('SIGCONT')

    def timeout(self):
        return None if self.paused else max(0, self.seconds - (self.clock() - self.last_input))

    def expire(self):
        if not self.paused and self.timeout() == 0:
            self.paused = True  # Cleanup must resume even if signalling fails.
            print(f'{self.label}: idle after {self.seconds:g}s', flush=True)
            self.send('SIGSTOP')

    def media_changed(self):
        if self.paused:
            self.send('SIGSTOP')  # Reconcile exemptions without resetting input time.


class Session:
    """One X server connection owns one display's idle state."""
    def __init__(self, display, identity, seconds, playing, send):
        self.display, self.identity = display, identity
        self.idle = Idle(seconds, lambda name: send(name, display, playing), label=f'Apps on {display}')
        self.buffer, self.xtest, self.raw = b'', set(), False
        self.ready = False
        self.process = subprocess.Popen(
            ['stdbuf', '-oL', 'xinput', 'test-xi2', '--root'], stdout=subprocess.PIPE,
            env={**os.environ, 'DISPLAY': display, 'LC_ALL': 'C'})

    def feed(self, data):
        self.buffer += data
        lines = self.buffer.split(b'\n')
        self.buffer = lines.pop()
        if len(self.buffer) > 65536:
            raise ValueError('Oversized XInput event line')
        active = False
        for raw in lines:
            line = raw.decode('utf-8', errors='replace').strip()
            device = re.search(r'\bid=(\d+)', line)
            if device:
                self.ready = True
                if 'XTEST' in line:
                    self.xtest.add(int(device[1]))
            elif line.startswith('EVENT type '):
                self.raw = bool(re.search(r'\(Raw(?:Key|Button|Motion|Touch)', line))
            elif self.raw and line.startswith('device:'):
                source = re.fullmatch(r'device:\s+\d+\s+\((\d+)\)', line)
                active |= source is not None and int(source[1]) not in self.xtest
                self.raw = False
        if active:
            self.idle.activity()  # Once per received batch, without storing input.

    def close(self):
        try:
            self.idle.activity()  # A lost connection must leave this browser usable.
        finally:
            if not self.process.stdout.closed:
                stop_helper(self.process)


class CompositorIdle(Idle):
    """The compositor, not a local timer, owns Wayland inactivity."""
    inactive = False

    def activity(self):
        self.inactive = False
        super().activity()

    def timeout(self):
        return 0 if self.inactive and not self.paused else None


class WaylandSession(Session):
    def __init__(self, display, identity, seconds, playing, send, respect_inhibitors=False):
        self.display, self.identity = display, identity
        # After 'idle', the helper's next line can only be 'active': any
        # pending output means the user is back, so a pause in progress stops.
        def interrupted():
            stream = self.process.stdout
            return not stream.closed and bool(select.select([stream], [], [], 0)[0])
        self.idle = CompositorIdle(seconds, lambda name: send(name, display, playing, interrupted),
                                   label=f'Apps on {display}')
        self.ready, self.buffer = False, b''
        self.process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name('wayland_idle.py')),
             display.removeprefix('wayland:'), str(round(seconds * 1000)),
             *(['inhibitors'] if respect_inhibitors else [])], stdout=subprocess.PIPE)

    def feed(self, data):
        self.buffer += data
        lines = self.buffer.split(b'\n')
        self.buffer = lines.pop()
        if len(self.buffer) > 64:
            raise ValueError('Oversized Wayland idle event')
        for line in lines:
            if line == b'active':
                self.idle.activity()
            elif line == b'idle':
                self.idle.inactive = True
            else:
                raise ValueError('Invalid Wayland idle event')
            self.ready = True


def displays():
    found = {}
    for path in XSOCKETS.glob('X*'):
        match = re.fullmatch(r'X([0-9]{1,5})', path.name)
        try:
            if match:
                info = path.stat()
                if stat.S_ISSOCK(info.st_mode):
                    found[f':{match[1]}'] = (info.st_dev, info.st_ino)
        except FileNotFoundError:
            pass
    return found


def watch(seconds, policy=None, omarchy=False, config=None):
    policy = policy if policy is not None else load_policy()
    policy.omarchy = policy.omarchy or omarchy
    omarchy = policy.omarchy
    sessions = {}
    playing = set()
    media = None
    media_ready = not policy.needs_media
    media_buffer = b''
    retry_media = set()
    wayland = wayland_scope(os.environ)
    if omarchy and not wayland:
        raise RuntimeError('Omarchy requires a Wayland session')
    if wayland:
        path = Path(wayland.removeprefix('wayland:'))
        if not path.exists() or not stat.S_ISSOCK(path.stat().st_mode):
            raise RuntimeError(f'WAYLAND_DISPLAY does not identify a live socket: {path}')
    libc = ctypes.CDLL(None, use_errno=True)
    notify = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if notify < 0:
        raise OSError(ctypes.get_errno(), 'inotify_init1')
    try:
        # Session creation/removal/rename. No timer polls for new displays.
        if XSOCKETS.exists():
            if libc.inotify_add_watch(notify, os.fsencode(XSOCKETS), 0x100 | 0x200 | 0x80 | 0x40) < 0:
                raise OSError(ctypes.get_errno(), 'Cannot watch X display sockets')
        elif not wayland:
            raise RuntimeError('No X11 sockets or WAYLAND_DISPLAY; start from your graphical session')
        with selectors.DefaultSelector() as selector, ExitStack() as cleanup:
            workers = Workers(selector)
            cleanup.callback(workers.clear)
            selector.register(notify, selectors.EVENT_READ)
            if config:
                selector.register(config, selectors.EVENT_READ)
            # Recover before checking external services.
            app_signal('SIGCONT', policy=policy)
            if omarchy and policy.respect_inhibitors:
                omarchy_idle_status()  # An unsupported status API must surface at startup.
            if policy.needs_media:
                media = start_media()
                selector.register(media.stdout, selectors.EVENT_READ, 'media')

            def send(name, display, playing, interrupted=None):
                def pending():
                    if interrupted is not None and interrupted():
                        return True
                    if media and select.select([media.stdout], [], [], 0)[0]:
                        retry_media.add(display)
                        return True
                    return False

                app_signal(name, display, playing if media_ready else None, policy, workers.watch,
                           interrupted=pending if interrupted or media else None)

            def disconnect(session):
                if not session.process.stdout.closed:
                    selector.unregister(session.process.stdout)
                session.close()

            def refresh():
                current = {} if omarchy else displays()
                if wayland:
                    current.pop(os.environ.get('DISPLAY'), None)
                    try:
                        info = Path(wayland.removeprefix('wayland:')).stat()
                        if stat.S_ISSOCK(info.st_mode):
                            current[wayland] = (info.st_dev, info.st_ino)
                    except FileNotFoundError:
                        pass
                for display, session in list(sessions.items()):
                    if current.get(display) != session.identity:
                        disconnect(session)
                        del sessions[display]
                        if display == wayland and display not in current:
                            raise RuntimeError('Wayland socket disappeared')
                for display, identity in current.items():
                    if display not in sessions:
                        session_type = WaylandSession if display == wayland else Session
                        if session_type is WaylandSession:
                            session = session_type(display, identity, seconds, playing, send,
                                                   policy.respect_inhibitors)
                        else:
                            session = session_type(display, identity, seconds, playing, send)
                        sessions[display] = session
                        selector.register(session.process.stdout, selectors.EVENT_READ, session)
                        print(f'Watching display {display}', flush=True)

            refresh()
            while True:
                live = [s for s in sessions.values() if s.ready and not s.process.stdout.closed]
                deadlines = [timeout for s in live
                             if (timeout := s.idle.timeout()) is not None]
                if config and config.deadline is not None:
                    deadlines.append(config.timeout())
                ready = selector.select(min(deadlines, default=None))
                if config and config.ready(ready):
                    updated = config.reload()
                    if updated is not None:
                        # Only changes to helper subscriptions need a fresh session.
                        if (updated.idle_minutes != policy.idle_minutes or
                                updated.respect_inhibitors != policy.respect_inhibitors or
                                updated.needs_media != policy.needs_media):
                            return updated
                        policy = updated
                        workers.clear()
                        for session in live:
                            session.idle.media_changed()
                    continue  # Discard stale worker events. Input remains readable.
                if any(key.fd == notify for key, _ in ready):
                    os.read(notify, 65536)
                    refresh()
                    continue  # Discard events from replaced server connections.
                for key, _ in ready:
                    if isinstance(key.data, tuple) and key.data[0] == 'worker':
                        workers.remove(key.data[1])
                        for session in live:
                            if not session.process.stdout.closed:
                                session.idle.media_changed()
                        continue
                    if key.data == 'media':
                        data = os.read(key.fd, 65536)
                        if not data:
                            raise RuntimeError('Media watcher ended; automatic suspension disabled')
                        media_buffer += data
                        lines = media_buffer.split(b'\n')
                        media_buffer = lines.pop()
                        if len(media_buffer) > 65536:
                            raise ValueError('Oversized media update')
                        if lines:
                            pids = parse_media(lines[-1])
                            # An unknown snapshot protects only selected media apps.
                            changed = media_ready != (pids is not None) or playing != set(pids or ())
                            playing.clear()
                            playing.update(pids or ())
                            media_ready = pids is not None
                            if changed or retry_media:
                                retry_media.clear()
                                if policy.debug:
                                    print(f'Media-playing app PIDs: {pids}', flush=True)
                                for session in live:
                                    if not session.process.stdout.closed:
                                        session.idle.media_changed()
                        continue
                    session = key.data
                    try:
                        data = os.read(key.fd, 65536)
                        if not data:
                            raise EOFError('Desktop idle connection ended')
                        session.feed(data)
                    except (OSError, EOFError, ValueError) as error:
                        disconnect(session)
                        if session.display == wayland or not any(
                                not other.process.stdout.closed for other in sessions.values()):
                            raise RuntimeError(f'{session.display}: idle monitoring lost') from error
                        print(f'{session.display}: {error}; resumed.', flush=True)
                for session in live:
                    if not session.process.stdout.closed:
                        session.idle.expire()
    finally:
        with ExitStack() as cleanup:
            cleanup.callback(os.close, notify)
            if media is not None:
                cleanup.callback(stop_helper, media)
            for session in sessions.values():
                cleanup.callback(session.close)


def gaming_display():
    display = wayland_scope(os.environ) or os.environ.get('DISPLAY')
    if not display:
        raise RuntimeError('Gaming requires a local display')
    return display


def gaming_apply(policy, playing, display, view, force=False, *, worker_watch=None, interrupted=None):
    """Pause apps off screen for gaming_seconds; resume any back on screen.

    Returns when to decide again (a monotonic time), or None. Skips the
    process scan when neither windows, media nor a deadline changed."""
    visible = visible_clients()
    if visible is None:
        # Never pause without knowing what is on screen.
        raise RuntimeError('Gaming cannot tell which windows are on screen')
    view.now = time.monotonic()
    due = view.next_deadline is not None and view.next_deadline <= view.now
    current = (frozenset(visible), None if playing is None else frozenset(playing))
    if force or due or current != getattr(view, 'last', None):
        view.visible, view.last, view.next_deadline = visible, current, None
        app_signal('SIGSTOP', display, playing, policy, view=view, worker_watch=worker_watch,
                   interrupted=interrupted)
    return view.next_deadline


# Hyprland events that can change which windows are on screen.
WINDOW_EVENTS = {b'openwindow', b'closewindow', b'minimized', b'pin',
                 b'movewindow', b'movewindowv2', b'workspace', b'workspacev2',
                 b'focusedmon', b'focusedmonv2', b'activespecial', b'activespecialv2',
                 b'moveworkspace', b'moveworkspacev2', b'monitoradded', b'monitoraddedv2',
                 b'monitorremoved', b'monitorremovedv2', b'changefloatingmode'}


def hyprland_events():
    """Connect to Hyprland's event socket, or None outside Hyprland."""
    signature = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE')
    if not signature or '/' in signature:
        return None
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
    for base in (runtime / 'hypr', Path('/tmp/hypr')):
        path = base / signature / '.socket2.sock'
        if path.exists():
            connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                connection.connect(str(path))
            except OSError:
                connection.close()
                raise
            return connection
    raise RuntimeError('Hyprland event socket not found')


def lines_from(buffer, data, limit=65536):
    buffer += data
    lines = buffer.split(b'\n')
    buffer = lines.pop()
    if len(buffer) > limit:
        raise ValueError('Oversized event line')
    return buffer, lines


def gaming_watch(policy, omarchy=False, config=None):
    """Decide on media and window events, and at the one moment the next
    hidden app becomes due. Nothing is polled.

    Outside Hyprland, window changes have no event source: Gaming then
    decides on entry, on media changes and at deadlines only.
    """
    policy.omarchy = policy.omarchy or omarchy
    display = gaming_display()
    view = View(gaming=True, delay=policy.gaming_seconds)
    media = events = None
    try:
        with selectors.DefaultSelector() as selector, ExitStack() as cleanup:
            workers = Workers(selector)
            cleanup.callback(workers.clear)
            if policy.needs_media:
                media = start_media()
                selector.register(media.stdout, selectors.EVENT_READ, 'media')
            if config:
                selector.register(config, selectors.EVENT_READ)
            events = hyprland_events()
            if events is not None:
                selector.register(events, selectors.EVENT_READ, 'windows')
            playing = None if media else set()
            streams = [stream for stream in (events, media.stdout if media else None) if stream]
            retry = False

            def pending():
                nonlocal retry
                retry = bool(streams and select.select(streams, [], [], 0)[0])
                return retry

            def decide(force):
                nonlocal retry
                retry = False
                return gaming_apply(policy, playing, display, view, force=force,
                                    worker_watch=workers.watch, interrupted=pending)

            deadline = decide(True)
            buffers = {'media': b'', 'windows': b''}
            while True:
                if not selector.get_map() and deadline is None:
                    while True:  # Nothing can change the decision; wait for stop.
                        signal.pause()
                timeout = None if deadline is None else max(0, deadline - time.monotonic())
                if config and config.deadline is not None:
                    timeout = min(timeout, config.timeout()) if timeout is not None else config.timeout()
                ready = selector.select(timeout)
                if config and config.ready(ready):
                    updated = config.reload()
                    if updated is not None:
                        if updated.needs_media != policy.needs_media:
                            return updated
                        policy = updated
                        view.delay = policy.gaming_seconds
                        workers.clear()
                        deadline = decide(True)
                    continue
                changed = deadline is not None and deadline <= time.monotonic()
                membership_changed = retry
                for key, _ in ready:
                    if isinstance(key.data, tuple):
                        workers.remove(key.data[1])
                        membership_changed = True
                    elif key.data == 'media':
                        data = os.read(key.fd, 65536)
                        if not data:
                            raise RuntimeError('Media watcher ended; gaming mode released')
                        buffers['media'], lines = lines_from(buffers['media'], data)
                        if lines:
                            pids = parse_media(lines[-1])
                            playing = None if pids is None else set(pids)
                            changed = True
                    else:
                        data = events.recv(65536)
                        if not data:
                            raise RuntimeError('Hyprland event socket closed; gaming mode released')
                        buffers['windows'], lines = lines_from(buffers['windows'], data)
                        kinds = {line.split(b'>>', 1)[0] for line in lines}
                        membership_changed |= bool(kinds & {b'openwindow', b'closewindow'})
                        changed |= bool(kinds & WINDOW_EVENTS)
                if changed or membership_changed:
                    deadline = decide(membership_changed)
    finally:
        with ExitStack() as cleanup:
            if events is not None:
                cleanup.callback(events.close)
            if media is not None:
                cleanup.callback(stop_helper, media)
            app_signal('SIGCONT', display)
