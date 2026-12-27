"""Only disposable children on a synthetic display receive signals."""
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import test_background_suspend as fixtures
from isolated import IsolatedTest
from test_background_suspend import app

import desktop
import suspension
import vs_engine as engine
import vs_policy
import vs_processes
import vs_watch


class NotRespondingTests(IsolatedTest):
    """Exercise dialog changes without touching the compositor or user manager."""

    def setUp(self):
        super().setUp()
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.directory)}))
        self.option = {'bool': True}
        self.calls = []
        self.schedule = self.enterContext(mock.patch.object(suspension, 'schedule_restore'))
        self.clock = self.enterContext(mock.patch.object(suspension, 'time'))
        self.clock.monotonic.return_value = 100.0

        def hyprctl(*args):
            self.calls.append(args)
            if args[:2] == ('-j', 'getoption'):
                return json.dumps(self.option) if self.option is not None else None
            if args[0] == 'eval':
                self.option = {'bool': 'true' in args[1]}
                return 'ok'
            return None
        self.enterContext(mock.patch.object(suspension, 'hyprctl', side_effect=hyprctl))

    def cycle(self, paused, hide=True, delay=0):
        with suspension.transition(None) as journal:
            journal.hide_not_responding = hide
            journal.restore_dialog_seconds = delay
            if paused:
                journal.records['pid:1:1'] = {'display': None, 'pid': 1, 'started': 1}
                journal.keep.add('pid:1:1')
            else:
                journal.records.clear()
                journal.save()

    def test_default_grace_restarts_after_another_pause(self):
        delay = vs_policy.load_policy().restore_dialog_seconds
        self.assertEqual(delay, 10)
        directory = suspension.runtime_dir()
        self.cycle(True, delay=delay)
        self.cycle(False)
        self.schedule.assert_called_once_with(directory, 110.0)
        self.assertFalse(self.option['bool'])
        self.clock.monotonic.return_value = 105
        self.cycle(True, delay=delay)
        self.clock.monotonic.return_value = 110
        suspension.restore_due(directory)
        self.assertFalse(self.option['bool'])
        self.cycle(False)
        self.schedule.assert_called_with(directory, 120)
        self.clock.monotonic.return_value = 119.9
        suspension.restore_due(directory)
        self.assertFalse(self.option['bool'])
        self.clock.monotonic.return_value = 120
        suspension.restore_due(directory)
        self.assertTrue(self.option['bool'])
        self.assertFalse((directory / 'anr.json').exists())

    def test_recovery_does_not_extend_deadline_or_restore_another_session(self):
        directory = suspension.runtime_dir()
        with mock.patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE='one'):
            self.cycle(True, delay=7)
            self.cycle(False)
            self.clock.monotonic.return_value = 105
            engine.app_signal('SIGCONT')
            self.assertEqual(json.loads((directory / 'anr.json').read_text())['restore_at'], 107)
            self.schedule.assert_called_once()
        self.clock.monotonic.return_value = 108
        suspension.restore_due(directory)
        self.assertFalse(self.option['bool'])
        with mock.patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE='one'):
            suspension.restore_due(directory)
        self.assertTrue(self.option['bool'])

    def test_hidden_while_paused_then_restored(self):
        self.cycle(True)
        self.assertEqual(self.option, {'bool': False})
        self.cycle(True)  # Still paused: the saved setting is not overwritten.
        self.cycle(False, hide=False)  # Resume needs no policy.
        self.assertEqual(self.option, {'bool': True})
        self.assertFalse(any(self.directory.glob('vampireslayer-*/anr.json')))

    def test_turning_off_hiding_restores_dialog_while_paused(self):
        self.cycle(True)
        self.assertEqual(self.option, {'bool': False})
        self.cycle(True, hide=False)
        self.assertEqual(self.option, {'bool': True})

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

    def test_failed_restore_is_retried_and_old_sessions_are_dropped(self):
        self.cycle(True)
        saved = next(self.directory.glob('vampireslayer-*/anr.json'))
        with mock.patch.object(suspension, 'set_anr_dialog', return_value=False):
            self.cycle(False)
        self.assertTrue(saved.exists())  # Hyprland did not take it: keep for later.
        self.cycle(False)
        self.assertEqual(self.option, {'bool': True})
        self.assertFalse(saved.exists())
        # A record from another Hyprland session is dropped, not applied here.
        self.option = {'bool': False}
        saved.write_text(json.dumps({'enabled': True, 'instance': 'ended-session'}))
        self.cycle(False)
        with mock.patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE="new-session"):
            self.cycle(False)
        self.assertFalse(saved.exists())

    def test_missing_signature_preserves_restore_for_original_session(self):
        with mock.patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE="first"):
            self.cycle(True)
        self.cycle(False)
        self.assertTrue(list(self.directory.glob("vampireslayer-*/anr.json")))
        with mock.patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE="first"):
            self.cycle(False)
        self.assertTrue(self.option["bool"])

    def test_nested_fixture_leaves_outer_state_untouched(self):
        directory = suspension.runtime_dir()
        paths = [directory / name for name in ("anr.json", "activity.json", "stops.json")]
        for path in paths:
            path.write_text("untouched")
        class Probe(IsolatedTest):
            def runTest(self):
                engine.app_signal("SIGCONT")
                subprocess.run([fixtures.SCRIPT, "resume"], check=True)
        Probe().debug()
        self.assertEqual([path.read_text() for path in paths], ["untouched"] * 3)

    def test_restored_after_a_crash(self):
        code = ('import os, sys, suspension\n'
                'suspension.hyprctl = lambda *a: \'{"bool": true}\' if a[0] == "-j" else "ok"\n'
                'with suspension.transition(None) as j:\n'
                '    j.hide_not_responding = True\n'
                '    j.records["pid:1:1"] = dict(display=None, pid=1, started=1); j.keep.add("pid:1:1")\n'
                '    j.save()\n'
                'os._exit(9)')  # Dies without resuming.
        # A run that paused something and then died leaves the saved setting.
        subprocess.run([sys.executable, '-B', '-c', code], check=False,
                       cwd=Path(suspension.__file__).parent)
        saved = next(self.directory.glob('vampireslayer-*/anr.json'))
        self.assertEqual(json.loads(saved.read_text())['delay'], 10)
        self.option = {'bool': False}  # As the crashed run left it.
        with mock.patch.object(suspension, 'release'):
            engine.app_signal('SIGCONT')
        self.assertFalse(self.option['bool'])
        self.clock.monotonic.return_value = 110
        suspension.restore_due(suspension.runtime_dir())
        self.assertEqual(self.option, {'bool': True})
        self.assertFalse(saved.exists())


