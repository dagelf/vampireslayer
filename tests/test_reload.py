"""Real inotify events, synthetic displays and no live desktop signals."""
import os
import select
import sys
import tempfile
from pathlib import Path
from unittest import mock

from isolated import IsolatedTest
from test_background_suspend import app

import vs_watch
from vs_policy import PolicyWatch


class ReloadTests(IsolatedTest):
    def setUp(self):
        super().setUp()
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.base / 'settings.toml'
        self.path.write_text('idle_minutes=1\nprotect_media=[]\nprotect="visible"\n')
        self.config = self.enterContext(PolicyWatch(self.path))
        self.policy = self.config.initial()

    def reload(self):
        self.assertTrue(select.select([self.config], [], [], 1)[0])
        return self.config.reload()

    def test_write_replace_invalid_repair_and_noise(self):
        with self.path.open('w') as stream:
            stream.write('protect="none"')
            stream.flush()
            self.assertFalse(select.select([self.config], [], [], 0)[0])
        last = self.reload()
        self.assertEqual(last.protect, 'none')
        (self.base / 'unrelated').write_text('debug=true')
        self.assertIsNone(self.reload())
        for contents in ('debug=', 'idle_minutes=0', 'debug="yes"'):
            self.path.write_text(contents)
            self.assertIsNone(self.reload())
            self.assertIs(self.config.current, last)
        for minutes in (3, 5):
            replacement = self.base / 'temp'
            replacement.write_text(f'idle_minutes={minutes}')
            replacement.replace(self.path)
            self.assertEqual(self.reload().idle_minutes, minutes)
        self.path.unlink()
        self.path.write_text('debug=true')
        self.assertTrue(self.reload().debug)

    def test_protect_visible_wins_on_reload_until_removed(self):
        from test_plugin import service

        for text, mode in (('protect = "visible"\nprotect_visible = false', 'none'),
                           ('protect_visible = true\nprotect = "none"', 'visible'),
                           ('# protect = "focused"', 'focused')):
            self.path.write_text(text)
            state = service.settings(self.reload())
            self.assertEqual(state['protect'], mode)
            self.assertEqual(state['protectVisible'], mode == 'visible')
        self.path.write_text('protect_visible = "false"\nprotect = "none"')
        self.assertIsNone(self.reload())
        self.assertEqual(self.config.current.protect, 'focused')

    def test_first_user_save_supersedes_defaults(self):
        user = self.base / 'new' / self.path.name
        with PolicyWatch(user, self.path) as config:
            self.assertEqual(config.initial().idle_minutes, 1)
            user.write_text('idle_minutes=4')
            self.assertEqual(config.reload().idle_minutes, 4)
            self.path.write_text('idle_minutes=6')
            self.assertIsNone(config.reload())
            self.assertEqual(config.current.idle_minutes, 4)

    def test_watching_rechecks_idle_and_releases_before_rearming(self):
        display = ':reload'
        read, write = os.pipe()
        self.addCleanup(os.close, write)
        stream = self.enterContext(os.fdopen(read, 'rb', buffering=0))
        child = mock.Mock(stdout=stream)
        os.write(write, b'idle\n')
        calls = []

        def send(name, scope=None, playing=None, policy=None, *args, **kwargs):
            calls.append((name, policy.protect == 'visible'))
            if name == 'SIGSTOP':
                if policy.protect == 'visible':
                    self.path.write_text('idle_minutes=1\nprotect_media=[]\nprotect="none"')
                else:
                    self.path.write_text('idle_minutes=2\nprotect_media=[]')

        def session(*args):
            return vs_watch.WaylandSession(*args)

        with mock.patch.dict(os.environ, {'WAYLAND_DISPLAY': ''}), \
             mock.patch.object(vs_watch, 'XSOCKETS', self.base / 'sockets'), \
             mock.patch.object(vs_watch, 'displays', return_value={display: (1, 2)}), \
             mock.patch.object(vs_watch, 'Session', side_effect=session), \
             mock.patch.object(vs_watch.subprocess, 'Popen', return_value=child), \
             mock.patch.object(vs_watch, 'app_signal', side_effect=send):
            vs_watch.XSOCKETS.mkdir()
            updated = vs_watch.watch(60, self.policy, config=self.config)
        self.assertEqual(updated.idle_minutes, 2)
        self.assertEqual(calls, [('SIGCONT', True), ('SIGSTOP', True),
                                 ('SIGSTOP', False), ('SIGCONT', False)])
        child.terminate.assert_called_once()

    def test_gaming_recomputes_even_without_a_window_event(self):
        calls = []

        def apply(policy, playing, display, view, force, **kwargs):
            calls.append((view.delay, force))
            if len(calls) == 1:
                self.path.write_text('gaming_seconds=4\nprotect_media=[]')
            else:
                self.path.write_text('gaming_seconds=4\nprotect_media=["*"]')

        with mock.patch.object(vs_watch, 'gaming_display', return_value=':reload'), \
             mock.patch.object(vs_watch, 'hyprland_events', return_value=None), \
             mock.patch.object(vs_watch, 'gaming_apply', side_effect=apply), \
             mock.patch.object(vs_watch, 'app_signal') as send:
            updated = vs_watch.gaming_watch(self.policy, config=self.config)
        self.assertEqual(calls, [(30, True), (4, True)])
        self.assertTrue(updated.needs_media)
        send.assert_called_once_with('SIGCONT', ':reload')

    def test_stuck_helper_is_killed_reaped_and_closed(self):
        child = mock.Mock()
        child.wait.side_effect = [vs_watch.subprocess.TimeoutExpired('helper', 1), 0]
        vs_watch.stop_helper(child)
        child.terminate.assert_called_once()
        child.kill.assert_called_once()
        self.assertEqual(child.wait.call_count, 2)
        child.stdout.close.assert_called_once()

    def test_save_starts_and_stops_media_monitor_without_polling(self):
        sockets = self.base / 'sockets'
        sockets.mkdir()
        read, write = os.pipe()
        self.addCleanup(os.close, write)
        media = mock.Mock(stdout=self.enterContext(os.fdopen(read, 'rb', buffering=0)))
        with mock.patch.dict(os.environ, {'WAYLAND_DISPLAY': ''}), \
             mock.patch.object(vs_watch, 'XSOCKETS', sockets), \
             mock.patch.object(vs_watch, 'app_signal'), \
             mock.patch.object(vs_watch.subprocess, 'Popen', return_value=media) as start:
            self.path.write_text('protect_media=["*"]')
            enabled = vs_watch.watch(60, self.policy, config=self.config)
            start.assert_not_called()
            self.assertTrue(enabled.needs_media)
            self.path.write_text('protect_media=[]')
            disabled = vs_watch.watch(60, enabled, config=self.config)
            start.assert_called_once()
            self.assertEqual(start.call_args.args[0][-1], 'media-watch')
            media.terminate.assert_called_once()
            self.assertFalse(disabled.needs_media)
            self.path.write_text('idle_minutes=2')
            vs_watch.watch(60, disabled, config=self.config)
            start.assert_called_once()

    def test_cli_overrides_survive_reload(self):
        def watch(seconds, policy, config):
            self.path.write_text('idle_minutes=3\nignore=["slack"]')
            updated = config.reload()
            self.assertEqual(updated.idle_minutes, 7)
            self.assertEqual(updated.ignore, ['slack', 'code'])
            self.assertTrue(updated.omarchy)
            self.assertTrue(updated.worker_exceptions)
            self.assertEqual(updated.protect_media, ['chrome'])

        argv = ['background-suspend', 'run', '--config', str(self.path), '--minutes', '7',
                '--ignore', 'code', '--worker-exceptions', '--omarchy', '--protect-media', 'chrome']
        with mock.patch.object(sys, 'argv', argv), mock.patch.object(app, 'watch', side_effect=watch), \
             mock.patch.object(app.signal, 'signal'):
            self.assertEqual(app.main(), 0)

    def test_widget_observes_saved_policy_without_unit_change(self):
        from gi.repository import GLib
        from test_plugin import service
        self.assertEqual(service.settings(self.policy)['idleMinutes'], 1)
        loop = GLib.MainLoop()
        states = []

        def saved(fd, condition):
            updated = self.config.reload()
            if updated:
                states.append(service.settings(updated))
                loop.quit()
            return True

        source = GLib.io_add_watch(self.config.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, saved)
        timer = GLib.timeout_add(1000, loop.quit)
        try:
            self.path.write_text('idle_minutes=9\nprotect="none"')
            loop.run()
        finally:
            GLib.source_remove(source)
            if states:
                GLib.source_remove(timer)
        self.assertEqual(states[0]['idleMinutes'], 9)
        self.assertEqual(states[0]['protect'], 'none')

    def test_removal_waits_then_falls_back_and_recreation_wins(self):
        user = self.base / 'user.toml'
        user.write_text('idle_minutes=7')
        with PolicyWatch(user, self.path) as config, mock.patch('time.monotonic') as now:
            self.assertEqual(config.initial().idle_minutes, 7)
            now.return_value = 10
            user.rename(self.base / 'backup')
            self.assertIsNone(config.reload())
            self.assertEqual(config.timeout(), .25)
            now.return_value = 10.125
            user.write_text('idle_minutes=4')
            self.assertEqual(config.reload().idle_minutes, 4)
            self.assertIsNone(config.timeout())
            user.unlink()
            self.assertIsNone(config.reload())
            now.return_value = 11
            self.assertEqual(config.reload().idle_minutes, 1)
            self.assertIsNone(config.timeout())
            user.write_text('idle_minutes=6')
            self.assertEqual(config.reload().idle_minutes, 6)

    def test_missing_explicit_and_invalid_fallback_preserve_last_good(self):
        fallback = self.base / 'invalid.toml'
        fallback.write_text('debug=')
        with PolicyWatch(self.path, fallback) as other, mock.patch('time.monotonic') as now:
            other.initial()
            now.return_value = 1
            self.path.unlink()
            for config in (self.config, other):
                self.assertIsNone(config.reload())
                self.assertEqual(config.timeout(), .25)
            now.return_value = 2
            for config in (self.config, other):
                self.assertIsNone(config.reload())
                self.assertIsNone(config.timeout())
                self.assertEqual(config.current, self.policy)

    def test_watching_deletion_deadline_wakes_without_input(self):
        user = self.base / 'personal'
        user.write_text('idle_minutes=7')
        sockets = self.base / 'sockets'
        sockets.mkdir()
        with PolicyWatch(user, self.path) as config, mock.patch.object(vs_watch, 'XSOCKETS', sockets), \
             mock.patch.object(vs_watch, 'app_signal'):
            policy = config.initial()
            user.unlink()
            self.assertEqual(vs_watch.watch(420, policy, config=config).idle_minutes, 1)

    def test_slow_recreation_never_loads_a_partial_policy(self):
        user = self.base / 'slow.toml'
        user.write_text('ignore=["slack"]')
        with PolicyWatch(user, self.path) as config, mock.patch('time.monotonic') as now:
            config.initial()
            now.return_value = 0
            user.unlink()
            config.reload()
            with user.open('w') as stream:
                stream.write('idle_minutes=2\n')
                stream.flush()
                now.return_value = 1
                self.assertIsNone(config.reload())
                self.assertEqual(config.current.ignore, ['slack'])
                stream.write('ignore=["code"]')
            self.assertEqual(config.reload().ignore, ['code'])
