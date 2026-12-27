"""Discover owned processes and group them by application and desktop."""
import os
import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from app_freezer import app_scope
from desktop import DesktopSockets


def matches(patterns, names):
    return any(fnmatchcase(name.lower(), pattern.lower()) for name in names for pattern in patterns)


@dataclass
class Process:
    pid: int
    ppid: int
    started: int
    argv: tuple
    exe: str
    display: str
    wayland: str = ''
    socket_display: str = ''

    @property
    def scope(self):
        if self.wayland:
            return self.wayland
        # XWayland clients may have only DISPLAY. They still belong to the
        # current Wayland desktop and must never get an independent XInput timer.
        current = wayland_scope(os.environ)
        if current and self.display and self.display == os.environ.get('DISPLAY'):
            return current
        return self.display or self.socket_display

    @property
    def names(self):
        return {Path(self.exe).name, Path(self.argv[0]).name}

    @property
    def worker_names(self):
        # Match individual tokens, never an arbitrary substring of a command.
        return self.names | {Path(arg).name for arg in self.argv[1:]}


def wayland_scope(env):
    name = env.get('WAYLAND_DISPLAY')
    if not name:
        return None
    path = Path(name)
    if not path.is_absolute():
        path = Path(env.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')) / path
    return 'wayland:' + os.path.normpath(path)


def process_snapshot():
    """One owned-process snapshot per transition, including non-browser children."""
    found = {}
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():
            continue
        try:
            if path.stat().st_uid != os.getuid():
                continue
            fields = path.joinpath('stat').read_text(errors='replace').rsplit(')', 1)[1].split()
            if fields[0] in ('Z', 'X'):
                continue
            argv = tuple(os.fsdecode(a) for a in path.joinpath('cmdline').read_bytes().split(b'\0') if a)
            if not argv:
                continue
            # Sandboxed children may hide environ/exe even from the same UID.
            # Keep their PPID membership; only selecting a root needs DISPLAY.
            try:
                env = path.joinpath('environ').read_bytes().split(b'\0')
            except PermissionError:
                env = []
            desktop = {os.fsdecode(k): os.fsdecode(v) for entry in env if b'=' in entry
                       for k, v in [entry.split(b'=', 1)]
                       if k in (b'DISPLAY', b'WAYLAND_DISPLAY', b'XDG_RUNTIME_DIR')}
            display = desktop.get('DISPLAY', '')
            try:
                exe = os.readlink(path / 'exe').removesuffix(' (deleted)')
            except PermissionError:
                exe = argv[0]
            pid = int(path.name)
            found[pid] = Process(pid, int(fields[1]), int(fields[19]), argv, exe, display,
                                 wayland_scope(desktop) or '')
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return found


def electron_bundle(exe):
    directory = Path(exe).parent / 'resources'
    return any((directory / name).is_file() for name in ('app.asar', 'electron.asar'))


def app_families(processes, policy, display=None, skipped=None):
    """Root selection is explicit; all owned descendants belong to that family."""
    candidates, bundles = {}, {}
    sockets = DesktopSockets(wayland_scope(os.environ))
    for pid, proc in processes.items():
        if matches(policy.suspend, proc.names):
            source = 'list'
        elif policy.detect_electron:
            if proc.exe not in bundles:
                bundles[proc.exe] = electron_bundle(proc.exe)
            if not bundles[proc.exe]:
                continue
            source = 'electron bundle'
        else:
            continue
        # A Chromium/Electron helper (--type=renderer, gpu-process...) is never
        # a root: one cut off from its browser would escape the browser's rules.
        if ' --type=' in proc.argv[0] or any(arg.startswith('--type=') for arg in proc.argv[1:]):
            continue
        if not proc.scope:
            proc.socket_display = sockets.resolve(pid)
            if not proc.socket_display:
                if skipped is not None:
                    skipped.append(proc)
                continue
        if display is None or proc.scope == display:
            candidates[pid] = source + (' via socket' if proc.socket_display else '')
    roots = {}

    def root_for(pid):
        chain, seen = [], set()
        cursor = pid
        while cursor in processes and cursor not in roots and cursor not in seen:
            chain.append(cursor)
            seen.add(cursor)
            cursor = processes[cursor].ppid
        root = roots.get(cursor)
        for child in reversed(chain):
            if root is None and child in candidates:
                root = child
            roots[child] = root
        return roots.get(pid)

    families = {}
    for pid in processes:
        root = root_for(pid)
        if root is not None:
            families.setdefault(root, []).append(processes[pid])
    # Dedicated launch scopes are stronger membership evidence than PPID:
    # Firefox's crashhelper deliberately reparents to PID 1. Fold all owned
    # scope members into one family so ignore/media/worker policy covers them.
    scoped = {}
    for root in families:
        scope = app_scope(root)
        if scope is not None:
            scoped.setdefault(scope, []).append(root)
    if scoped:
        members_by_scope = {scope: [] for scope in scoped}
        for pid, proc in processes.items():
            scope = app_scope(pid)
            if scope in members_by_scope:
                members_by_scope[scope].append(proc)
        for scope, group_roots in scoped.items():
            root = min(group_roots, key=lambda pid: (processes[pid].started, pid))
            members = {p.pid: p for p in members_by_scope[scope]}
            for other in group_roots:
                members.update((p.pid, p) for p in families.pop(other))
            families[root] = list(members.values())
    return [(processes[root], members, candidates[root]) for root, members in families.items()]


def app_name(proc):
    """The command name, as ps shows it: chrome, slack, firefox."""
    name = Path(proc.argv[0].split(' ', 1)[0]).name or Path(proc.exe).name
    return re.sub(r'[^a-zA-Z0-9._+@-]', '_', name)[:80] or '?'


def pin(proc):
    """Check start time after opening a pidfd, before signalling the identity."""
    fd = os.pidfd_open(proc.pid)
    try:
        stat_fields = Path(f'/proc/{proc.pid}/stat').read_text(errors='replace').rsplit(')', 1)[1].split()
        if int(stat_fields[19]) != proc.started:
            raise ProcessLookupError('Process identity changed')
        return fd
    except BaseException:
        os.close(fd)
        raise


def own_display(display):
    return display is None or display in (wayland_scope(os.environ), os.environ.get('DISPLAY'))
