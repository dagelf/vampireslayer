"""Opt-in real browser preview. Requires dbus-run-session and Mutter or Xvfb."""
import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check(launcher, platform, windowless):
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home,
                   XDG_DATA_HOME=home, MOZ_ENABLE_WAYLAND=str(int(platform == 'wayland')))
        name = Path(launcher).name
        if name == 'firefox':
            args = ['-no-remote', '-profile', home, 'about:blank']
        else:
            args = [f'--ozone-platform={platform}', '--user-data-dir=' + home + '/profile',
                    '--disable-background-networking', '--disable-sync', '--no-first-run',
                    '--no-default-browser-check', '--disable-gpu', '--password-store=basic']
            if windowless:
                args.extend(['--keep-alive-for-test', '--no-startup-window'])
            elif name.startswith('electron'):
                script = Path(home) / 'window.js'
                script.write_text("const {app,BrowserWindow}=require('electron'); let w; "
                                  "app.whenReady().then(()=>{w=new BrowserWindow();w.loadURL('about:blank')})")
                args.append(str(script))
            else:
                args.append('about:blank')
        expected = ('wayland:' + os.path.join(env['XDG_RUNTIME_DIR'], env['WAYLAND_DISPLAY'])
                    if platform == 'wayland' else env['DISPLAY'])
        # Private Mutter and bare Xvfb cannot report the focused window.
        config = Path(home) / 'policy.toml'
        config.write_text((ROOT / 'background-suspend.toml').read_text() + '\nprotect = "none"\n')
        child = subprocess.Popen([launcher, *args], env=env)
        try:
            time.sleep(3)
            if child.poll() is not None:
                raise RuntimeError(f'{name} exited before inspection')
            environ = Path(f'/proc/{child.pid}/environ').read_bytes()
            output = subprocess.check_output([ROOT / 'background-suspend', 'list', '--config',
                                              config], env=env,
                                             timeout=12, text=True)
            rows = [line.split('\t') for line in output.splitlines() if line.startswith(f'{child.pid}\t')]
            if len(rows) != 1 or rows[0][1] != expected or not rows[0][-1].startswith('suspend'):
                raise AssertionError(f'{name} missing or ineligible on private {platform} display')
            if not any(environ) and 'via socket' not in rows[0][-1]:
                raise AssertionError('Missing socket evidence for empty environment')
            print(f'PASS {name} {platform} windowless={windowless} '
                  f'zeroed={not any(environ)} {rows[0][-1]}', flush=True)
        finally:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('launcher', nargs='+', help='Absolute browser or Electron launcher path')
    parser.add_argument('--x11', action='store_true')
    parser.add_argument('--windowless', action='store_true', help='Chrome only')
    parser.add_argument('--inside', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.inside:
        for launcher in args.launcher:
            check(launcher, 'x11' if args.x11 else 'wayland', args.windowless)
        return
    with tempfile.TemporaryDirectory() as directory:
        env = {'PATH': '/usr/bin:/bin', 'HOME': directory, 'XDG_RUNTIME_DIR': directory,
               'LANG': 'C.UTF-8', 'LIBGL_ALWAYS_SOFTWARE': '1', 'GSETTINGS_BACKEND': 'memory'}
        server = (['xvfb-run', '-a'] if args.x11 else
                  ['mutter', '--headless', '--wayland', '--no-x11', '--wayland-display=vs-test',
                   '--virtual-monitor', '1280x800', '--', 'env', 'WAYLAND_DISPLAY=vs-test'])
        # Keep the private bus from activating host portals and mounting GVFS.
        config = Path(directory) / 'bus.conf'
        config.write_text('<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>'
                          '<policy context="default"><allow own="*"/><allow send_destination="*"/>'
                          '<allow receive_sender="*"/></policy></busconfig>')
        subprocess.run(['dbus-run-session', '--config-file=' + str(config), '--', *server,
                        sys.executable, __file__,
                        '--inside', *sys.argv[1:]], env=env, check=True)


if __name__ == '__main__':
    main()
