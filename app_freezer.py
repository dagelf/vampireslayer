"""Freeze an app's systemd scope, so every process stops in one step.

Dedicated scopes from vampireslayer-launch always freeze as a unit. Ordinary
app scopes (uwsm's app-*.scope, or one an app made itself) freeze only when
everything inside belongs to the app; otherwise the caller stops processes.
"""
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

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


def scope_of(pid, *, strict=False):
    """(path, unit, dedicated) for pid's app scope, or None."""
    try:
        group = next(line[3:] for line in (PROC / str(pid) / 'cgroup').read_text().splitlines()
                     if line.startswith('0::'))
    except StopIteration:
        return None
    except OSError:
        if strict:
            raise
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


class UnsafeScope(Exception):
    """A managed scope cannot be safely frozen or split."""


@dataclass(frozen=True)
class Scope:
    path: Path
    inode: int
    root: int
    members: frozenset

    def valid(self, verified=None):
        """Every live member must have passed the same family policy."""
        if self.path.stat().st_ino != self.inode:
            return False
        actual = set()
        # Walk explicitly so a permissions error cannot silently hide a subtree.
        def fail(error):
            raise error

        for directory, _, files in os.walk(self.path, onerror=fail):
            if 'cgroup.procs' in files:
                actual.update(map(int, (Path(directory) / 'cgroup.procs').read_text().split()))
        if self.root not in actual or not actual <= self.members:
            return False
        if verified is not None and not actual <= verified:
            return False
        return all(not (PROC / str(pid)).exists() for pid in self.members - actual)

    def freeze(self):
        # The caller owns rollback via the recovery journal, even on timeout.
        try:
            subprocess.run(['systemctl', '--user', 'freeze', self.path.name],
                           capture_output=True, text=True, timeout=10, check=True)
        except (OSError, subprocess.SubprocessError) as error:
            raise RuntimeError(f'Cannot freeze {self.path.name}: {error}') from error


def inspect_scope(root, pids):
    """Return a verified scope, or None for per-PID suspension."""
    found = scope_of(root, strict=True)
    if found is None:
        return None
    path, unit, dedicated = found
    scope = Scope(path, path.stat().st_ino, root, frozenset(pids))
    if scope.valid() and all((scope_of(pid) or (None,))[0] == path
                             or not (PROC / str(pid)).exists() for pid in scope.members):
        return scope
    if dedicated:
        raise UnsafeScope(f'{unit} membership changed or family spans scopes')
    return None