class RestoreTimerTests(IsolatedTest):
    def test_external_timer_receives_session_and_remaining_delay(self):
        directory = suspension.runtime_dir()
        with mock.patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE='synthetic'), \
             mock.patch.object(suspension, 'time') as clock, \
             mock.patch.object(subprocess, 'run') as run:
            clock.monotonic.return_value = 3
            self.assertTrue(suspension.schedule_restore(directory, 10))
            command = run.call_args.args[0]
            self.assertIn('--on-active=7000ms', command)
            self.assertIn('--setenv=HYPRLAND_INSTANCE_SIGNATURE', command)
            self.assertIn('--setenv=XDG_RUNTIME_DIR', command)
            self.assertEqual(command[-1], '--restore-dialog')

    def test_worker_does_not_restore_while_any_display_is_paused(self):
        directory = suspension.runtime_dir()
        record = {'instance': '', 'enabled': True, 'restore_at': 0}
        suspension.save_json(directory / 'anr.json', record)
        journal = suspension.Journal(directory / 'stops.json')
        journal.records['another-display'] = {'display': ':other'}
        journal.save()
        with mock.patch.object(suspension, 'set_anr_dialog') as restore:
            suspension.restore_due(directory)
            restore.assert_not_called()
            journal.records.clear()
            journal.save()
            suspension.restore_due(directory)
            restore.assert_called_once_with(True)


