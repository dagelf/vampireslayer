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

    def test_chrome_without_environment_and_legacy_password_managers(self):
        policy = app.load_policy()
        chrome = app.Process(10, 1, 1, ('chrome --profile=local',), '/opt/chrome', '')
        with mock.patch.object(desktop.DesktopSockets, 'resolve', return_value='wayland:/tmp/test'):
            families = app.app_families({10: chrome}, policy, 'wayland:/tmp/test')
            self.assertEqual(families[0][2], 'list via socket')
        policy.ignore.clear()
        for name in ('1Password', 'bitwarden', '1password-agent'):
            helper = app.Process(11, 10, 2, (name,), '/opt/' + name, '')
            self.assertEqual(app.exemption(chrome, [chrome, helper], policy, set()), 'password manager')

    def test_omarchy_permission_and_invalid_status(self):
        state = dict(enabled=True, stayAwake=False, appInhibitors=[])
        with mock.patch.object(subprocess, 'check_output') as query:
            for changes, expected in [({}, True), ({'stayAwake': True}, False),
                                      ({'enabled': False}, False), ({'appInhibitors': [{}]}, False),
                                      ({'stayAwakeStateLoaded': False}, False)]:
                query.return_value = json.dumps(state | changes)
                self.assertEqual(desktop.idle_allowed(), expected)
            for bad in ('{}', 'broken'):
                query.return_value = bad
                with self.assertRaises(RuntimeError):
                    desktop.idle_allowed()

    def test_inhibitor_before_during_and_after_idle(self):
        now, sent = [0], []
        idle = app.CompositorIdle(60, send=sent.append, clock=lambda: now[0])
        idle.guard = mock.Mock(side_effect=[False, True, False, True])
        self.assertIsNone(idle.timeout())
        idle.inactive = True
        for step, count in enumerate((0, 1, 2, 3)):
            now[0] = step * 2
            idle.expire()
            self.assertEqual(len(sent), count)
        idle.activity()
        self.assertEqual(sent, ['SIGSTOP', 'SIGCONT'] * 2)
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

    def test_gaming_rechecks_permissions_without_repeated_process_scans(self):
        policy = app.load_policy()
        policy.gaming = ['slack']
        with mock.patch.object(app, 'app_signal') as send, \
             mock.patch.object(app, 'idle_allowed', side_effect=[True, True, False, True]), \
             mock.patch.object(app, 'mapped_clients', side_effect=[set(), set(), {123}]):
            state = None
            for _ in range(4):
                state = app.gaming_apply(policy, set(), ':1', True, state)
            self.assertEqual([call.args[0] for call in send.call_args_list], ['SIGSTOP', 'SIGCONT', 'SIGSTOP'])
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
