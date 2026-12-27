"""Shared policy validation and Linux save notifications for Vampire Slayer."""
import ctypes
import os
import struct
import sys
import time
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

CONFIG = Path(__file__).with_name('background-suspend.toml')


def user_config():
    base = os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config'
    return Path(base) / 'vampireslayer' / CONFIG.name


def effective_path(path, fallback):
    if fallback is not None:
        try:
            path.stat()
        except FileNotFoundError:
            return fallback
    return path


PROTECT = ('none', 'focused', 'visible')


@dataclass
class Policy:
    suspend: list
    ignore: list
    protect_media: list
    background_workers: list
    detect_electron: bool = True
    worker_exceptions: bool = False
    icon_style: str = 'banner'
    idle_minutes: int = 1
    # Watching keeps these apps running: none, focused or visible.
    protect: str = 'none'
    # Gaming pauses apps hidden this long, except these, even while you play.
    gaming_seconds: int = 30
    gaming_ignore: list = field(default_factory=list)
    # Extra process discovery and media details. Decisions always go to the log.
    debug: bool = False
    # Off: keyboard/mouse input alone decides idle, and app keep-awake requests
    # are overridden. On: compositor inhibitors pause the idle countdown and,
    # under Omarchy, Stay Awake and ScreenSaver inhibits keep apps running.
    respect_inhibitors: bool = False
    # Hide Hyprland's "not responding" dialog while apps are paused.
    hide_not_responding: bool = True
    restore_dialog_seconds: int = 10
    # Set by --omarchy at run time, never from TOML.
    omarchy: bool = field(default=False, metadata={'runtime': True})

    @property
    def needs_media(self):
        return bool(self.protect_media)


def load_policy(path=CONFIG):
    with Path(path).open('rb') as stream:
        data = tomllib.load(stream)
    if 'suspend_media' in data:
        raise ValueError('Replace suspend_media with protect_media. Use [] to pause even during '
                         'playback or ["*"] to keep every playing app running.')
    if 'protect_visible' in data:
        # Before 1.6.0 a bool; protect also offers the focused app alone.
        if 'protect' in data:
            raise ValueError('Remove protect_visible; protect replaces it')
        if type(data['protect_visible']) is not bool:
            raise ValueError('protect_visible must be true or false')
        data['protect'] = 'visible' if data.pop('protect_visible') else 'none'
        print(f'protect_visible is obsolete; using protect = "{data["protect"]}"', file=sys.stderr)
    if 'gaming' in data:
        # Before 1.4.0 Gaming paused only listed apps; it now pauses all but gaming_ignore.
        print('Ignoring obsolete setting "gaming"; see gaming_ignore', file=sys.stderr)
        del data['gaming']
    allowed = {f.name for f in fields(Policy) if not f.metadata.get('runtime')}
    if data.keys() - allowed:
        raise ValueError(f'Unknown config keys: {sorted(data.keys() - allowed)}')
    for key in ('suspend', 'ignore', 'protect_media', 'background_workers', 'gaming_ignore'):
        if key not in data and key == 'gaming_ignore':
            continue  # Keep the default.
        value = data.get(key, [])
        if not isinstance(value, list) or any(not isinstance(p, str) or not p.strip() for p in value):
            raise ValueError(f'{key} must be a list of nonempty glob patterns')
        data[key] = value
    for key in ('detect_electron', 'worker_exceptions', 'respect_inhibitors', 'hide_not_responding',
                'debug'):
        if key in data and type(data[key]) is not bool:
            raise ValueError(f'{key} must be true or false')
    if data.get('protect', Policy.protect) not in PROTECT:
        raise ValueError('protect must be "none", "focused" or "visible"')
    if 'icon_style' in data and not isinstance(data['icon_style'], str):
        raise ValueError('icon_style must be a string')
    minutes = data.get('idle_minutes', Policy.idle_minutes)
    if type(minutes) is not int or not 1 <= minutes <= 71582:
        raise ValueError('idle_minutes must be an integer between 1 and 71582')
    seconds = data.get('gaming_seconds', Policy.gaming_seconds)
    if type(seconds) is not int or not 0 <= seconds <= 86400:
        raise ValueError('gaming_seconds must be an integer between 0 and 86400')
    delay = data.get('restore_dialog_seconds', Policy.restore_dialog_seconds)
    if type(delay) is not int or not 0 <= delay <= 3600:
        raise ValueError('restore_dialog_seconds must be an integer between 0 and 3600')
    return Policy(**data)