class RecoveryTests(IsolatedTest):
    browser = fixtures.IdleTests.browser
    assert_state = fixtures.IdleTests.assert_state

    def setUp(self):
        super().setUp()
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.directory)}))
        self.display = f':recovery-{os.getpid()}'
        self.policy = vs_policy.load_policy()
        self.policy.protect = 'none'

    def test_resume_survives_watcher_death_and_new_or_malformed_policy(self):
        pids = self.browser(self.display)
        cfg = self.directory / 'test.toml'
        script = Path(app.__file__)
        for text in ('ignore = ["firefox"]', 'bad = ['):
            code = ('import vs_engine as engine; import os,sys; '
                    'policy = engine.load_policy(); policy.protect = "none"; '
                    'engine.app_signal("SIGSTOP", sys.argv[1], set(), policy); os._exit(7)')
            result = subprocess.run([sys.executable, '-B', '-c', code, self.display], check=False,
                                    cwd=Path(__file__).parent.parent)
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
        engine.app_signal('SIGSTOP', self.display, set(), self.policy)
        engine.app_signal('SIGSTOP', self.display + 'b', set(), self.policy)
        engine.app_signal('SIGCONT', self.display)
        self.assert_state(first[1:], False)
        self.assert_state([first[0], *second], True)
        engine.app_signal('SIGCONT')
        self.assert_state(second, False)
        self.assert_state(first[:1], True)

    def test_orphans_and_partial_failure_remain_recoverable(self):
        root, child = self.browser(self.display)
        engine.app_signal('SIGSTOP', self.display, set(), self.policy)
        self.assert_state([root, child], True)
        release_child = suspension.release

        def fail_root(record):
            if record['pid'] == root:
                raise PermissionError('denied')
            release_child(record)

        with mock.patch.object(suspension, 'release', side_effect=fail_root) as release, \
             self.assertRaisesRegex(RuntimeError, 'denied'):
            engine.app_signal('SIGCONT')
        self.assertEqual(release.call_count, 2)
        self.assert_state([child], False)
        with suspension.transition(None) as journal:
            self.assertEqual(len(journal.records), 1)
        # Repeat with a disappeared root. Recovery cannot depend on ancestry.
        engine.app_signal('SIGSTOP', self.display, set(), self.policy)
        self.assert_state([root, child], True)
        os.kill(root, signal.SIGKILL)
        engine.app_signal('SIGCONT')
        self.assert_state([child], False)

    def test_recycled_pid_and_replaced_scope(self):
        with mock.patch.object(signal, 'pidfd_send_signal') as send:
            suspension.release({'pid': os.getpid(), 'started': -1})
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
            suspension.release({'scope': str(unit), 'inode': -1})
            run.assert_not_called()
            engine.app_signal('SIGCONT')
            self.assertEqual(run.call_args.args[0], ['systemctl', '--user', 'thaw', unit.name])


