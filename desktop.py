"""Display attribution and desktop policy checks, with no signals to clients."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def connected_clients(rows):
    """Join both directions of established local streams by socket inode."""
    servers, clients = {}, set()
    for row in rows:
        fields = row.split(None, 4)
        if fields[:2] != ['u_str', 'ESTAB'] or len(fields) != 5:
            continue
        endpoints = fields[4].rsplit(None, 3)
        if len(endpoints) != 4:
            continue
        local, inode, _, peer = endpoints
        if not inode.isdecimal() or not peer.isdecimal() or '0' in (inode, peer):
            continue
        if local == '*':
            clients.add((inode, peer))
        else:
            servers[peer, inode] = local
    return {f'socket:[{pair[0]}]': servers[pair] for pair in clients if pair in servers}


def socket_snapshot():
    rows = subprocess.check_output(['ss', '-xHn'], timeout=2)
    return connected_clients(os.fsdecode(rows).splitlines())


def connections(pid, clients):
    matches = {}
    for fd in (Path('/proc') / str(pid) / 'fd').iterdir():
        try:
            target = os.readlink(fd)
        except FileNotFoundError:
            continue
        if target in clients:
            matches[target] = clients[target]
    return matches


class DesktopSockets:
    """One lazy socket snapshot per transition, only for missing displays."""
    def __init__(self, wayland):
        self.wayland = wayland
        self.clients = None

    def resolve(self, pid):
        if self.clients is None:
            try:
                self.clients = socket_snapshot()
            except (OSError, subprocess.SubprocessError) as error:
                print(f'Display socket lookup unavailable: {error}', file=sys.stderr)
                self.clients = {}
        try:
            peers = connections(pid, self.clients) if self.clients else {}
        except OSError:
            return ''
        displays = set()
        for path in peers.values():
            x = re.fullmatch(r'@?/tmp/\.X11-unix/X([0-9]{1,5})', path)
            if x:
                display = ':' + x[1]
                if self.wayland and display == os.environ.get('DISPLAY'):
                    display = self.wayland
                displays.add(display)
            elif self.wayland and 'wayland:' + path == self.wayland:
                displays.add(self.wayland)
            elif re.fullmatch(r'wayland-[0-9]+', Path(path).name):
                # Another Wayland session must never become a local match.
                displays.add('')
        return displays.pop() if len(displays) == 1 else ''


# Omarchy 4.x registers the idle service's IPC target as "idle". The plugin id
# is kept as a fallback for shells that register it under that name instead.
IDLE_TARGETS = ('idle', 'omarchy.idle')


def omarchy_idle_status():
    """One read of Omarchy's Stay Awake state and ScreenSaver app inhibits.

    Called once per freeze decision, never on a timer: Omarchy publishes no
    change event, and a frozen app cannot take a new inhibit anyway.
    """
    missing = None
    for target in IDLE_TARGETS:
        try:
            raw = subprocess.check_output(['omarchy-shell', target, 'status'],
                                          timeout=2, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError as error:
            missing = error  # Unknown target; try the next name.
            continue
        except (OSError, subprocess.SubprocessError) as error:
            raise RuntimeError('Omarchy idle status unavailable') from error
        try:
            status = json.loads(raw)
        except ValueError as error:
            raise RuntimeError('Omarchy idle status is not JSON') from error
        if (not isinstance(status, dict) or not isinstance(status.get('appInhibitors'), list)
                or type(status.get('stayAwake')) is not bool):
            raise RuntimeError('Omarchy idle status lacks Stay Awake or app inhibitors')
        return status
    raise RuntimeError('Omarchy idle status unavailable') from missing


def inhibitor_apps(status):
    """App identifiers holding ScreenSaver inhibits, as Omarchy reports them."""
    apps = []
    for entry in status['appInhibitors']:
        app = entry.get('app') if isinstance(entry, dict) else entry
        if isinstance(app, str) and app.strip():
            apps.append(app.strip())
    return apps


SHARED_BIN = {Path(p) for p in ('/bin', '/sbin', '/usr/bin', '/usr/sbin', '/usr/local/bin')}


def inhibitor_matches(app, members):
    """Does an inhibitor name belong to this app family?

    Apps name themselves inconsistently: Chrome sends its launcher path
    (/opt/google/chrome/google-chrome, beside the chrome binary), Firefox
    sends "Firefox", portals send an app id such as org.chromium.Chromium.
    """
    path = Path(app)
    names = {path.name.lower(), path.name.rsplit('.', 1)[-1].lower()}
    for proc in members:
        if names & {name.lower() for name in proc.names}:
            return True
        parent = Path(proc.exe).parent
        if path.is_absolute() and path.parent == parent and parent not in SHARED_BIN:
            return True
    return False


def x11_clients(focused=False, display=None):
    """X11 has no workspace event feed here. Protect all managed windows in visible mode."""
    env = {**os.environ, 'LC_ALL': 'C'}
    if display is not None:
        # Only connect to local servers, never to arbitrary process-supplied hosts.
        if not re.fullmatch(r':[0-9]{1,5}', display):
            return None
        env['DISPLAY'] = display

    def query(*args):
        return subprocess.check_output(['xprop', *args], env=env, timeout=1, text=True).strip()

    key = '_NET_ACTIVE_WINDOW' if focused else '_NET_CLIENT_LIST'
    try:
        prefix = key + '(WINDOW): window id #'
        listing = query('-root', key)
        if not listing.startswith(prefix):
            return None
        ids = listing[len(prefix):].strip()
        if not ids and not focused:
            return set()
        windows = ids.split(', ')
        if focused and len(windows) != 1:
            return None
        owners = set()
        for window in windows:
            if not re.fullmatch(r'0x[0-9a-fA-F]{1,8}', window):
                return None
            if int(window, 16) == 0:
                return set() if focused else None
            owner = query('-id', window, '_NET_WM_PID')
            pid = re.fullmatch(r'_NET_WM_PID\(CARDINAL\) = ([1-9][0-9]*)', owner)
            if not pid:
                return None
            owners.add(int(pid[1]))
        return owners
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def hyprctl_json(what):
    return json.loads(subprocess.check_output(['hyprctl', '-j', what], timeout=2))


def focused_clients():
    """The PID owning the focused window, as a set; empty with no focus.
    None when unknown."""
    try:
        if not os.environ.get('WAYLAND_DISPLAY'):
            return x11_clients(focused=True)
        if not os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
            return None
        window = hyprctl_json('activewindow')
        if window == {}:
            return set()
        pid = window.get('pid') if isinstance(window, dict) else None
        return {pid} if type(pid) is int and pid > 0 else None
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def visible_clients():
    """PIDs owning a window you can see now: on a workspace shown on any
    monitor (special workspaces too) or pinned. None when unknown."""
    try:
        if not os.environ.get('WAYLAND_DISPLAY'):
            return x11_clients()
        if not os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
            return None
        monitors, rows = hyprctl_json('monitors'), hyprctl_json('clients')
        if not monitors or not isinstance(monitors, list) or not isinstance(rows, list):
            return None
        shown = set()
        for monitor in monitors:
            if not isinstance(monitor, dict):
                return None
            for key in ('activeWorkspace', 'specialWorkspace'):
                workspace = monitor.get(key)
                name = workspace.get('name') if isinstance(workspace, dict) else None
                if key == 'specialWorkspace' and name == '':
                    continue
                if not isinstance(name, str) or not name.strip():
                    return None
                shown.add(name)
        owners = set()
        for row in rows:
            if not isinstance(row, dict):
                return None
            if row.get('mapped') is False or row.get('hidden') is True:
                continue
            workspace = row.get('workspace')
            name = workspace.get('name') if isinstance(workspace, dict) else None
            if row.get('pinned') is not True and (not isinstance(name, str) or not name.strip()):
                return None
            if row.get('pinned') is True or name in shown:
                pid = row.get('pid')
                if type(pid) is not int or pid <= 0:
                    return None
                owners.add(pid)
        return owners
    except (ValueError, OSError, subprocess.SubprocessError):
        return None