# inotify_event contains a padded, NUL-terminated name after the header.
_EVENT = struct.Struct('iIII')
_CLOSE_WRITE, _MOVED_FROM, _MOVED_TO, _DELETE, _OVERFLOW = 8, 64, 128, 512, 0x4000
_SAVE = _CLOSE_WRITE | _MOVED_TO
_REMOVAL = _MOVED_FROM | _DELETE


class PolicyWatch:
    """Watch parent directories so replacing the TOML never invalidates its watch."""

    def __init__(self, path, fallback=None, read=load_policy, *, log=True):
        self.log = log
        self.path, self.fallback, self.read = path, fallback, read
        self.targets = {}
        self.current = None
        self.deadline = None

    def __enter__(self):
        if self.fallback:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        libc = ctypes.CDLL(None, use_errno=True)
        self.fd = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), 'Cannot monitor Vampire Slayer settings')
        try:
            for path in (self.path, self.fallback):
                if path is None:
                    continue
                wd = libc.inotify_add_watch(self.fd, os.fsencode(path.parent), _SAVE | _REMOVAL)
                if wd < 0:
                    raise OSError(ctypes.get_errno(), 'Cannot watch policy directory', path.parent)
                self.targets[wd, os.fsencode(path.name)] = path
            return self
        except BaseException:
            os.close(self.fd)
            raise

    def __exit__(self, *_):
        os.close(self.fd)

    def fileno(self):
        return self.fd

    def initial(self):
        path = effective_path(self.path, self.fallback)
        self.current = self.read(path)
        return self.current

    def timeout(self):
        if self.deadline is not None:
            return max(0, self.deadline - time.monotonic())
        return None

    def ready(self, events):
        return self.timeout() == 0 or any(key.fileobj is self for key, _ in events)

    def reload(self):
        changed = {}
        while True:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                break
            offset = 0
            while offset < len(data):
                wd, mask, _, size = _EVENT.unpack_from(data, offset)
                offset += _EVENT.size
                name = data[offset:offset + size].rstrip(b'\0')
                offset += size
                if mask & _OVERFLOW:
                    changed.update(dict.fromkeys(self.targets.values(), _OVERFLOW))
                elif (wd, name) in self.targets:
                    changed[self.targets[wd, name]] = mask
        # Editors can rename the old file and save the replacement in a
        # separate batch. Never block input or apply defaults in that gap.
        if self.path in changed:
            if changed[self.path] & _REMOVAL:
                self.deadline = time.monotonic() + .25
                return None
            self.deadline = None
        expired = self.timeout() == 0
        if self.deadline is not None and not expired:
            return None
        if not changed and not expired:
            return None
        self.deadline = None
        path = self.path
        try:
            path = effective_path(self.path, self.fallback)
            if expired and path == self.path and self.path.exists():
                # Recreated but no close-write or move-in yet. The writer may
                # have produced syntactically valid, incomplete TOML.
                return None
            if not expired and self.path not in changed and path not in changed:
                return None
            policy = self.read(path)
        except (OSError, ValueError) as error:
            if self.log:
                print(f'Keeping previous settings. Cannot reload {path}: {error}', file=sys.stderr, flush=True)
            return None
        if policy == self.current:
            return None
        self.current = policy
        if self.log:
            print(f'Reloaded {path} (idle_minutes={policy.idle_minutes}, '
                  f'protect={policy.protect}, protect_media={policy.protect_media!r}, '
                  f'debug={policy.debug})', file=sys.stderr, flush=True)
        return policy
