"""Only disposable children on a synthetic display receive signals."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import test_background_suspend as fixtures
from test_background_suspend import app
import desktop
import suspension


class NotRespondingTests(unittest.TestCase):
    """Hyprland's dialog is hidden only while something is paused."""

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.directory)}))
        self.option = {'bool': True}
        self.calls = []

        def hyprctl(*args):
            self.calls.append(args)
            if args[:2] == ('-j', 'getoption'):
                return json.dumps(self.option) if self.option is not None else None
            if args[0] == 'eval':
                self.option = {'bool': 'true' in args[1]}
                return 'ok'
            return None
        self.enterContext(mock.patch.object(suspension, 'hyprctl', side_effect=hyprctl))

    def cycle(self, paused, hide=True):
        with suspension.transition(None) as journal:
            journal.hide_not_responding = hide
            if paused:
                journal.records['pid:1:1'] = dict(display=None, pid=1, started=1)
                journal.keep.add('pid:1:1')
            else:
                journal.records.clear()
                journal.save()

    def test_hidden_while_paused_then_restored(self):
        self.cycle(True)
        self.assertEqual(self.option, {'bool': False})
        self.cycle(True)  # Still paused: the saved setting is not overwritten.
        self.cycle(False, hide=False)  # Resume needs no policy.
        self.assertEqual(self.option, {'bool': True})
        self.assertFalse(any(self.directory.glob('vampireslayer-*/anr.json')))

    def test_user_who_turned_it_off_keeps_it_off(self):
        self.option = {'bool': False}
        self.cycle(True)
        self.cycle(False)
        self.assertEqual(self.option, {'bool': False})
        self.assertFalse([c for c in self.calls if c[0] == 'eval'])

    def test_setting_off_or_not_hyprland(self):
        self.cycle(True, hide=False)
        self.assertEqual(self.option, {'bool': True})
        self.cycle(False)
        self.option = None  # No Hyprland: nothing saved, nothing to restore.
        self.cycle(True)
        self.assertFalse(any(self.directory.glob('vampireslayer-*/anr.json')))

    def test_restored_after_a_crash(self):
        code = ('import os, sys, suspension\n'
                'suspension.hyprctl = lambda *a: \'{"bool": true}\' if a[0] == "-j" else "ok"\n'
                'with suspension.transition(None) as j:\n'
                '    j.hide_not_responding = True\n'
                '    j.records["pid:1:1"] = dict(display=None, pid=1, started=1); j.keep.add("pid:1:1")\n'
                '    j.save()\n'
                'os._exit(9)')  # Dies without resuming.
        # A run that paused something and then died leaves the saved setting.
        subprocess.run([sys.executable, '-B', '-c', code],
                       cwd=Path(suspension.__file__).parent)
        saved = next(self.directory.glob('vampireslayer-*/anr.json'))
        self.assertEqual(json.loads(saved.read_text()), {'enabled': True})
        self.option = {'bool': False}  # As the crashed run left it.
        with mock.patch.object(suspension, 'release'):
            app.app_signal('SIGCONT')
        self.assertEqual(self.option, {'bool': True})
        self.assertFalse(saved.exists())


