"""Gaming mode operates only on disposable browser-named fixture processes."""
import os
import socket
import unittest
from unittest import mock
import test_background_suspend as fixtures
app = fixtures.app


class GamingTests(unittest.TestCase):
    browser = fixtures.IdleTests.browser
    assert_state = fixtures.IdleTests.assert_state

    def setUp(self):
        self.display = f':gaming-{os.getpid()}'
        self.enterContext(mock.patch.object(app, 'gaming_display', return_value=self.display))
        self.enterContext(mock.patch.object(app, 'mapped_clients', return_value=set()))
        # Never subscribe to the real desktop's Hyprland events.
        self.enterContext(mock.patch.object(app, 'hyprland_events', return_value=None))

    def test_no_media_immediate_suspend_then_exit_resumes(self):
        display = self.display
        pids = self.browser(display, name='slack')
        policy = app.load_policy()
        policy.gaming = ['slack']
        policy.suspend_media = ['*']

        def pause():
            self.assert_state(pids, True)
            raise SystemExit(0)

        # No media and no window events: one decision, then sleep without a timer.
        with mock.patch.object(app.signal, 'pause', side_effect=pause) as waited:
            with self.assertRaises(SystemExit):
                app.gaming_watch(policy)
        waited.assert_called_once()
        self.assert_state(pids, False)

    def test_media_changes_and_monitor_failure_resume(self):
        display = self.display
        playing = self.browser(display, name='slack')
        idle = self.browser(display, name='slack')
        ignored = self.browser(display, name='chromium')
        policy = app.load_policy()
        policy.gaming = ['slack']
        policy.ignore = ['chromium']
        send = app.app_signal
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
        with mock.patch.object(app.subprocess, 'Popen', return_value=media), \
             mock.patch.object(app, 'app_signal', side_effect=apply):
            with self.assertRaisesRegex(RuntimeError, 'Media watcher ended'):
                app.gaming_watch(policy)
        self.assertEqual(calls, [('SIGSTOP', None), ('SIGSTOP', {playing[0]}), ('SIGSTOP', set()),
                                 ('SIGSTOP', None), ('SIGCONT', None)])
        media.terminate.assert_called_once()
        self.assert_state(playing + idle, False)

    def test_window_events_drive_decisions_without_a_timer(self):
        policy = app.load_policy()
        policy.gaming = ['slack']
        policy.suspend_media = ['*']
        ours, hyprland = socket.socketpair()
        self.addCleanup(hyprland.close)
        events = [b'activewindow>>foot,~\n', b'openwindow>>1,1,slack,Slack\n', b'closewindow>>1\n']
        calls = []

        def apply(name, *args, **kwargs):
            calls.append((name, kwargs.get('windows')))
            if name != 'SIGSTOP':
                return
            # Irrelevant events cause no decision; window changes do.
            while events:
                line = events.pop(0)
                hyprland.sendall(line)
                if not line.startswith(b'activewindow'):
                    return
            hyprland.close()

        with mock.patch.object(app, 'hyprland_events', return_value=ours), \
             mock.patch.object(app, 'mapped_clients', side_effect=[set(), {7}, set()]), \
             mock.patch.object(app, 'app_signal', side_effect=apply):
            with self.assertRaisesRegex(RuntimeError, 'Hyprland event socket closed'):
                app.gaming_watch(policy)
        self.assertEqual(calls, [('SIGSTOP', set()), ('SIGSTOP', {7}), ('SIGSTOP', set()), ('SIGCONT', None)])

    def test_suspension_failure_still_resumes(self):
        policy = app.load_policy()
        policy.gaming = ['slack']
        policy.suspend_media = ['*']
        with mock.patch.object(app, 'app_signal', side_effect=[RuntimeError('signal failed'), None]) as send:
            with self.assertRaisesRegex(RuntimeError, 'signal failed'):
                app.gaming_watch(policy)
        self.assertEqual([c.args[0] for c in send.call_args_list], ['SIGSTOP', 'SIGCONT'])


if __name__ == '__main__':
    unittest.main()
