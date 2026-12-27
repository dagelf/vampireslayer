"""Explicit live test: disposable Firefox profile + Xvfb; never personal browsers.

Requires Firefox, Xvfb, python-xlib and the user's systemd manager.
Run: /usr/bin/python3 tests/live_firefox_freeze.py
"""
import argparse
import importlib.machinery
import importlib.util
import os
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

from Xlib import X, display, error, protocol

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app_freezer
import vs_engine as engine
import vs_policy


def wait_for(check, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(.05)
    raise AssertionError('Timed out waiting for ' + check.__name__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--legacy-script', type=Path, help='Also support testing the host firefox-idle script')
    args = parser.parse_args()
    legacy = None
    if args.legacy_script:
        loader = importlib.machinery.SourceFileLoader('legacy_idle', str(args.legacy_script))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        legacy = importlib.util.module_from_spec(spec)
        loader.exec_module(legacy)
    with tempfile.TemporaryDirectory(prefix='vampire-firefox-test-') as directory:
        directory = Path(directory)
        profile = directory / 'profile'
        profile.mkdir()
        (profile / 'user.js').write_text('user_pref("browser.shell.checkDefaultBrowser", false);\n'
                                       'user_pref("browser.startup.homepage_override.mstone", "ignore");\n'
                                       'user_pref("datareporting.policy.dataSubmissionEnabled", false);\n')
        page = directory / 'heartbeat.html'
        page.write_text('<script>setInterval(()=>document.title="FREEZER-"+Date.now(),100)</script>')
        read, write = os.pipe()
        xvfb = subprocess.Popen(['Xvfb', '-displayfd', str(write), '-screen', '0', '800x600x24',
                                 '-nolisten', 'tcp'], pass_fds=(write,), stderr=subprocess.DEVNULL)
        os.close(write)
        browser = connection = unit = None
        try:
            if not select.select([read], [], [], 10)[0]:
                raise AssertionError('Xvfb did not start')
            name = ':' + os.read(read, 32).decode().strip()
            env = {**os.environ, 'DISPLAY': name, 'GDK_BACKEND': 'x11',
                   'MOZ_ENABLE_WAYLAND': '0', 'LIBGL_ALWAYS_SOFTWARE': '1'}
            env.pop('WAYLAND_DISPLAY', None)
            env.pop('XAUTHORITY', None)
            with (directory / 'firefox.log').open('w') as log:
                browser = subprocess.Popen([str(ROOT / 'vampireslayer-launch'), 'firefox',
                                            '--no-remote', '--profile', str(profile), page.as_uri()],
                                           env=env, stdout=log, stderr=log)
            def launched_scope():
                for proc in Path('/proc').iterdir():
                    if not proc.name.isdigit():
                        continue
                    try:
                        if os.fsencode(profile) in (proc / 'cmdline').read_bytes().split(b'\0'):
                            scope = app_freezer.app_scope(int(proc.name))
                            if scope:
                                return scope[1]
                    except OSError:
                        pass
            unit = wait_for(launched_scope)
            connection = display.Display(name)
            root = connection.screen().root
            title_atom = connection.intern_atom('_NET_WM_NAME')
            pid_atom = connection.intern_atom('_NET_WM_PID')

            def title(window):
                try:
                    prop = window.get_full_property(title_atom, X.AnyPropertyType)
                except error.BadWindow:
                    return b''
                return bytes(prop.value) if prop else b''

            def window_ready():
                for window in root.query_tree().children:
                    if title(window).startswith(b'FREEZER-'):
                        return window

            window = wait_for(window_ready, 40)
            pid = int(window.get_full_property(pid_atom, X.AnyPropertyType).value[0])
            group = next(line[3:] for line in Path(f'/proc/{pid}/cgroup').read_text().splitlines()
                         if line.startswith('0::'))
            assert Path(group).name == unit and unit.startswith('app-vampireslayer-'), group
            events = Path('/sys/fs/cgroup' + group) / 'cgroup.events'
            root.change_attributes(event_mask=X.SubstructureNotifyMask)
            protocols = connection.intern_atom('WM_PROTOCOLS')
            ping = connection.intern_atom('_NET_WM_PING')

            def responsive():
                token = int(time.monotonic_ns() // 1000000) & 0xffffffff
                window.send_event(protocol.event.ClientMessage(window=window, client_type=protocols,
                                  data=(32, [ping, token, window.id, 0, 0])), event_mask=0)
                connection.flush()
                end = time.monotonic() + 3
                while time.monotonic() < end:
                    if not connection.pending_events():
                        select.select([connection.fileno()], [], [], max(0, end-time.monotonic()))
                    while connection.pending_events():
                        event = connection.next_event()
                        if (event.type == X.ClientMessage and event.client_type == protocols
                                and list(event.data[1][:2]) == [ping, token]):
                            return True
                return False

            print(f'Isolated Firefox PID {pid}, display {name}, scope {unit}', flush=True)
            policy = vs_policy.Policy(['firefox'], [], ['*'], [], detect_electron=False, protect='none')
            def apply(action, playing=None):
                if legacy:
                    legacy.firefox_signal(action, name, playing)
                else:
                    with mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(directory)):
                        os.environ.pop('HYPRLAND_INSTANCE_SIGNATURE', None)
                        engine.app_signal(action, name, playing, policy)
            for cycle in range(11):
                apply('SIGSTOP', {pid})
                assert 'frozen 0' in events.read_text(), 'Playing media was frozen'
                apply('SIGSTOP', set())
                if 'frozen 1' not in events.read_text():
                    for member in (events.parent / 'cgroup.procs').read_text().split():
                        proc = Path('/proc') / member
                        try:
                            print(member, (proc / 'stat').read_text()[:100],
                                  (proc / 'cmdline').read_bytes()[:160], flush=True)
                        except OSError:
                            pass
                wait_for(lambda: 'frozen 1' in events.read_text())
                # Drain any title update queued just before the freeze completed.
                time.sleep(.1)
                before = title(window)
                time.sleep(10 if cycle == 10 else .2)
                assert title(window) == before, 'Page kept running while frozen'
                apply('SIGCONT')
                wait_for(lambda: 'frozen 0' in events.read_text())
                wait_for(lambda before=before: title(window) != before)
                assert responsive(), 'Firefox stopped answering window pings after thaw'
                print(f'Cycle {cycle+1}: frozen heartbeat, resumed JavaScript and window ping PASS', flush=True)
        finally:
            if unit:
                subprocess.run(['systemctl', '--user', 'thaw', unit], check=False)
                subprocess.run(['systemctl', '--user', 'stop', unit], check=False)
            if browser:
                browser.wait(timeout=15)
            if connection:
                connection.close()
            os.close(read)
            xvfb.terminate()
            xvfb.wait(timeout=5)


if __name__ == '__main__':
    main()
