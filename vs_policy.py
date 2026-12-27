"""Shared policy validation and Linux save notifications for Vampire Slayer."""
import ctypes
from dataclasses import dataclass, field, fields
import os
from pathlib import Path
import struct
import sys
import tomllib

CONFIG = Path(__file__).with_name('background-suspend.toml')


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
    protect_visible: bool = False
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
                'protect_visible', 'debug'):
        if key in data and type(data[key]) is not bool:
            raise ValueError(f'{key} must be true or false')
    if 'icon_style' in data and not isinstance(data['icon_style'], str):
        raise ValueError('icon_style must be a string')
    minutes = data.get('idle_minutes', 1)
    if type(minutes) is not int or not 1 <= minutes <= 71582:
        raise ValueError('idle_minutes must be an integer between 1 and 71582')
    seconds = data.get('gaming_seconds', 30)
    if type(seconds) is not int or not 0 <= seconds <= 86400:
        raise ValueError('gaming_seconds must be an integer between 0 and 86400')
    return Policy(**data)


# inotify_event contains a padded, NUL-terminated name after the header.
_EVENT = struct.Struct('iIII')
_CLOSE_WRITE, _MOVED_TO, _OVERFLOW = 0x8, 0x80, 0x4000


class PolicyWatch:
    """Watch parent directories so replacing the TOML never invalidates its watch."""

    def __init__(self, path, fallback=None, read=load_policy, *, log=True):
        self.log = log
        self.path, self.fallback, self.read = path, fallback, read
        self.targets = {}
        self.current = None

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
                wd = libc.inotify_add_watch(self.fd, os.fsencode(path.parent), _CLOSE_WRITE | _MOVED_TO)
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
        path = self.path if self.path.exists() or not self.fallback else self.fallback
        self.current = self.read(path)
        return self.current

    def reload(self):
        changed = set()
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
                    changed.update(self.targets.values())
                elif (wd, name) in self.targets:
                    changed.add(self.targets[wd, name])
        if not changed:
            return None
        path = self.path if self.path in changed or self.path.exists() else self.fallback
        if path not in changed:
            return None
        try:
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
                  f'protect_visible={policy.protect_visible}, protect_media={policy.protect_media!r}, '
                  f'debug={policy.debug})', file=sys.stderr, flush=True)
        return policy
