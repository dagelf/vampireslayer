"""Scope safety and failure handling; real Firefox exercises are opt-in."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from isolated import IsolatedTest

import app_freezer as freezer
import suspension
import vs_engine as engine
import vs_policy
import vs_processes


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
        unit = f'app-Hyprland-slack-{min(members)}.scope'
        group = f'/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice/app-graphical.slice/{unit}'
        path = self.cgroup / group.lstrip('/')
        path.mkdir(parents=True, exist_ok=True)
        (path / 'cgroup.procs').write_text(''.join(f'{pid}\n' for pid in members))
        for pid, ppid, exe in members.values():
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / 'cgroup').write_text('0::' + group + '\n')
            (self.proc / str(pid) / 'stat').write_text(f'{pid} (x) S {ppid} ' + '0 ' * 20)
            (self.proc / str(pid) / 'exe').symlink_to(exe)
        (self.proc / '1').mkdir(exist_ok=True)
        (self.proc / '1' / 'comm').write_text('systemd\n')
        return unit

    def test_only_verified_app_scope_members_freeze(self):
        unit = self.app_scope({20: (20, 1, '/opt/slack/slack'), 21: (21, 20, '/opt/slack/slack')})
        scope = freezer.inspect_scope(20, [20, 21])
        self.assertIsNone(freezer.app_scope(20))
        with mock.patch.object(freezer.subprocess, 'run') as run:
            scope.freeze()
            self.assertEqual(run.call_args.args[0], ['systemctl', '--user', 'freeze', unit])

    def test_same_directory_is_not_proof_of_ownership(self):
        for index, directory in enumerate(('/usr/bin', '/opt/slack')):
            root = 20 + index * 2
            self.app_scope({root: (root, 1, directory + '/slack'),
                            root + 1: (root + 1, 1, directory + '/other')})
            self.assertIsNone(freezer.inspect_scope(root, [root]))

    def test_shared_app_scope_falls_back_to_signals(self):
        self.app_scope({30: (30, 1, '/usr/bin/foot'), 31: (31, 30, '/usr/lib/firefox/firefox'),
                        32: (32, 1, '/usr/bin/sleep')})
        self.assertIsNone(freezer.inspect_scope(31, [31]))

    def test_never_freeze_shared_session_or_arbitrary_unit(self):
        for group in ('/user.slice/session-14.scope', self.group.replace(self.unit, 'unrelated.scope')):
            (self.proc / '10/cgroup').write_text('0::' + group + '\n')
            self.assertIsNone(freezer.inspect_scope(10, [10, 11]))

    def test_foreign_members_and_split_families_are_refused(self):
        with self.assertRaises(freezer.UnsafeScope):
            freezer.inspect_scope(10, [10])
        (self.proc / '11/cgroup').write_text('0::/another.scope\n')
        with self.assertRaises(freezer.UnsafeScope):
            freezer.inspect_scope(10, [10, 11])

    def test_nested_members_cannot_bypass_family_check(self):
        child = self.path / 'sandbox'
        child.mkdir()
        (child / 'cgroup.procs').write_text('99\n')
        with self.assertRaises(freezer.UnsafeScope):
            freezer.inspect_scope(10, [10, 11])

    def test_new_member_requires_policy_evaluation(self):
        scope = freezer.inspect_scope(10, [10, 11])
        (self.path / 'cgroup.procs').write_text('10\n11\n12\n')
        self.assertFalse(scope.valid())
        with self.assertRaises(freezer.UnsafeScope):
            freezer.inspect_scope(10, [10, 11])

    def test_reparented_scope_helper_still_obeys_ignore_policy(self):
        root = vs_processes.Process(10, 1, 1, ('firefox',), '/bin/firefox', ':test')
        helper = vs_processes.Process(11, 1, 2, ('crashhelper',), '/bin/crashhelper', '')
        policy = vs_policy.Policy(['firefox'], ['crashhelper'], [], [], detect_electron=False)
        with mock.patch.object(vs_processes, 'app_scope', side_effect=freezer.app_scope):
            families = vs_processes.app_families({10: root, 11: helper}, policy)
        self.assertEqual(len(families), 1)
        self.assertEqual({p.pid for p in families[0][1]}, {10, 11})
        self.assertEqual(engine.exemption(root, families[0][1], policy, set()), 'ignored')

    def test_exited_snapshot_member_does_not_prevent_freeze(self):
        self.assertTrue(freezer.inspect_scope(10, [10, 11, 999]).valid())

    def prepare_freeze(self):
        root = vs_processes.Process(10, 1, 1, ('firefox',), '/bin/firefox', ':test')
        helper = vs_processes.Process(11, 10, 2, ('helper',), '/bin/helper', '')
        (self.path / 'cgroup.freeze').write_text('0')
        self.enterContext(mock.patch.object(suspension, 'CGROUP', self.cgroup))
        self.enterContext(mock.patch.object(engine, 'process_snapshot', return_value={10: root, 11: helper}))
        self.enterContext(mock.patch.object(engine, 'pin', side_effect=lambda _: os.open(os.devnull, os.O_RDONLY)))
        self.send = self.enterContext(mock.patch.object(engine.signal, 'pidfd_send_signal'))
        self.run = self.enterContext(mock.patch.object(freezer.subprocess, 'run'))
        self.policy = vs_policy.Policy(['firefox'], [], [], [], detect_electron=False, protect='none')

    def pause(self, interrupted=None):
        engine.app_signal('SIGSTOP', ':test', set(), self.policy, interrupted=interrupted)

    def actions(self):
        self.send.assert_not_called()
        return [call.args[0][2] for call in self.run.call_args_list]

    def test_failed_freeze_thaws_and_reports_failure(self):
        self.prepare_freeze()
        self.run.side_effect = [subprocess.TimeoutExpired('systemctl', 10), None]
        with self.assertRaisesRegex(RuntimeError, 'Cannot freeze'):
            self.pause()
        self.assertEqual(self.actions(), ['freeze', 'thaw'])

    def test_pre_frozen_scope_is_never_claimed(self):
        self.prepare_freeze()
        (self.path / 'cgroup.freeze').write_text('1')
        self.pause()
        engine.app_signal('SIGCONT')
        self.assertEqual(self.actions(), [])

    def test_managed_scope_never_receives_sigstop(self):
        self.prepare_freeze()
        self.pause()
        engine.app_signal('SIGCONT')
        self.assertEqual(self.actions(), ['freeze', 'thaw'])

    def test_input_before_and_during_freeze(self):
        self.prepare_freeze()
        path = suspension.runtime_dir() / 'stops.json'
        self.pause(path.exists)
        self.assertEqual(self.actions(), [])
        self.pause(lambda: self.run.called)
        self.assertEqual(self.actions(), ['freeze', 'thaw'])
        self.assertFalse(suspension.Journal(path).records)

    def test_unreadable_membership_after_freeze_releases_scope(self):
        self.prepare_freeze()
        with mock.patch.object(freezer.Scope, 'valid', side_effect=[True, True, PermissionError()]):
            self.pause()
        self.assertEqual(self.actions(), ['freeze', 'thaw'])

    def test_reused_scope_member_is_never_frozen(self):
        self.prepare_freeze()
        with mock.patch.object(engine, 'pin', side_effect=[os.open(os.devnull, os.O_RDONLY), ProcessLookupError()]):
            self.pause()
        self.assertEqual(self.actions(), [])

    def test_scope_membership_race_releases_freeze(self):
        self.prepare_freeze()
        self.run.side_effect = lambda *a, **kw: (self.path / 'cgroup.procs').write_text('10 11 12')
        self.pause()
        self.assertEqual(self.actions(), ['freeze', 'thaw'])


if __name__ == '__main__':
    unittest.main()
