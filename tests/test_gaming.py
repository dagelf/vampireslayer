"""Gaming mode operates only on disposable fixture processes."""
import os
import socket
import unittest
from unittest import mock

import test_background_suspend as fixtures
from isolated import IsolatedTest

import vs_engine as engine
import vs_policy
import vs_processes
import vs_watch


class GamingTests(IsolatedTest):
    browser = fixtures.IdleTests.browser
    assert_state = fixtures.IdleTests.assert_state

    def setUp(self):
        super().setUp()
        self.display = f':gaming-{os.getpid()}'
        self.enterContext(mock.patch.object(vs_watch, 'gaming_display', return_value=self.display))
        self.enterContext(mock.patch.object(vs_watch, 'visible_clients', return_value=set()))
        # Never subscribe to the real desktop's Hyprland events.
        self.enterContext(mock.patch.object(vs_watch, 'hyprland_events', return_value=None))

    def policy(self, seconds=0):
        policy = vs_policy.load_policy()
        policy.gaming_seconds = seconds
        policy.protect_media = []
        return policy

    def test_off_screen_apps_pause_then_resume_when_shown_and_on_exit(self):
        slack = self.browser(self.display, name='slack')
        discord = self.browser(self.display, name='discord')
        chrome = self.browser(self.display, name='chrome')
        policy = self.policy()
        policy.gaming_ignore = ['discord*']
        view = engine.View(gaming=True, delay=0)
        vs_watch.gaming_apply(policy, set(), self.display, view, force=True)
        # Browsers are no longer special; gaming_ignore keeps Discord running.
        self.assert_state(slack + chrome, True)
        self.assert_state(discord, False)
        with mock.patch.object(vs_watch, 'visible_clients', return_value={slack[1]}):
            vs_watch.gaming_apply(policy, set(), self.display, view)
        self.assert_state(slack, False)  # A window of the family came on screen.
        self.assert_state(chrome, True)
        engine.app_signal('SIGCONT', self.display)
        self.assert_state(chrome, False)

    def test_nothing_to_wait_for_sleeps_without_a_timer(self):
        pids = self.browser(self.display, name='slack')

        def pause():
            self.assert_state(pids, True)
            raise SystemExit(0)

        # No media, no window events and nothing due: one decision, then sleep.
        with mock.patch.object(vs_watch.signal, 'pause', side_effect=pause) as waited, \
             self.assertRaises(SystemExit):
            vs_watch.gaming_watch(self.policy())
        waited.assert_called_once()
        self.assert_state(pids, False)

    def test_hidden_app_waits_for_its_deadline(self):
        root = vs_processes.Process(10, 1, 5, ('slack',), '/opt/slack/slack', self.display)
        policy = self.policy(seconds=30)
        view = engine.View(gaming=True, visible=set(), delay=30)
        self.assertEqual(engine.exemption(root, [root], policy, set(), view), 'off screen for less than 30 s')
        self.assertEqual(view.next_deadline, view.now + 30)
        view.now += 29
        self.assertIsNotNone(engine.exemption(root, [root], policy, set(), view))
        view.now += 1
        self.assertIsNone(engine.exemption(root, [root], policy, set(), view))
        # Coming on screen restarts the wait.
        view.visible = {10}
        self.assertEqual(engine.exemption(root, [root], policy, set(), view), 'on screen')
        view.visible = set()
        self.assertIsNotNone(engine.exemption(root, [root], policy, set(), view))

    def test_playback_does_not_restart_hidden_timer_or_transfer_it_to_a_reused_pid(self):
        policy = self.policy(30)
        policy.protect_media = ['*']
        root = vs_processes.Process(10, 1, 5, ('slack',), '/opt/slack/slack', self.display)
        view = engine.View(gaming=True, visible=set(), delay=30)
        self.assertEqual(engine.exemption(root, [root], policy, {10}, view), 'playing')
        view.forget_unseen()
        self.assertIsNone(view.next_deadline)
        view.now += 31
        self.assertIsNone(engine.exemption(root, [root], policy, set(), view))
        view.forget_unseen()
        root.started += 1
        self.assertIsNotNone(engine.exemption(root, [root], policy, set(), view))
        view.forget_unseen()
        self.assertEqual(view.hidden_since, {(10, 6): view.now})
        view.forget_unseen()
        self.assertFalse(view.hidden_since)

    def test_deadline_wakes_the_loop_once(self):
        policy = self.policy(seconds=30)
        calls = []

        def apply(name, *args, **kwargs):
            calls.append(name)
            view = kwargs.get('view')
            if name == 'SIGSTOP' and len(calls) == 1:
                view.next_deadline = view.now  # Due immediately.
            elif name == 'SIGSTOP':
                raise RuntimeError('second decision')

        with mock.patch.object(vs_watch, 'app_signal', side_effect=apply), \
             self.assertRaisesRegex(RuntimeError, 'second decision'):
            vs_watch.gaming_watch(policy)
        self.assertEqual(calls, ['SIGSTOP', 'SIGSTOP', 'SIGCONT'])

    def test_media_changes_and_monitor_failure_resume(self):
        display = self.display
        playing = self.browser(display, name='slack')
        idle = self.browser(display, name='slack')
        ignored = self.browser(display, name='chromium')
        policy = vs_policy.load_policy()
        policy.gaming_seconds = 0
        policy.protect_media = ['*']
        policy.ignore = ['chromium']
        send = engine.app_signal
        calls = []
        read, write = os.pipe()
        feed = [f'[{playing[0]}]\n', '[]\n', 'null\n']

        def apply(name, target, current=None, *args, **kwargs):
            self.assertEqual(target, display)
            send(name, target, current, *args, **kwargs)
            calls.append((name, current))
            self.assert_state(ignored, False)
            self.assert_state(playing, name == 'SIGSTOP' and current is not None and playing[0] not in current)
            self.assert_state(idle, name == 'SIGSTOP' and current is not None)
            if name == 'SIGSTOP':  # One media event per decision, then end of stream.
                if feed:
                    os.write(write, feed.pop(0).encode())
                else:
                    os.close(write)

        media = mock.Mock(stdout=os.fdopen(read, 'rb', buffering=0))
        self.addCleanup(media.stdout.close)
        real_popen = vs_watch.subprocess.Popen

        def popen(command, *args, **kwargs):
            # Fake only the media watcher; socket discovery still runs ss.
            if 'media-watch' in command:
                return media
            return real_popen(command, *args, **kwargs)

        with mock.patch.object(vs_watch.subprocess, 'Popen', side_effect=popen), \
             mock.patch.object(vs_watch, 'app_signal', side_effect=apply), \
             self.assertRaisesRegex(RuntimeError, 'Media watcher ended'):
            vs_watch.gaming_watch(policy)
        self.assertEqual(calls, [('SIGSTOP', None), ('SIGSTOP', {playing[0]}), ('SIGSTOP', set()),
                                 ('SIGSTOP', None), ('SIGCONT', None)])
        media.terminate.assert_called_once()
        self.assert_state(playing + idle, False)

    def test_hidden_open_forces_one_decision_per_batch(self):
        ours, hyprland = socket.socketpair()
        self.addCleanup(hyprland.close)
        calls, screens = [], []

        def screen():
            screens.append(None)
            if len(screens) == 2:
                # Hidden opens must schedule discovery even with unchanged visible PIDs.
                hyprland.sendall(b'workspacev2>>2,2\n')
                return set()
            return set() if len(screens) == 1 else {7}

        def apply(name, *args, **kwargs):
            calls.append((name, kwargs['view'].visible if 'view' in kwargs else None))
            if name == 'SIGSTOP' and len(calls) == 1:
                # Focus changes are not screen changes and are not read.
                hyprland.sendall(b'activewindow>>foot,~\nopenwindow>>1,2,slack,Slack\nopenwindow>>2,2,other,Other\n')
            elif name == 'SIGSTOP' and len(calls) == 3:
                hyprland.close()

        with mock.patch.object(vs_watch, 'hyprland_events', return_value=ours), \
             mock.patch.object(vs_watch, 'visible_clients', side_effect=screen), \
             mock.patch.object(vs_watch, 'app_signal', side_effect=apply), \
             self.assertRaisesRegex(RuntimeError, 'Hyprland event socket closed'):
            vs_watch.gaming_watch(self.policy())
        self.assertEqual(calls, [('SIGSTOP', set()), ('SIGSTOP', set()), ('SIGSTOP', {7}), ('SIGCONT', None)])
        self.assertEqual(len(screens), 3)

    def test_new_hidden_family_gets_its_own_deadline(self):
        policy = self.policy(30)
        view = engine.View(gaming=True, delay=30)
        windows = set()
        with mock.patch.object(vs_watch, 'visible_clients', return_value=windows), \
             mock.patch.object(vs_watch, 'time') as clock:
            now = clock.monotonic
            now.return_value = 10
            self.assertIsNone(vs_watch.gaming_apply(policy, set(), self.display, view))
            family = self.browser(self.display, name='slack')
            now.return_value = 11
            self.assertEqual(vs_watch.gaming_apply(policy, set(), self.display, view, force=True), 41)
            now.return_value = 40
            self.assertEqual(vs_watch.gaming_apply(policy, set(), self.display, view, force=True), 41)
            self.assert_state(family, False)
            now.return_value = 41
            vs_watch.gaming_apply(policy, set(), self.display, view)
            windows.add(family[1])
        self.assert_state(family, True)
        with mock.patch.object(vs_watch, 'visible_clients', return_value=windows):
            vs_watch.gaming_apply(policy, set(), self.display, view)
        self.assert_state(family, False)
        self.assertFalse(view.hidden_since)

    def test_worker_exit_rechecks_hidden_family(self):
        policy = self.policy()
        policy.worker_exceptions = True
        family = self.browser(self.display, name='code', child_name='node')
        calls = []

        def apply(name, *args, **kwargs):
            engine.app_signal(name, *args, **kwargs)
            if name == 'SIGSTOP':
                calls.append(name)
                if len(calls) == 1:
                    self.assert_state(family, False)
                    os.kill(family[1], vs_watch.signal.SIGKILL)
                else:
                    self.assert_state(family[:1], True)
                    raise SystemExit

        with mock.patch.object(vs_watch, 'app_signal', side_effect=apply), \
             mock.patch.object(vs_watch.signal, 'pause', side_effect=AssertionError('no worker fd')), \
             self.assertRaises(SystemExit):
            vs_watch.gaming_watch(policy)
        self.assertEqual(len(calls), 2)
        self.assert_state(family[:1], False)

    def test_queued_window_change_cancels_stale_pause(self):
        ours, hyprland = socket.socketpair()
        self.addCleanup(hyprland.close)
        family = self.browser(self.display, name='slack')
        screens = iter([set(), {family[0]}])

        def screen():
            current = next(screens)
            if not current:
                hyprland.sendall(b'workspace>>2\n')
            else:
                hyprland.close()
            return current

        with mock.patch.object(vs_watch, 'hyprland_events', return_value=ours), \
             mock.patch.object(vs_watch, 'visible_clients', side_effect=screen), \
             mock.patch.object(engine.signal, 'pidfd_send_signal') as send, \
             self.assertRaisesRegex(RuntimeError, 'socket closed'):
            vs_watch.gaming_watch(self.policy())
        send.assert_not_called()

    def test_unknown_screen_never_pauses(self):
        with mock.patch.object(vs_watch, 'visible_clients', return_value=None), \
             mock.patch.object(vs_watch, 'app_signal') as send, \
             self.assertRaisesRegex(RuntimeError, 'on screen'):
            vs_watch.gaming_apply(self.policy(), set(), ':1', engine.View(gaming=True), force=True)
        send.assert_not_called()
        root = vs_processes.Process(10, 1, 5, ('slack',), '/opt/slack/slack', ':1')
        self.assertEqual(engine.exemption(root, [root], self.policy(), set(), engine.View(gaming=True)),
                         'window list unknown')

    def test_suspension_failure_still_resumes(self):
        with mock.patch.object(vs_watch, 'app_signal', side_effect=[RuntimeError('signal failed'), None]) as send, \
             self.assertRaisesRegex(RuntimeError, 'signal failed'):
            vs_watch.gaming_watch(self.policy())
        self.assertEqual([c.args[0] for c in send.call_args_list], ['SIGSTOP', 'SIGCONT'])


if __name__ == '__main__':
    unittest.main()
