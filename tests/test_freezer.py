"""Scope safety and failure handling; real Firefox exercises are opt-in."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from isolated import IsolatedTest
from unittest import mock

from test_background_suspend import app
import app_freezer as freezer


class FreezerTests(IsolatedTest):
    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.proc, self.cgroup = root / 'proc', root / 'cgroup'
        self.proc.mkdir()
        self.cgroup.mkdir()
        for name, value in [('PROC', self.proc), ('CGROUP', self.cgroup)]:
            patch = mock.patch.object(freezer, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.unit = 'app-vampireslayer-12345678-1234-1234-1234-123456789abc.scope'
        self.group = f'/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice/{self.unit}'
        self.path = self.cgroup / self.group.lstrip('/')
        self.path.mkdir(parents=True)
        (self.path / 'cgroup.procs').write_text('10\n11\n')
        for pid in (10, 11):
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / 'cgroup').write_text('0::' + self.group + '\n')

    def app_scope(self, members):
        """An ordinary app scope (uwsm, or one the app made) under app.slice."""
        unit = 'app-Hyprland-slack-1a2b3c4d.scope'
        group = f'/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice/app-graphical.slice/{unit}'
        path = self.cgroup / group.lstrip('/')
        path.mkdir(parents=True)
        (path / 'cgroup.procs').write_text(''.join(f'{pid}\n' for pid in members))
        for pid, ppid, exe in members.values():
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / 'cgroup').write_text('0::' + group + '\n')
            (self.proc / str(pid) / 'stat').write_text(f'{pid} (x) S {ppid} ' + '0 ' * 20)
            (self.proc / str(pid) / 'exe').symlink_to(exe)
        (self.proc / '1').mkdir(exist_ok=True)
        (self.proc / '1' / 'comm').write_text('systemd\n')
        return unit

    def test_app_scope_freezes_only_when_the_app_is_alone_in_it(self):
        ok = subprocess.CompletedProcess([], 0)
        # Slack, its child, and a crash reporter it orphaned beside its binary.
        unit = self.app_scope({20: (20, 1, '/opt/slack/slack'), 21: (21, 20, '/opt/slack/slack'),
                               22: (22, 1, '/opt/slack/crashpad')})
        with mock.patch.object(freezer.subprocess, 'run', return_value=ok) as run:
            self.assertTrue(freezer.freeze_family(20, [20, 21], True))
            self.assertEqual(run.call_args.args[0], ['systemctl', '--user', 'freeze', unit])
        self.assertIsNone(freezer.app_scope(20))  # Not dedicated: never folded into families.

    def test_shared_app_scope_falls_back_to_signals(self):
        # Firefox started from a terminal shares the terminal's scope.
        self.app_scope({30: (30, 1, '/usr/bin/foot'), 31: (31, 30, '/usr/lib/firefox/firefox'),
                        32: (32, 1, '/usr/bin/sleep')})
        with mock.patch.object(freezer.subprocess, 'run') as run:
            self.assertFalse(freezer.freeze_family(31, [31], True))
            run.assert_not_called()

    def test_freeze_and_thaw_entire_scope(self):
        with mock.patch.object(freezer.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertTrue(freezer.freeze_family(10, [10, 11], True))
            self.assertEqual(run.call_args.args[0], ['systemctl', '--user', 'freeze', self.unit])
            self.assertTrue(freezer.freeze_family(10, [], False))
            self.assertEqual(run.call_args.args[0], ['systemctl', '--user', 'thaw', self.unit])

    def test_never_freeze_shared_session_or_arbitrary_unit(self):
        for group in ('/user.slice/session-14.scope', self.group.replace(self.unit, 'unrelated.scope')):
            (self.proc / '10/cgroup').write_text('0::' + group + '\n')
            with mock.patch.object(freezer.subprocess, 'run') as run:
                self.assertFalse(freezer.freeze_family(10, [10, 11], True))
                run.assert_not_called()

    def test_foreign_members_and_split_families_are_thawed(self):
        with mock.patch.object(freezer.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertTrue(freezer.freeze_family(10, [10], True))
            self.assertEqual(run.call_args.args[0][2], 'thaw')
            (self.proc / '11/cgroup').write_text('0::/another.scope\n')
            self.assertTrue(freezer.freeze_family(10, [10, 11], True))
            self.assertEqual(run.call_args.args[0][2], 'thaw')

    def test_nested_members_cannot_bypass_family_check(self):
        child = self.path / 'sandbox'
        child.mkdir()
        (child / 'cgroup.procs').write_text('99\n')
        with mock.patch.object(freezer.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertTrue(freezer.freeze_family(10, [10, 11], True))
            self.assertEqual(run.call_args.args[0][2], 'thaw')

    def test_new_fork_is_included_but_unrelated_process_is_not(self):
        proc = self.proc / '12'
        proc.mkdir()
        (proc / 'cgroup').write_text('0::' + self.group + '\n')
        (proc / 'stat').write_text('12 (new child) S 11 0 0')
        (self.path / 'cgroup.procs').write_text('10\n11\n12\n')
        with mock.patch.object(freezer.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertTrue(freezer.freeze_family(10, [10, 11], True))
            self.assertEqual(run.call_args.args[0][2], 'freeze')
            (proc / 'stat').write_text('12 (unrelated) S 1 0 0')
            self.assertTrue(freezer.freeze_family(10, [10, 11], True))
            self.assertEqual(run.call_args.args[0][2], 'thaw')

    def test_reparented_scope_helper_still_obeys_ignore_policy(self):
        root = app.Process(10, 1, 1, ('firefox',), '/bin/firefox', ':test')
        helper = app.Process(11, 1, 2, ('crashhelper',), '/bin/crashhelper', '')
        policy = app.Policy(['firefox'], ['crashhelper'], [], [], detect_electron=False)
        with mock.patch.object(app, 'app_scope', side_effect=freezer.app_scope):
            families = app.app_families({10: root, 11: helper}, policy)
        self.assertEqual(len(families), 1)
        self.assertEqual({p.pid for p in families[0][1]}, {10, 11})
        self.assertEqual(app.exemption(root, families[0][1], policy, set()), 'ignored')

    def test_failed_freeze_thaws_and_reports_failure(self):
        with mock.patch.object(freezer.subprocess, 'run', side_effect=[
                subprocess.TimeoutExpired('systemctl', 10), subprocess.CompletedProcess([], 0)]) as run:
            with self.assertRaisesRegex(RuntimeError, 'Cannot freeze'):
                freezer.freeze_family(10, [10, 11], True)
            self.assertEqual(run.call_args.args[0][2], 'thaw')

    def test_exited_snapshot_member_does_not_prevent_freeze(self):
        with mock.patch.object(freezer.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertTrue(freezer.freeze_family(10, [10, 11, 999], True))
            self.assertEqual(run.call_args.args[0][2], 'freeze')

    def test_refused_or_unreadable_claim_never_thaws_foreign_scope(self):
        with mock.patch.object(freezer.subprocess, 'run') as run:
            self.assertTrue(freezer.freeze_family(10, [10, 11], True, lambda _: False))
            with self.assertRaises(RuntimeError):
                freezer.freeze_family(10, [10, 11], True, mock.Mock(side_effect=PermissionError()))
            run.assert_not_called()

    def test_managed_scope_never_receives_sigstop(self):
        root = app.Process(10, 1, 1, ('firefox',), '/bin/firefox', ':test')
        policy = app.Policy(['firefox'], [], [], [], detect_electron=False)
        with mock.patch.object(app, 'process_snapshot', return_value={10: root}), \
             mock.patch.object(app, 'pin', return_value=123), \
             mock.patch.object(app.os, 'close'), \
             mock.patch.object(app, 'freeze_family', return_value=True), \
             mock.patch.object(app.signal, 'pidfd_send_signal') as send:
            app.app_signal('SIGSTOP', ':test', set(), policy)
            send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
