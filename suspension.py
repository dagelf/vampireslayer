"""Track pending stops across watcher exits, independently of app policy."""
import fcntl
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from app_freezer import CGROUP, SCOPE
from vs_policy import Policy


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
        self.restore_dialog_seconds = Policy.restore_dialog_seconds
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


def save_dialog(path, record):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as file:
        json.dump(record, file)
    os.replace(file.name, path)


def read_dialog(path):
    try:
        record = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or type(record.get('enabled')) is not bool:
        return None
    delay = record.get('delay', Policy.restore_dialog_seconds)
    if type(delay) is not int or not 0 <= delay <= 3600:
        record['delay'] = Policy.restore_dialog_seconds
    deadline = record.get('restore_at')
    if type(deadline) not in (float, int) or not 0 <= deadline <= time.monotonic() + 3600:
        record.pop('restore_at', None)
        record.pop('scheduled', None)
    return record


def restore_dialog(saved, record):
    if not record['enabled'] or set_anr_dialog(True):
        saved.unlink(missing_ok=True)


def restore_due(directory):
    """A stale timer must never enable the dialog during a new pause."""
    with (directory / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        saved = directory / 'anr.json'
        record = read_dialog(saved)
        if not record or record.get('instance') != os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', ''):
            return
        deadline = record.get('restore_at')
        if deadline is None or time.monotonic() < deadline:
            return
        if not Journal(directory / 'stops.json').records:
            restore_dialog(saved, record)


_local_timers = {}


def cancel_local_timer(directory):
    scheduled = _local_timers.pop(directory, None)
    if scheduled is not None:
        scheduled[1].cancel()


def schedule_restore(directory, deadline):
    """Use a one-shot timer independent of the service being stopped."""
    scheduled = _local_timers.get(directory)
    if scheduled is not None and scheduled[0] == deadline and scheduled[1].is_alive():
        return False
    cancel_local_timer(directory)
    remaining = max(0, deadline - time.monotonic())
    command = ['systemd-run', '--user', '--quiet', '--collect',
               f'--on-active={math.ceil(remaining * 1000)}ms', '--timer-property=AccuracySec=50ms',
               '--setenv=HYPRLAND_INSTANCE_SIGNATURE', '--expand-environment=no']
    if os.environ.get('XDG_RUNTIME_DIR'):
        command.append('--setenv=XDG_RUNTIME_DIR')
    try:
        subprocess.run([*command, sys.executable, str(Path(__file__).resolve()), '--restore-dialog'],
                       check=True, timeout=2, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        # Standalone without a user manager. The foreground watcher stays
        # responsive, and a one-shot resume waits for its own cleanup on exit.
        timer = threading.Timer(max(0, deadline - time.monotonic()), restore_due, (directory,))
        _local_timers[directory] = deadline, timer
        timer.start()
        return False
    return True


def quiet_not_responding(directory, paused, hide, delay):
    """Persist the original preference and the deadline across service restarts."""
    saved = directory / 'anr.json'
    instance = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')
    record = read_dialog(saved)
    if record is not None and record.get('instance') != instance:
        if not instance:
            return  # An invocation outside Hyprland cannot identify a new session.
        saved.unlink(missing_ok=True)
        record = None
    if paused:
        cancel_local_timer(directory)
    if paused and hide is not False:
        if record is None:
            if not hide:
                return
            enabled = anr_dialog()
            if enabled is None:
                return
            save_dialog(saved, {'enabled': enabled, 'instance': instance, 'delay': delay})
            if enabled:
                set_anr_dialog(False)
        elif 'restore_at' in record or (hide and record.get('delay') != delay):
            record.pop('restore_at', None)
            record.pop('scheduled', None)
            if hide:
                record['delay'] = delay
            save_dialog(saved, record)
        return
    if record is None:
        return
    if paused or not record['enabled']:
        # Explicitly disabling hiding mid-pause, or an already disabled dialog.
        restore_dialog(saved, record)
        return
    now = time.monotonic()
    if 'restore_at' not in record:
        record['restore_at'] = now + record.get('delay', Policy.restore_dialog_seconds)
        save_dialog(saved, record)
    if record['restore_at'] <= now:
        restore_dialog(saved, record)
    elif not record.get('scheduled') and schedule_restore(directory, record['restore_at']):
        # An independent systemd timer survives watcher restarts. A local
        # fallback needs rearming if the watcher dies during the grace period.
        record['scheduled'] = True
        save_dialog(saved, record)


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
                quiet_not_responding(directory, bool(journal.records), journal.hide_not_responding,
                                     journal.restore_dialog_seconds)


if __name__ == '__main__' and sys.argv[1:] == ['--restore-dialog']:
    restore_due(runtime_dir())
