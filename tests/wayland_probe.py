"""Read-only check of a known app PID against the current Wayland socket.

Run from the desktop as the app's user. Requires Linux and iproute2 (ss).
This diagnostic never prints environment values or process arguments.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desktop import connections, socket_snapshot


def probe(pid, display):
    proc = Path('/proc') / str(pid)
    if proc.stat().st_uid != os.getuid():
        raise ValueError('expected a process owned by the current user')

    def start_time():
        return (proc / 'stat').read_bytes().rsplit(b')', 1)[1].split()[19]

    started = start_time()
    env = (proc / 'environ').read_bytes()
    nonzero = len(env) - env.count(b'\0')
    keys = [key for key in ('DISPLAY', 'WAYLAND_DISPLAY')
            if any(entry.startswith(key.encode() + b'=') for entry in env.split(b'\0'))]
    matches = [peer for peer in connections(pid, socket_snapshot()).values() if peer == display]
    if start_time() != started:
        raise ValueError('process changed during probe')
    print(f'pid={pid} environ_bytes={len(env)} nonzero={nonzero} '
          f'display_keys={",".join(keys) or "none"} wayland_connections={len(matches)}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pid', type=int)
    args = parser.parse_args()
    display = os.environ.get('WAYLAND_DISPLAY')
    if not display or args.pid <= 0:
        parser.error('a positive PID and WAYLAND_DISPLAY are required')
    if not os.path.isabs(display):
        display = os.path.join(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'), display)
    try:
        probe(args.pid, display)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Probe unavailable: {error}\n')
