"""Track pending stops across watcher exits, independently of app policy."""
import fcntl
import json
import os
import signal
import subprocess
import tempfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from app_freezer import CGROUP, SCOPE


def runtime_dir():
    base = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
    if not base.is_dir():
        base = Path('/tmp')
    path = base / f'vampireslayer-{os.getuid()}'
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if path.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise RuntimeError(f'Unsafe recovery directory: {path}')
    return path


def identity(pid):
    proc = Path('/proc') / str(pid)
    if proc.stat().st_uid != os.getuid():
        raise PermissionError(f'Unexpected owner of PID {pid}')
    fields = (proc / 'stat').read_bytes().rsplit(b')', 1)[1].split()
    return int(fields[19]), fields[0]


def release(record):
    if 'pid' in record:
        pid = record['pid']
        fd = os.pidfd_open(pid)
        try:
            if identity(pid)[0] == record['started']:
                signal.pidfd_send_signal(fd, signal.SIGCONT)
        finally:
            os.close(fd)
    else:
        path = Path(record['scope'])
        if not path.is_relative_to(CGROUP) or '..' in path.parts or not SCOPE.fullmatch(path.name):
            raise ValueError(f'Invalid scope: {path}')
        if path.stat().st_ino == record['inode']:
            try:
                subprocess.run(['systemctl', '--user', 'thaw', path.name], check=True, timeout=5)
            except FileNotFoundError as error:
                raise RuntimeError('systemctl unavailable') from error


class Journal:
    def __init__(self, path):
        self.path = path
        self.boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        self.records = {}
        if path.exists():
            data = json.loads(path.read_bytes())
            if data['boot'] == self.boot:
                self.records = data['records']
        self.activity = None
        self.keep = set()
        self.dirty = False
        # Set by a caller that may stop apps; restoring never depends on it.
        self.hide_not_responding = None  # Resume-only transitions have no policy.

    def save(self):
        with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False) as file:
            json.dump({'boot': self.boot, 'records': self.records}, file)
        os.replace(file.name, self.path)
        self.dirty = False

    def commit(self):
        if self.dirty:
            self.save()

    def track(self, key, display, **record):
        self.keep.add(key)
        if key not in self.records:
            # Publish before signalling so even SIGKILL cannot lose the target.
            self.records[key] = dict(display=display, **record)
            try:
                self.save()
            except BaseException:
                del self.records[key]  # No freeze was attempted.
                raise

    def prepare(self, proc, display, app=''):
        """Record a pending stop without writing; commit() before signalling.

        Returns the record key, or None when the target is gone, reused, or was
        already stopped by someone else (never ours to resume).
        """
        key = f'pid:{proc.pid}:{proc.started}'
        started, state = identity(proc.pid)
        if started != proc.started:
            return None
        if state in (b'T', b't'):
            if key in self.records:
                self.keep.add(key)
            return None
        self.keep.add(key)
        if key not in self.records:
            self.records[key] = {'display': display, 'pid': proc.pid, 'started': started, 'app': app}
            self.dirty = True
        return key

    def discard(self, key):
        if self.records.pop(key, None) is not None:
            self.dirty = True

    def claim_scope(self, path, display, app='', processes=1, expected_inode=None):
        inode = path.stat().st_ino
        if expected_inode is not None and inode != expected_inode:
            return False
        key = f'scope:{path}:{inode}'
        if (path / 'cgroup.freeze').read_text().strip() != '0':
            if key in self.records:
                self.keep.add(key)
            return False
        self.track(key, display, scope=str(path), inode=inode, app=app, processes=processes)
        return key

    def paused_apps(self):
        return {record.get('app') or '?' for record in self.records.values()}

    def report(self):
        counts = Counter()
        for record in self.records.values():
            counts[record.get('app') or '?'] += record.get('processes', 1)
        total = sum(counts.values())
        if self.activity != 'active':
            if counts:
                print('Paused: ' + ', '.join(f'{app} ({counts[app]} processes)'
                                             for app in sorted(counts)), flush=True)
            else:
                print('Nothing to pause', flush=True)
            print(f'Total: {total} processes paused', flush=True)
        status = {'activity': 'paused' if total else self.activity,
                      'pausedApps': sorted(counts), 'pausedProcesses': total}
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False) as file:
                json.dump(status, file)
            os.replace(file.name, self.path.with_name('activity.json'))
        except OSError as error:
            print(f'Could not update bar status: {error}', flush=True)

    def reconcile(self, display):
        errors = []
        changed = False
        resumed = set()
        for key, record in list(self.records.items()):
            if key in self.keep or (display is not None and record['display'] != display):
                continue
            try:
                release(record)
            except (FileNotFoundError, ProcessLookupError):
                pass  # Exited target.
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                errors.append(f'{key}: {error}')
                continue
            resumed.add(record.get('app') or '?')
            del self.records[key]
            changed = True
        if changed or self.dirty:
            self.save()
        # Only apps with nothing left paused count as resumed.
        resumed -= self.paused_apps()
        if resumed:
            print('Resumed: ' + ', '.join(sorted(resumed)), flush=True)
        if self.activity:
            self.report()
        if errors:
            raise RuntimeError('Could not resume ' + ', '.join(errors))