class RecoveryTests(unittest.TestCase):
    browser = fixtures.IdleTests.browser
    assert_state = fixtures.IdleTests.assert_state

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.directory)}))
        self.display = f':recovery-{os.getpid()}'

    def test_resume_survives_watcher_death_and_new_or_malformed_policy(self):
        pids = self.browser(self.display)
        cfg = self.directory / 'test.toml'
        script = Path(app.__file__)
        for text in ('ignore = ["firefox"]', 'bad = ['):
            code = ('from test_background_suspend import app; import os,sys; '
                    'app.app_signal("SIGSTOP", sys.argv[1], set()); os._exit(7)')
            result = subprocess.run([sys.executable, '-B', '-c', code, self.display],
                                    cwd=Path(__file__).parent)
            self.assertEqual(result.returncode, 7)
            self.assert_state(pids, True)
            cfg.write_text(text)
            subprocess.run([script, 'resume', '--config', cfg], check=True)
            self.assert_state(pids, False)

    def test_pre_stopped_and_other_display_are_left_alone(self):
        first = self.browser(self.display)
        second = self.browser(self.display + 'b')
        os.kill(first[0], signal.SIGSTOP)
        self.assert_state(first[:1], True)
        app.app_signal('SIGSTOP', self.display, set())
        app.app_signal('SIGSTOP', self.display + 'b', set())
        app.app_signal('SIGCONT', self.display)
        self.assert_state(first[1:], False)
        self.assert_state([first[0], *second], True)
        app.app_signal('SIGCONT')
        self.assert_state(second, False)
        self.assert_state(first[:1], True)

    def test_orphans_and_partial_failure_remain_recoverable(self):
        root, child = self.browser(self.display)
        app.app_signal('SIGSTOP', self.display, set())
        self.assert_state([root, child], True)
        release_child = suspension.release

        def fail_root(record):
            if record['pid'] == root:
                raise PermissionError('denied')
            release_child(record)

        with mock.patch.object(suspension, 'release', side_effect=fail_root) as release:
            with self.assertRaisesRegex(RuntimeError, 'denied'):
                app.app_signal('SIGCONT')
            self.assertEqual(release.call_count, 2)
        self.assert_state([child], False)
        with suspension.transition(None) as journal:
            self.assertEqual(len(journal.records), 1)
        # Repeat with a disappeared root. Recovery cannot depend on ancestry.
        app.app_signal('SIGSTOP', self.display, set())
        self.assert_state([root, child], True)
        os.kill(root, signal.SIGKILL)
        app.app_signal('SIGCONT')
        self.assert_state([child], False)

    def test_recycled_pid_and_replaced_scope(self):
        with mock.patch.object(signal, 'pidfd_send_signal') as send:
            suspension.release(dict(pid=os.getpid(), started=-1))
            send.assert_not_called()
        unit = self.directory / 'firefox-browser.scope'
        unit.mkdir()
        frozen = unit / 'cgroup.freeze'
        frozen.write_text('1')
        with mock.patch.object(suspension, 'CGROUP', self.directory), \
             mock.patch.object(subprocess, 'run') as run:
            with suspension.transition(None) as journal:
                self.assertFalse(journal.claim_scope(unit, self.display))
                self.assertFalse(journal.records)
                frozen.write_text('0')
                self.assertTrue(journal.claim_scope(unit, self.display))
            suspension.release(dict(scope=str(unit), inode=-1))
            run.assert_not_called()
            app.app_signal('SIGCONT')
            self.assertEqual(run.call_args.args[0], ['systemctl', '--user', 'thaw', unit.name])


