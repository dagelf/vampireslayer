"""Freeze an app's systemd scope, so every process stops in one step.

Dedicated scopes from vampireslayer-launch always freeze as a unit. Ordinary
app scopes (uwsm's app-*.scope, or one an app made itself) freeze only when
everything inside belongs to the app; otherwise the caller stops processes.
"""
import os
from pathlib import Path
import re
import subprocess
import sys

CGROUP = Path('/sys/fs/cgroup')
PROC = Path('/proc')
DEDICATED = re.compile(r'app-vampireslayer-[0-9a-f-]{36}\.scope|firefox-browser\.scope')
APP_SCOPE = re.compile(r'app-[A-Za-z0-9_.:@\\-]+\.scope')
APP_SLICE = re.compile(r'app(-[A-Za-z0-9_.:@\\-]+)?\.slice')
SCOPE = re.compile(f'{DEDICATED.pattern}|{APP_SCOPE.pattern}')


def app_scope(pid):
    """(path, unit) of the dedicated launch scope holding pid, or None."""
    found = scope_of(pid)
    return found[:2] if found and found[2] else None


def scope_of(pid):
    """(path, unit, dedicated) for pid's app scope, or None."""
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
        if DEDICATED.fullmatch(part):
            return CGROUP.joinpath(*parts[1:index+1]), part, True
    # An ordinary app scope must be the leaf, directly in an app slice.
    if len(parts) >= 2 and APP_SCOPE.fullmatch(parts[-1]) and APP_SLICE.fullmatch(parts[-2]) \
            and 'app.slice' in parts:
        return CGROUP.joinpath(*parts[1:]), parts[-1], False
    return None


def parent_and_exe(pid):
    proc = PROC / str(pid)
    if proc.stat().st_uid != os.getuid():
        raise PermissionError(pid)
    ppid = int((proc / 'stat').read_text().rsplit(')', 1)[1].split()[1])
    try:
        exe = os.readlink(proc / 'exe').removesuffix(' (deleted)')
    except OSError:
        exe = ''
    return ppid, exe


def app_dir(pid):
    try:
        return os.path.dirname(parent_and_exe(pid)[1]) or None
    except (OSError, ValueError, IndexError):
        return None


def reaper(pid):
    """PID 1 or the user's systemd, which adopts orphaned helpers."""
    if pid <= 1:
        return True
    try:
        return (PROC / str(pid) / 'comm').read_text().strip() == 'systemd'
    except OSError:
        return False


def freeze_family(root_pid, pids, freeze, claim=None):
    """True when the scope decision is final: frozen, or refused for a
    dedicated scope, which must never fall back to per-PID SIGSTOP. False
    when the caller should stop processes one by one.

    Membership checks prevent a scope containing another app/ignored family
    being frozen. New children inherit the scope and freeze with it.
    """
    found = scope_of(root_pid)
    if found is None:
        return False
    path, unit, dedicated = found
    scope = (path, unit)
    attempted = False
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
                    if pid in seen or (scope_of(pid) or (None, None))[:2] != scope:
                        return False
                    seen.add(pid)
                    try:
                        parent, exe = parent_and_exe(pid)
                    except (OSError, ValueError, IndexError):
                        return False
                    # A helper the app orphaned (a crash reporter) stays in
                    # its scope and is recognised by living beside the app.
                    if reaper(parent):
                        if dedicated or not exe or os.path.dirname(exe) != app_dir(root_pid):
                            return False
                        break
                    pid = parent
                known.update(seen)
                return True
            if not actual or root_pid not in actual or not all(belongs(pid) for pid in actual):
                if not dedicated:
                    return False
                print(f'Keeping {unit} running: scope contains processes outside this app family',
                      file=sys.stderr)
                freeze = False
            elif any((scope_of(pid) or (None, None))[:2] != scope and (PROC / str(pid)).exists()
                     for pid in pids):
                if not dedicated:
                    return False
                print(f'Keeping {unit} running: app family spans scopes', file=sys.stderr)
                freeze = False
        # The journal handles releasing any earlier freeze on refusal. Never
        # touch a scope that another tool already froze.
        if claim is not None and (not freeze or not claim(path)):
            return True
        attempted = freeze
        result = subprocess.run(['systemctl', '--user', 'freeze' if freeze else 'thaw', unit],
                                capture_output=True, text=True, timeout=10)
        if result.returncode:
            raise RuntimeError(result.stderr.strip())
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        if attempted:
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
