"""Gaming mode operates only on disposable browser-named fixture processes."""
import io
import os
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

    def test_no_media_immediate_suspend_then_exit_resumes(self):
        display = self.display
        pids = self.browser(display, name='slack')
        policy = app.load_policy()
        policy.gaming = ['slack']
        policy.suspend_media = ['*']

        def pause(_delay):
            with mock.patch.object(app.time, 'sleep', original_sleep):
                self.assert_state(pids, True)
            raise SystemExit(0)

        original_sleep = app.time.sleep
        with mock.patch.object(app.time, 'sleep', side_effect=pause):
            with self.assertRaises(SystemExit):
                app.gaming_watch(policy)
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

        def apply(name, target, current=None, *args, **kwargs):
            self.assertEqual(target, display)
            send(name, target, current, *args, **kwargs)
            calls.append((name, current))
            self.assert_state(ignored, False)
            self.assert_state(playing, name == 'SIGSTOP' and current is not None and playing[0] not in current)
            self.assert_state(idle, name == 'SIGSTOP' and current is not None)

        media = mock.Mock(stdout=io.BytesIO(f'[{playing[0]}]\n[]\nnull\n'.encode()))
        with mock.patch.object(app.subprocess, 'Popen', return_value=media), \
             mock.patch.object(app.select, 'select', return_value=([media.stdout], [], [])), \
             mock.patch.object(app, 'app_signal', side_effect=apply):
            with self.assertRaisesRegex(RuntimeError, 'Media watcher ended'):
                app.gaming_watch(policy)
        self.assertEqual(calls, [('SIGSTOP', {playing[0]}), ('SIGSTOP', set()), ('SIGSTOP', None), ('SIGCONT', None)])
        media.terminate.assert_called_once()
        self.assert_state(playing + idle, False)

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