class DesktopTests(unittest.TestCase):
    def test_join_reciprocal_sockets_and_reject_conflicts(self):
        rows = ['u_str ESTAB 0 0 /tmp/session one/wayland-1 11 * 22',
                'u_str ESTAB 0 0 * 22 * 11', 'u_str LISTEN 0 0 /tmp/test 33 * 44']
        self.assertEqual(desktop.connected_clients(rows), {'socket:[22]': '/tmp/session one/wayland-1'})
        self.assertFalse(desktop.connected_clients(rows[1:]))
        with mock.patch.dict(os.environ, {'WAYLAND_DISPLAY': '/tmp/session one/wayland-1', 'DISPLAY': ':0'}), \
             mock.patch.object(desktop, 'socket_snapshot', return_value={'socket:[22]': 'server'}) as snap, \
             mock.patch.object(desktop, 'connections') as peers:
            sockets = desktop.DesktopSockets(app.wayland_scope(os.environ))
            peers.return_value = {'a': '/tmp/session one/wayland-1', 'b': '@/tmp/.X11-unix/X0'}
            self.assertEqual(sockets.resolve(10), app.wayland_scope(os.environ))
            peers.return_value['c'] = '/tmp/.X11-unix/X9'
            self.assertEqual(sockets.resolve(10), '')
            peers.return_value = {'c': '/tmp/.X11-unix/X9'}
            self.assertEqual(sockets.resolve(10), ':9')
            snap.assert_called_once()

    def test_chrome_without_environment_and_password_managers_follow_policy(self):
        policy = app.load_policy()
        chrome = app.Process(10, 1, 1, ('chrome --profile=local',), '/opt/chrome', '')
        with mock.patch.object(desktop.DesktopSockets, 'resolve', return_value='wayland:/tmp/test'):
            families = app.app_families({10: chrome}, policy, 'wayland:/tmp/test')
            self.assertEqual(families[0][2], 'list via socket')
        # No hardcoded exemption: password managers pause unless the user ignores them.
        for name in ('1Password', 'bitwarden', '1password-agent'):
            helper = app.Process(11, 10, 2, (name,), '/opt/' + name, '')
            self.assertIsNone(app.exemption(chrome, [chrome, helper], policy, set()))
        policy.ignore = ['1password*', 'bitwarden*']
        for name in ('1Password', 'bitwarden', '1password-agent'):
            helper = app.Process(11, 10, 2, (name,), '/opt/' + name, '')
            self.assertEqual(app.exemption(chrome, [chrome, helper], policy, set()), 'ignored')

    def test_omarchy_status_target_fallback_and_invalid_status(self):
        state = json.dumps(dict(enabled=True, stayAwake=False, appInhibitors=[]))
        missing = subprocess.CalledProcessError(1, 'omarchy-shell')
        with mock.patch.object(subprocess, 'check_output', return_value=state) as query:
            self.assertEqual(desktop.omarchy_idle_status()['stayAwake'], False)
            self.assertEqual(query.call_args.args[0], ['omarchy-shell', 'idle', 'status'])
        with mock.patch.object(subprocess, 'check_output', side_effect=[missing, state]) as query:
            desktop.omarchy_idle_status()
            self.assertEqual(query.call_args.args[0], ['omarchy-shell', 'omarchy.idle', 'status'])
        with mock.patch.object(subprocess, 'check_output', side_effect=[missing, missing]):
            with self.assertRaises(RuntimeError):
                desktop.omarchy_idle_status()
        for bad in ('{}', 'broken', '{"stayAwake": 1, "appInhibitors": []}'):
            with mock.patch.object(subprocess, 'check_output', return_value=bad):
                with self.assertRaises(RuntimeError):
                    desktop.omarchy_idle_status()

    def test_inhibitor_names_map_to_app_families(self):
        chrome = app.Process(10, 1, 1, ('/opt/google/chrome/chrome',), '/opt/google/chrome/chrome', '')
        firefox = app.Process(20, 1, 1, ('firefox',), '/usr/lib/firefox/firefox', '')
        tool = app.Process(30, 1, 1, ('/usr/bin/slack',), '/usr/bin/slack', '')
        self.assertTrue(desktop.inhibitor_matches('/opt/google/chrome/google-chrome', [chrome]))
        self.assertTrue(desktop.inhibitor_matches('Firefox', [firefox]))
        self.assertTrue(desktop.inhibitor_matches('org.mozilla.firefox', [firefox]))
        self.assertFalse(desktop.inhibitor_matches('Firefox', [chrome]))
        # A shared bin directory is not evidence of the same app.
        self.assertFalse(desktop.inhibitor_matches('/usr/bin/mpv', [tool]))
        self.assertEqual(desktop.inhibitor_apps(dict(appInhibitors=[{'app': ' x '}, {}, 'y', 3])), ['x', 'y'])

    def test_inhibitor_policy_is_read_once_per_decision(self):
        policy = app.load_policy()
        self.assertFalse(policy.respect_inhibitors)
        policy.omarchy = True
        chrome = app.Process(10, 1, 1, ('chrome',), '/opt/google/chrome/chrome', ':1')
        slack = app.Process(20, 1, 1, ('slack',), '/opt/slack/slack', ':1')
        with mock.patch.object(app, 'omarchy_idle_status') as status:
            self.assertIsNone(app.inhibitor_vetoes(policy))  # Overridden by default: no query.
            status.assert_not_called()
            policy.respect_inhibitors = True
            status.return_value = dict(stayAwake=False, appInhibitors=[
                {'app': '/opt/google/chrome/google-chrome', 'reason': 'Video Wake Lock'}])
            vetoes = app.inhibitor_vetoes(policy)
            self.assertEqual(app.exemption(chrome, [chrome], policy, set(), vetoes=vetoes), 'keeping screen awake')
            self.assertIsNone(app.exemption(slack, [slack], policy, set(), vetoes=vetoes))
            status.return_value = dict(stayAwake=True, appInhibitors=[])
            self.assertEqual(app.inhibitor_vetoes(policy), app.KEEP_ALL)
            status.side_effect = RuntimeError('Omarchy idle status unavailable')
            self.assertEqual(app.inhibitor_vetoes(policy), app.KEEP_ALL)
            self.assertEqual(status.call_count, 3)

    def test_compositor_idle_has_no_recheck_timer(self):
        sent = []
        idle = app.CompositorIdle(60, send=sent.append, clock=lambda: 0)
        self.assertIsNone(idle.timeout())
        idle.inactive = True
        self.assertEqual(idle.timeout(), 0)
        idle.expire()
        self.assertIsNone(idle.timeout())  # Paused: nothing to wake up for.
        idle.media_changed()
        idle.activity()
        self.assertEqual(sent, ['SIGSTOP', 'SIGSTOP', 'SIGCONT'])
        self.assertIsNone(idle.timeout())

    def test_gaming_only_selects_windowless_opt_ins(self):
        policy = app.load_policy()
        slack = app.Process(10, 1, 1, ('slack',), '/opt/slack', ':1')
        child = app.Process(11, 10, 2, ('helper',), '/opt/helper', '')
        self.assertIsNotNone(app.exemption(slack, [slack], policy, set(), set()))
        policy.gaming = ['*']
        self.assertIsNone(app.exemption(slack, [slack, child], policy, set(), set()))
        self.assertEqual(app.exemption(slack, [slack, child], policy, set(), {11}), 'mapped window')
        chrome = app.Process(12, 1, 1, ('chrome',), '/opt/chrome', ':1')
        self.assertIsNotNone(app.exemption(chrome, [chrome], policy, set(), set()))
        with mock.patch.object(app, 'mapped_clients', return_value=None), mock.patch.object(app, 'app_signal') as send:
            with self.assertRaises(RuntimeError):
                app.gaming_apply(policy, set(), ':1')
            send.assert_not_called()

    def test_gaming_skips_unchanged_window_and_media_state(self):
        policy = app.load_policy()
        policy.gaming = ['slack']
        with mock.patch.object(app, 'app_signal') as send, \
             mock.patch.object(app, 'mapped_clients', side_effect=[set(), set(), {123}]):
            state = None
            for _ in range(3):
                state = app.gaming_apply(policy, set(), ':1', state)
            self.assertEqual([call.args[0] for call in send.call_args_list], ['SIGSTOP', 'SIGSTOP'])
            self.assertEqual(send.call_args.kwargs['windows'], {123})

    def test_hyprland_keeps_mapped_windows_on_all_workspaces(self):
        env = {'HYPRLAND_INSTANCE_SIGNATURE': 'example', 'WAYLAND_DISPLAY': 'wayland-1'}
        with mock.patch.dict(os.environ, env), mock.patch.object(subprocess, 'check_output') as query:
            query.return_value = json.dumps([{'pid': 10, 'mapped': True, 'hidden': True},
                                             {'pid': 20, 'mapped': False}, {'pid': 30}])
            self.assertEqual(desktop.mapped_clients(), {10, 30})
            query.return_value = '[{"mapped":true,"pid":-1}]'
            self.assertIsNone(desktop.mapped_clients())

    def test_minutes_and_cli_override(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'policy.toml'
            for value in ('0', 'true', '71583', '-1', '1.5'):
                config.write_text('idle_minutes=' + value)
                with self.assertRaises(ValueError):
                    app.load_policy(config)
            config.write_text('idle_minutes=23')
            for extra, minutes in (([], 23), (['--minutes', '5'], 5)):
                argv = ['background-suspend', 'run', '--config', str(config), *extra]
                with mock.patch.object(sys, 'argv', argv), mock.patch.object(app, 'watch') as watch, \
                     mock.patch.object(signal, 'signal'):
                    self.assertEqual(app.main(), 0)
                    self.assertEqual(watch.call_args.args[0], minutes * 60)

    def test_idle_helper_failure_propagates(self):
        policy = app.load_policy()
        policy.suspend_media = ['*']
        popen = subprocess.Popen
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(app, 'XSOCKETS', Path(directory)), \
             mock.patch.dict(os.environ, {'WAYLAND_DISPLAY': ''}), \
             mock.patch.object(app, 'displays', return_value={':vs-fake': (1, 2)}), \
             mock.patch.object(app, 'app_signal'), \
             mock.patch.object(app.subprocess, 'Popen', side_effect=lambda *a, **kw: popen(
                 [sys.executable, '-c', 'print("device id=1")'], stdout=subprocess.PIPE)):
            with self.assertRaisesRegex(RuntimeError, 'idle monitoring lost'):
                app.watch(300, policy)
