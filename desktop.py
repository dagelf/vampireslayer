"""Display attribution and desktop policy checks, with no signals to clients."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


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


def idle_allowed():
    """Omarchy's IPC status combines Stay Awake and ScreenSaver inhibits."""
    try:
        raw = subprocess.check_output(['omarchy-shell', 'omarchy.idle', 'status'],
                                      timeout=2, stderr=subprocess.DEVNULL)
        status = json.loads(raw)
        if (not isinstance(status, dict) or not isinstance(status.get('appInhibitors'), list)
                or type(status.get('enabled')) is not bool or type(status.get('stayAwake')) is not bool):
            raise ValueError('Missing Omarchy app inhibitor status')
        return (status.get('enabled') is True
                and status.get('stayAwake') is False
                and status.get('stayAwakeStateLoaded', True) is True
                and status.get('appInhibitors') == [])
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        raise RuntimeError('Omarchy idle status unavailable') from error


def x11_clients():
    def query(*args):
        return subprocess.check_output(['xprop', *args], env={**os.environ, 'LC_ALL': 'C'},
                                       timeout=1, text=True)
    listing = query('-root', '_NET_CLIENT_LIST')
    if '(WINDOW)' not in listing:
        return None
    owners = set()
    for window in re.findall(r'0x[0-9a-fA-F]+', listing):
        match = re.search(r'= ([1-9][0-9]*)$', query('-id', window, '_NET_WM_PID'))
        if not match:
            return None
        owners.add(int(match[1]))
    return owners


def mapped_clients():
    """Protect all workspaces. Missing or ambiguous window ownership vetoes Gaming."""
    try:
        if not os.environ.get('WAYLAND_DISPLAY'):
            return x11_clients()
        if not os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
            return None
        rows = json.loads(subprocess.check_output(['hyprctl', '-j', 'clients'], timeout=2))
        if not isinstance(rows, list):
            return None
        owners = set()
        for row in rows:
            if not isinstance(row, dict):
                return None
            if row.get('mapped') is False:
                continue
            pid = row.get('pid')
            if type(pid) is not int or pid <= 0:
                return None
            owners.add(pid)
        return owners
    except (ValueError, OSError, subprocess.SubprocessError):
        return None