class DesktopTests(IsolatedTest):
    def test_join_reciprocal_sockets_and_reject_conflicts(self):
        rows = ['u_str ESTAB 0 0 /tmp/session one/wayland-1 11 * 22',
                'u_str ESTAB 0 0 * 22 * 11', 'u_str LISTEN 0 0 /tmp/test 33 * 44']
        self.assertEqual(desktop.connected_clients(rows), {'socket:[22]': '/tmp/session one/wayland-1'})
        self.assertFalse(desktop.connected_clients(rows[1:]))
        with mock.patch.dict(os.environ, {'WAYLAND_DISPLAY': '/tmp/session one/wayland-1', 'DISPLAY': ':0'}), \
             mock.patch.object(desktop, 'socket_snapshot', return_value={'socket:[22]': 'server'}) as snap, \
             mock.patch.object(desktop, 'connections') as peers:
            sockets = desktop.DesktopSockets(vs_processes.wayland_scope(os.environ))
            peers.return_value = {'a': '/tmp/session one/wayland-1', 'b': '@/tmp/.X11-unix/X0'}
            self.assertEqual(sockets.resolve(10), vs_processes.wayland_scope(os.environ))
            peers.return_value['c'] = '/tmp/.X11-unix/X9'
            self.assertEqual(sockets.resolve(10), '')
            peers.return_value = {'c': '/tmp/.X11-unix/X9'}
            self.assertEqual(sockets.resolve(10), ':9')
            snap.assert_called_once()

    def test_chrome_without_environment_and_password_managers_follow_policy(self):
        policy = vs_policy.load_policy()
        chrome = vs_processes.Process(10, 1, 1, ('chrome --profile=local',), '/opt/chrome', '')
        with mock.patch.object(desktop.DesktopSockets, 'resolve', return_value='wayland:/tmp/test'):
            families = vs_processes.app_families({10: chrome}, policy, 'wayland:/tmp/test')
            self.assertEqual(families[0][2], 'list via socket')
        # No hardcoded exemption: password managers pause unless the user ignores them.
        for name in ('1Password', 'bitwarden', '1password-agent'):
            helper = vs_processes.Process(11, 10, 2, (name,), '/opt/' + name, '')
            self.assertIsNone(engine.exemption(chrome, [chrome, helper], policy, set()))
        policy.ignore = ['1password*', 'bitwarden*']
        for name in ('1Password', 'bitwarden', '1password-agent'):
            helper = vs_processes.Process(11, 10, 2, (name,), '/opt/' + name, '')
            self.assertEqual(engine.exemption(chrome, [chrome, helper], policy, set()), 'ignored')

    def test_omarchy_status_target_fallback_and_invalid_status(self):
        state = json.dumps({'enabled': True, 'stayAwake': False, 'appInhibitors': []})
        missing = subprocess.CalledProcessError(1, 'omarchy-shell')
        with mock.patch.object(subprocess, 'check_output', return_value=state) as query:
            self.assertEqual(desktop.omarchy_idle_status()['stayAwake'], False)
            self.assertEqual(query.call_args.args[0], ['omarchy-shell', 'idle', 'status'])
        with mock.patch.object(subprocess, 'check_output', side_effect=[missing, state]) as query:
            desktop.omarchy_idle_status()
            self.assertEqual(query.call_args.args[0], ['omarchy-shell', 'omarchy.idle', 'status'])
        with mock.patch.object(subprocess, 'check_output', side_effect=[missing, missing]), \
             self.assertRaises(RuntimeError):
            desktop.omarchy_idle_status()
        for bad in ('{}', 'broken', '{"stayAwake": 1, "appInhibitors": []}'):
            with mock.patch.object(subprocess, 'check_output', return_value=bad), \
                 self.assertRaises(RuntimeError):
                desktop.omarchy_idle_status()

    def test_inhibitor_names_map_to_app_families(self):
        chrome = vs_processes.Process(10, 1, 1, ('/opt/google/chrome/chrome',), '/opt/google/chrome/chrome', '')
        firefox = vs_processes.Process(20, 1, 1, ('firefox',), '/usr/lib/firefox/firefox', '')
        tool = vs_processes.Process(30, 1, 1, ('/usr/bin/slack',), '/usr/bin/slack', '')
        self.assertTrue(desktop.inhibitor_matches('/opt/google/chrome/google-chrome', [chrome]))
        self.assertTrue(desktop.inhibitor_matches('Firefox', [firefox]))
        self.assertTrue(desktop.inhibitor_matches('org.mozilla.firefox', [firefox]))
        self.assertFalse(desktop.inhibitor_matches('Firefox', [chrome]))
        # A shared bin directory is not evidence of the same app.
        self.assertFalse(desktop.inhibitor_matches('/usr/bin/mpv', [tool]))
        self.assertEqual(desktop.inhibitor_apps({'appInhibitors': [{'app': ' x '}, {}, 'y', 3]}), ['x', 'y'])

    def test_inhibitor_policy_is_read_once_per_decision(self):
        policy = vs_policy.load_policy()
        self.assertFalse(policy.respect_inhibitors)
        policy.omarchy = True
        chrome = vs_processes.Process(10, 1, 1, ('chrome',), '/opt/google/chrome/chrome', ':1')
        slack = vs_processes.Process(20, 1, 1, ('slack',), '/opt/slack/slack', ':1')
        with mock.patch.object(engine, 'omarchy_idle_status') as status:
            self.assertIsNone(engine.inhibitor_vetoes(policy))  # Overridden by default: no query.
            status.assert_not_called()
            policy.respect_inhibitors = True
            status.return_value = {'stayAwake': False, 'appInhibitors': [
                {'app': '/opt/google/chrome/google-chrome', 'reason': 'Video Wake Lock'}]}
            vetoes = engine.inhibitor_vetoes(policy)
            self.assertEqual(engine.exemption(chrome, [chrome], policy, set(), vetoes=vetoes), 'keeping screen awake')
            self.assertIsNone(engine.exemption(slack, [slack], policy, set(), vetoes=vetoes))
            status.return_value = {'stayAwake': True, 'appInhibitors': []}
            self.assertEqual(engine.inhibitor_vetoes(policy), engine.KEEP_ALL)
            status.side_effect = RuntimeError('Omarchy idle status unavailable')
            self.assertEqual(engine.inhibitor_vetoes(policy), engine.KEEP_ALL)
            self.assertEqual(status.call_count, 3)

    def test_compositor_idle_has_no_recheck_timer(self):
        sent = []
        idle = vs_watch.CompositorIdle(60, send=sent.append, clock=lambda: 0)
        self.assertIsNone(idle.timeout())
        idle.inactive = True
        self.assertEqual(idle.timeout(), 0)
        idle.expire()
        self.assertIsNone(idle.timeout())  # Paused: nothing to wake up for.
        idle.media_changed()
        idle.activity()
        self.assertEqual(sent, ['SIGSTOP', 'SIGSTOP', 'SIGCONT'])
        self.assertIsNone(idle.timeout())

    def test_gaming_and_watching_exemptions(self):
        policy = vs_policy.load_policy()
        slack = vs_processes.Process(10, 1, 1, ('slack',), '/opt/slack', ':1')
        child = vs_processes.Process(11, 10, 2, ('helper',), '/opt/helper', '')
        discord = vs_processes.Process(12, 1, 1, ('discord',), '/opt/discord/Discord', ':1')
        chrome = vs_processes.Process(13, 1, 1, ('chrome',), '/opt/chrome', ':1')
        gaming = engine.View(gaming=True, visible=set())
        self.assertIsNone(engine.exemption(slack, [slack, child], policy, set(), gaming))
        self.assertIsNone(engine.exemption(chrome, [chrome], policy, set(), gaming))
        self.assertIsNone(engine.exemption(discord, [discord], policy, set(), gaming))
        policy.gaming_ignore = ['discord*']
        self.assertEqual(engine.exemption(discord, [discord], policy, set(), gaming), 'in gaming_ignore')
        gaming.visible = {11}
        self.assertEqual(engine.exemption(slack, [slack, child], policy, set(), gaming), 'on screen')
        # Watching: gaming_ignore does not apply; a visible window protects.
        self.assertIsNone(engine.exemption(discord, [discord], policy, set(), engine.View(visible=set())))
        self.assertEqual(engine.exemption(slack, [slack, child], policy, set(), engine.View(visible={10})),
                         'on screen')
        self.assertIsNone(engine.exemption(slack, [slack, child], policy, set()))

    def test_watching_protects_the_app_on_screen(self):
        display = f':visible-{os.getpid()}'
        shown = fixtures.IdleTests.browser(self, display, name='slack')
        hidden = fixtures.IdleTests.browser(self, display, name='slack')
        policy = vs_policy.load_policy()
        policy.protect = 'visible'
        with mock.patch.object(engine, 'own_display', return_value=True), \
             mock.patch.object(engine, 'visible_clients', return_value={shown[0]}):
            engine.app_signal('SIGSTOP', display, set(), policy)
        fixtures.IdleTests.assert_state(self, shown, False)
        fixtures.IdleTests.assert_state(self, hidden, True)
        policy.protect = 'none'
        engine.app_signal('SIGSTOP', display, set(), policy)
        fixtures.IdleTests.assert_state(self, shown + hidden, True)
        engine.app_signal('SIGCONT', display)
        fixtures.IdleTests.assert_state(self, shown + hidden, False)

    def test_watching_protects_only_the_focused_app(self):
        display = f':focused-{os.getpid()}'
        focused = fixtures.IdleTests.browser(self, display, name='slack')
        shown = fixtures.IdleTests.browser(self, display, name='slack')
        policy = vs_policy.load_policy()
        self.assertEqual(policy.protect, 'focused')
        log = io.StringIO()
        with mock.patch.object(engine, 'own_display', return_value=True), \
             mock.patch.object(engine, 'visible_clients', return_value={focused[0], shown[0]}) as visible, \
             mock.patch.object(engine, 'focused_clients', return_value={focused[0]}), \
             redirect_stdout(log):
            engine.app_signal('SIGSTOP', display, set(), policy)
            visible.assert_not_called()
        fixtures.IdleTests.assert_state(self, focused, False)
        fixtures.IdleTests.assert_state(self, shown, True)
        engine.app_signal('SIGCONT', display)
        with mock.patch.object(engine, 'own_display', return_value=True), \
             mock.patch.object(engine, 'focused_clients', return_value=None):
            engine.app_signal('SIGSTOP', display, set(), policy)
        fixtures.IdleTests.assert_state(self, focused + shown, False)

    def test_focused_clients(self):
        env = {'HYPRLAND_INSTANCE_SIGNATURE': 'example', 'WAYLAND_DISPLAY': 'wayland-1'}
        with mock.patch.dict(os.environ, env), mock.patch.object(desktop, 'hyprctl_json') as query:
            for answer, expected in (({'pid': 42}, {42}), ({}, set()), ({'pid': -1}, None), ([], None)):
                query.return_value = answer
                self.assertEqual(desktop.focused_clients(), expected)
            query.side_effect = ValueError
            self.assertIsNone(desktop.focused_clients())
        with mock.patch.dict(os.environ, {'DISPLAY': ':0'}), \
             mock.patch.object(subprocess, 'check_output') as query:
            os.environ.pop('WAYLAND_DISPLAY', None)
            query.side_effect = ['_NET_ACTIVE_WINDOW(WINDOW): window id # 0x1e00004\n',
                                 '_NET_WM_PID(CARDINAL) = 77\n']
            self.assertEqual(desktop.focused_clients(), {77})
            query.side_effect = ['_NET_ACTIVE_WINDOW(WINDOW): window id # 0x0\n']
            self.assertEqual(desktop.focused_clients(), set())

    def test_x11_unknown_is_distinct_from_no_windows(self):
        with mock.patch.object(subprocess, 'check_output') as query:
            query.return_value = '_NET_CLIENT_LIST(WINDOW): window id # \n'
            self.assertEqual(desktop.x11_clients(display=':92'), set())
            self.assertEqual(query.call_args.kwargs['env']['DISPLAY'], ':92')
            for active in ('0x0oops', '0x0, 0x1', '', '0x100000000'):
                query.return_value = '_NET_ACTIVE_WINDOW(WINDOW): window id # ' + active
                self.assertIsNone(desktop.x11_clients(True))
            query.return_value = '_NET_CLIENT_LIST(WINDOW): bad'
            self.assertIsNone(desktop.x11_clients())
            query.side_effect = ['_NET_ACTIVE_WINDOW(WINDOW): window id # 0x1',
                                 '_NET_WM_PID: not found.']
            self.assertIsNone(desktop.x11_clients(True))

    def test_preview_queries_once_per_display_and_keeps_focused_child(self):
        procs = {pid: vs_processes.Process(pid, parent, pid, ('slack',), '/bin/slack', display)
                 for pid, parent, display in [(11, 1, ':9'), (12, 11, ':9'), (13, 1, ':9'), (14, 1, ':8')]}
        log = io.StringIO()
        with mock.patch.object(sys, 'argv', ['background-suspend', 'list']), \
             mock.patch.object(engine, 'process_snapshot', return_value=procs), \
             mock.patch.object(vs_processes, 'app_scope', return_value=None), \
             mock.patch.object(engine, 'x11_clients', side_effect=[{12}, None]) as query, \
             redirect_stdout(log):
            self.assertEqual(app.main(), 0)
        self.assertEqual(query.call_args_list, [mock.call(True, ':9'), mock.call(True, ':8')])
        self.assertIn('11\t:9\tslack\t2\tkeep: focused', log.getvalue())
        self.assertIn('13\t:9\tslack\t1\tsuspend', log.getvalue())
        self.assertIn('14\t:8\tslack\t1\tkeep: window list unknown', log.getvalue())

    def test_focus_moves_to_another_family_during_late_fork(self):
        display = f':moving-{os.getpid()}'
        focused = fixtures.IdleTests.browser(self, display, name='slack')
        other = fixtures.IdleTests.browser(self, display, name='slack')
        snapshot = vs_processes.process_snapshot()
        full = {pid: snapshot[pid] for pid in focused + other}
        initial = {pid: proc for pid, proc in full.items() if pid != other[1]}
        with mock.patch.object(engine, 'process_snapshot', side_effect=[initial, full, full]), \
             mock.patch.object(engine, 'own_display', return_value=True), \
             mock.patch.object(engine, 'focused_clients', side_effect=[set(), {focused[1]}]):
            engine.app_signal('SIGSTOP', display, set())
        fixtures.IdleTests.assert_state(self, focused, False)
        fixtures.IdleTests.assert_state(self, other, True)
        engine.app_signal('SIGCONT', display)

    def test_input_during_a_pause_abandons_it(self):
        display = f':abandon-{os.getpid()}'
        pids = fixtures.IdleTests.browser(self, display, name='slack')
        policy = vs_policy.load_policy()
        policy.protect_media = []
        policy.protect = 'none'
        engine.app_signal('SIGSTOP', display, set(), policy, interrupted=lambda: True)
        fixtures.IdleTests.assert_state(self, pids, False)
        answers = iter([False, True])  # Back after discovery, before signalling.
        engine.app_signal('SIGSTOP', display, set(), policy, interrupted=lambda: next(answers))
        fixtures.IdleTests.assert_state(self, pids, False)

    def test_interrupted_pid_batch_only_resumes_attempted_targets(self):
        display = f':partial-{os.getpid()}'
        family = fixtures.IdleTests.browser(self, display)
        policy = vs_policy.load_policy()
        policy.protect = 'none'
        with mock.patch.object(signal, 'pidfd_send_signal', wraps=signal.pidfd_send_signal) as send:
            engine.app_signal('SIGSTOP', display, set(), policy, interrupted=lambda: send.called)
            self.assertEqual([call.args[1] for call in send.call_args_list],
                             [signal.SIGSTOP, signal.SIGCONT])
        fixtures.IdleTests.assert_state(self, family, False)
        self.assertFalse(suspension.Journal(suspension.runtime_dir() / 'stops.json').records)

    def test_each_initial_target_pinned_once_and_resume_needs_no_scan(self):
        display = f':many-{os.getpid()}'
        families = [fixtures.IdleTests.browser(self, display) for _ in range(4)]
        policy = vs_policy.load_policy()
        policy.protect = 'none'
        with mock.patch.object(engine, 'pin', wraps=engine.pin) as pin, \
             mock.patch.object(engine, 'process_snapshot', wraps=engine.process_snapshot) as scan:
            engine.app_signal('SIGSTOP', display, set(), policy)
            self.assertCountEqual([call.args[0].pid for call in pin.call_args_list],
                                  [pid for family in families for pid in family])
            self.assertEqual(scan.call_count, 2)
            engine.app_signal('SIGCONT', display)
            self.assertEqual(scan.call_count, 2)

    def test_late_exemption_releases_the_entire_family(self):
        display = f':late-protected-{os.getpid()}'
        root, child = fixtures.IdleTests.browser(self, display, name='slack', child_name='ffmpeg')
        policy = vs_policy.load_policy()
        full = vs_processes.process_snapshot()
        initial = {root: full[root]}
        registered = []
        for reason in ('ignore', 'playing', 'visible', 'worker', 'display'):
            policy.ignore = ['ffmpeg'] if reason == 'ignore' else []
            policy.worker_exceptions = reason == 'worker'
            policy.protect = 'visible' if reason == 'visible' else 'none'
            policy.protect_media = ['*'] if reason == 'playing' else []
            if reason == 'display':
                full[child].display = ':elsewhere'
            with mock.patch.object(engine, 'process_snapshot', side_effect=[initial, full, full]), \
                 mock.patch.object(engine, 'own_display', return_value=True), \
                 mock.patch.object(engine, 'visible_clients', side_effect=[set(), {child}]), \
                 mock.patch.object(signal, 'pidfd_send_signal', wraps=signal.pidfd_send_signal) as send:
                engine.app_signal('SIGSTOP', display, {child}, policy, registered.append)
                self.assertEqual([c.args[1] for c in send.call_args_list],
                                 [signal.SIGSTOP, signal.SIGCONT], reason)
                fixtures.IdleTests.assert_state(self, [root, child], False)
        self.assertEqual([p.pid for p in registered], [child])

    def test_late_children_are_stopped_too(self):
        display = f':late-{os.getpid()}'
        pids = fixtures.IdleTests.browser(self, display, name='slack')
        policy = vs_policy.load_policy()
        policy.protect_media = []
        policy.protect = 'none'
        snapshot = vs_processes.process_snapshot
        calls = []

        def hide_child():
            # The first scan misses the child, as if it forked just after.
            found = snapshot()
            calls.append(None)
            if len(calls) == 1:
                found.pop(pids[1], None)
            return found

        with mock.patch.object(engine, 'process_snapshot', side_effect=hide_child):
            engine.app_signal('SIGSTOP', display, set(), policy)
        fixtures.IdleTests.assert_state(self, pids, True)
        engine.app_signal('SIGCONT', display)
        fixtures.IdleTests.assert_state(self, pids, False)

    def test_chromium_helpers_are_never_roots(self):
        policy = vs_policy.load_policy()
        renderer = vs_processes.Process(20, 1, 1, ('/opt/google/chrome/chrome', '--type=renderer'),
                               '/opt/google/chrome/chrome', ':1')
        main = vs_processes.Process(21, 1, 1, ('/opt/google/chrome/chrome',), '/opt/google/chrome/chrome', ':1')
        with mock.patch.object(vs_processes, 'app_scope', return_value=None):
            roots = [root.pid for root, _, _ in vs_processes.app_families({20: renderer, 21: main}, policy)]
        self.assertEqual(roots, [21])

    def test_gaming_skips_unchanged_screen_and_media(self):
        policy = vs_policy.load_policy()
        view = engine.View(gaming=True)
        with mock.patch.object(vs_watch, 'app_signal') as send, \
             mock.patch.object(vs_watch, 'visible_clients', side_effect=[set(), set(), {123}]):
            vs_watch.gaming_apply(policy, set(), ':1', view, force=True)
            vs_watch.gaming_apply(policy, set(), ':1', view)
            vs_watch.gaming_apply(policy, set(), ':1', view)
        self.assertEqual(send.call_count, 2)
        self.assertEqual(send.call_args.kwargs['view'].visible, {123})

    def test_unknown_visibility_releases_protected_display(self):
        display = f':unknown-{os.getpid()}'
        family = fixtures.IdleTests.browser(self, display)
        policy = vs_policy.load_policy()
        policy.protect = 'none'
        engine.app_signal('SIGSTOP', display, set(), policy)
        fixtures.IdleTests.assert_state(self, family, True)
        policy.protect = 'visible'
        engine.app_signal('SIGSTOP', display, set(), policy)
        fixtures.IdleTests.assert_state(self, family, False)

    def test_incomplete_visibility_is_unknown(self):
        monitor = {'activeWorkspace': {'name': '1'}, 'specialWorkspace': {'name': ''}}
        client = {'pid': 10, 'workspace': {'name': '1'}}
        with mock.patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE='test', WAYLAND_DISPLAY='test'), \
             mock.patch.object(desktop, 'hyprctl_json') as query:
            for monitors, clients in (([], []), ([{}], [client]), ([monitor], [{'pid': 10}]),
                                      ([monitor], [{'workspace': {'name': []}}])):
                query.side_effect = [monitors, clients]
                self.assertIsNone(desktop.visible_clients())
            query.side_effect = [[monitor], []]
            self.assertEqual(desktop.visible_clients(), set())

    def test_visible_clients_follow_shown_workspaces(self):
        env = {'HYPRLAND_INSTANCE_SIGNATURE': 'example', 'WAYLAND_DISPLAY': 'wayland-1'}
        monitors = [{'activeWorkspace': {'id': 1, 'name': '1'},
                     'specialWorkspace': {'id': 0, 'name': ''}},
                    {'activeWorkspace': {'id': 3, 'name': '3'},
                     'specialWorkspace': {'name': 'special:scratchpad'}}]
        clients = [{'pid': 10, 'workspace': {'name': '1'}},
                   {'pid': 11, 'workspace': {'name': '2'}},
                   {'pid': 12, 'workspace': {'name': 'special:scratchpad'}},
                   {'pid': 13, 'workspace': {'name': '2'}, 'pinned': True},
                   {'pid': 14, 'workspace': {'name': '3'}, 'hidden': True},
                   {'pid': 15, 'workspace': {'name': '3'}, 'mapped': False}]
        with mock.patch.dict(os.environ, env), mock.patch.object(subprocess, 'check_output') as query:
            query.side_effect = lambda args, timeout: json.dumps(monitors if args[-1] == 'monitors' else clients)
            self.assertEqual(desktop.visible_clients(), {10, 12, 13})
            query.side_effect = lambda args, timeout: '[{"workspace":{"name":"1"},"pid":-1}]' \
                if args[-1] == 'clients' else json.dumps(monitors)
            self.assertIsNone(desktop.visible_clients())
        with mock.patch.dict(os.environ, {'WAYLAND_DISPLAY': 'wayland-1'}):
            os.environ.pop('HYPRLAND_INSTANCE_SIGNATURE', None)
            self.assertIsNone(desktop.visible_clients())

    def test_new_settings_and_the_obsolete_gaming_list(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'policy.toml'
            config.write_text('gaming = ["slack"]\n')
            policy = vs_policy.load_policy(config)
            self.assertEqual(policy.gaming_ignore, [])
            self.assertEqual((policy.gaming_seconds, policy.protect, policy.debug), (30, 'focused', False))
            config.write_text('gaming_ignore = []\ngaming_seconds = 0\nprotect = "focused"\ndebug = true\n')
            policy = vs_policy.load_policy(config)
            self.assertEqual((policy.gaming_ignore, policy.gaming_seconds, policy.protect, policy.debug),
                             ([], 0, 'focused', True))
            for old, mode in (('true', 'visible'), ('false', 'none')):
                config.write_text(f'protect_visible = {old}\n')
                self.assertEqual(vs_policy.load_policy(config).protect, mode)
            for text in ('gaming_seconds = -1', 'gaming_seconds = 1.5', 'protect_visible = 1', 'protect = "all"', 'protect = true',
                         'gaming_ignore = "discord"', 'restore_dialog_seconds = -1',
                         'restore_dialog_seconds = true', 'restore_dialog_seconds = 3601'):
                config.write_text(text)
                with self.assertRaises(ValueError):
                    vs_policy.load_policy(config)

    def test_minutes_and_cli_override(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'policy.toml'
            for value in ('0', 'true', '71583', '-1', '1.5'):
                config.write_text('idle_minutes=' + value)
                with self.assertRaises(ValueError):
                    vs_policy.load_policy(config)
            config.write_text('idle_minutes=23')
            for extra, minutes in (([], 23), (['--minutes', '5'], 5)):
                argv = ['background-suspend', 'run', '--config', str(config), *extra]
                with mock.patch.object(sys, 'argv', argv), mock.patch.object(app, 'watch', return_value=None) as watch, \
                     mock.patch.object(signal, 'signal'):
                    self.assertEqual(app.main(), 0)
                    self.assertEqual(watch.call_args.args[0], minutes * 60)

    def test_idle_helper_failure_propagates(self):
        policy = vs_policy.load_policy()
        policy.protect_media = []
        popen = subprocess.Popen
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(vs_watch, 'XSOCKETS', Path(directory)), \
             mock.patch.dict(os.environ, {'WAYLAND_DISPLAY': ''}), \
             mock.patch.object(vs_watch, 'displays', return_value={':vs-fake': (1, 2)}), \
             mock.patch.object(vs_watch, 'app_signal'), \
             mock.patch.object(vs_watch.subprocess, 'Popen', side_effect=lambda *a, **kw: popen(
                 [sys.executable, '-c', 'print("device id=1")'], stdout=subprocess.PIPE)), \
             self.assertRaisesRegex(RuntimeError, 'idle monitoring lost'):
            vs_watch.watch(300, policy)
