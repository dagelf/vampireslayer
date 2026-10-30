"""Freeze only dedicated app scopes created by vampireslayer-launch."""
import os
from pathlib import Path
import re
import subprocess
import sys

CGROUP = Path('/sys/fs/cgroup')
PROC = Path('/proc')
SCOPE = re.compile(r'app-vampireslayer-[0-9a-f-]{36}\.scope|firefox-browser\.scope')


def app_scope(pid):
    try:
        group = next(line[3:] for line in (PROC / str(pid) / 'cgroup').read_text().splitlines()
                     if line.startswith('0::'))
    except (OSError, StopIteration):
        return None
    parts = Path(group).parts
    # Never operate on a shared login session, user manager or arbitrary unit.
    if f'user@{os.getuid()}.service' not in parts:
        return None
    for index, part in enumerate(parts):
        if SCOPE.fullmatch(part):
            return CGROUP.joinpath(*parts[1:index+1]), part
    return None


def freeze_family(root_pid, pids, freeze):
    """Return True for a managed scope, including when freezing is refused.

    A managed app must never silently fall back to per-PID SIGSTOP. Membership
    checks prevent a scope containing another app/ignored family being frozen.
    New children inherit the scope and participate in the kernel freeze.
    """
    scope = app_scope(root_pid)
    if scope is None:
        return False
    path, unit = scope
    try:
        if freeze:
            actual = set()
            for file in path.rglob('cgroup.procs'):
                actual.update(int(pid) for pid in file.read_text().split())
            known = set(pids)
            # Forks can occur after the policy snapshot. Prove ancestry for new
            # members instead of rejecting legitimate newly spawned children.
            def belongs(pid):
                seen = set()
                while pid not in known:
                    if pid in seen or app_scope(pid) != scope:
                        return False
                    seen.add(pid)
                    try:
                        proc = PROC / str(pid)
                        if proc.stat().st_uid != os.getuid():
                            return False
                        pid = int((proc / 'stat').read_text().rsplit(')', 1)[1].split()[1])
                    except (OSError, ValueError, IndexError):
                        return False
                known.update(seen)
                return True
            if not actual or root_pid not in actual or not all(belongs(pid) for pid in actual):
                print(f'Keeping {unit} running: scope contains processes outside this app family',
                      file=sys.stderr)
                freeze = False
            elif any(app_scope(pid) != scope and (PROC / str(pid)).exists() for pid in pids):
                print(f'Keeping {unit} running: app family spans scopes', file=sys.stderr)
                freeze = False
        result = subprocess.run(['systemctl', '--user', 'freeze' if freeze else 'thaw', unit],
                                capture_output=True, text=True, timeout=10)
        if result.returncode:
            raise RuntimeError(result.stderr.strip())
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        if freeze:
            # A timed-out freeze may still complete; explicitly cancel it.
            subprocess.run(['systemctl', '--user', 'thaw', unit], capture_output=True, timeout=10)
        raise RuntimeError(f'Cannot {"freeze" if freeze else "thaw"} {unit}: {error}') from error
    return True


def scope_members(pid):
    """A launch scope retains helpers even after they reparent to PID 1."""
    scope = app_scope(pid)
    if scope is None:
        return set()
    return {int(member) for file in scope[0].rglob('cgroup.procs')
            for member in file.read_text().split()}


def thaw_scopes():
    """Recovery also reaches frozen helpers whose browser root has exited."""
    try:
        result = subprocess.run(['systemctl', '--user', 'list-units', '--plain', '--no-legend',
                                 'app-vampireslayer-*.scope', 'firefox-browser.scope'],
                                capture_output=True, text=True, timeout=10)
    except FileNotFoundError:
        return  # The signal backend also supports desktops without systemd.
    if result.returncode:
        return  # No reachable user manager means no scopes to recover here.
    units = [line.split()[0] for line in result.stdout.splitlines()
             if line.split() and SCOPE.fullmatch(line.split()[0])]
    if units:
        subprocess.run(['systemctl', '--user', 'thaw', *units], check=True,
                       capture_output=True, text=True, timeout=10)