ANR = 'misc:enable_anr_dialog'


def hyprctl(*args):
    if not os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
        return None
    try:
        result = subprocess.run(['hyprctl', *args], capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def anr_dialog():
    """Hyprland's "not responding" dialog setting, or None off Hyprland."""
    try:
        data = json.loads(hyprctl('-j', 'getoption', ANR) or 'null')
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    value = data.get('bool', data.get('int'))
    return bool(value) if isinstance(value, (bool, int)) else None


def set_anr_dialog(enabled):
    value = 'true' if enabled else 'false'
    # Lua configs (0.55+) dropped runtime keywords; older ones lack eval.
    return (hyprctl('eval', f'hl.config({{ misc = {{ enable_anr_dialog = {value} }} }})') == 'ok'
            or hyprctl('keyword', ANR, value) == 'ok')


def quiet_not_responding(directory, paused, hide):
    """Hide Hyprland's dialog while anything is paused, then put back the
    user's setting. The saved setting survives crashes; any later
    transition with nothing paused restores it."""
    saved = directory / 'anr.json'
    instance = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')
    try:
        record = json.loads(saved.read_text())
        if not isinstance(record, dict):
            raise TypeError
    except FileNotFoundError:
        record = None
    except (OSError, ValueError, TypeError):
        record = {}  # Unreadable: nothing trustworthy to restore.
    if record is not None and record.get('instance') != instance:
        if not instance:
            return  # A resume outside Hyprland cannot identify a replacement session.
        # A Hyprland session that has ended took its runtime setting with it.
        saved.unlink(missing_ok=True)
        record = None
    if paused and hide is not False:
        if not hide or record is not None:
            return
        enabled = anr_dialog()
        if enabled is None:
            return
        with tempfile.NamedTemporaryFile(mode='w', dir=directory, delete=False) as file:
            json.dump({'enabled': enabled, 'instance': instance}, file)
        os.replace(file.name, saved)
        if enabled:
            set_anr_dialog(False)
    elif record is not None:
        # Keep the saved setting until it is really back, to retry later.
        if record.get('enabled') is True and not set_anr_dialog(True):
            return
        saved.unlink(missing_ok=True)


@contextmanager
def transition(display):
    directory = runtime_dir()
    with (directory / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        journal = Journal(directory / 'stops.json')
        try:
            yield journal
        except BaseException:
            # Release even on failed freezes, termination or monitoring loss.
            journal.keep.clear()
            raise
        finally:
            try:
                journal.reconcile(display)
            finally:
                quiet_not_responding(directory, bool(journal.records), journal.hide_not_responding)
