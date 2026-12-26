"""Track pending stops across watcher exits, independently of app policy."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile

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
        self.keep = set()
        self.dirty = False

    def save(self):
        with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False) as file:
            json.dump(dict(boot=self.boot, records=self.records), file)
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
            self.save()

    def prepare(self, proc, display):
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
            self.records[key] = dict(display=display, pid=proc.pid, started=started)
            self.dirty = True
        return key

    def discard(self, key):
        if self.records.pop(key, None) is not None:
            self.dirty = True

    def stop(self, proc, fd, display):
        key = self.prepare(proc, display)
        if key is None:
            return
        self.commit()
        try:
            signal.pidfd_send_signal(fd, signal.SIGSTOP)
        except OSError:
            self.discard(key)
            self.commit()
            raise

    def claim_scope(self, path, display):
        inode = path.stat().st_ino
        key = f'scope:{path}:{inode}'
        if (path / 'cgroup.freeze').read_text().strip() != '0':
            if key in self.records:
                self.keep.add(key)
            return False
        self.track(key, display, scope=str(path), inode=inode)
        return True

    def reconcile(self, display):
        errors = []
        changed = False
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
            del self.records[key]
            changed = True
        if changed:
            self.save()
        if errors:
            raise RuntimeError('Could not resume ' + ', '.join(errors))


@contextmanager
def transition(display):
    directory = runtime_dir()
    with (directory / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        journal = Journal(directory / 'stops.json')
        yield journal
        journal.reconcile(display)
