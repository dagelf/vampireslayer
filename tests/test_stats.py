import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import vs_stats


class StatsTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, XDG_STATE_HOME=directory))
        self.path = Path(directory) / 'vampireslayer' / 'stats.json'
        self.addCleanup(setattr, vs_stats, '_mark', None)

    def at(self, text):
        return datetime.fromisoformat(text).timestamp()

    def test_only_the_watcher_records(self):
        vs_stats._mark = None
        vs_stats.record(True, {'chrome': 3})
        self.assertFalse(self.path.exists())

    def test_intervals_split_at_hours_with_away_gaming_and_pauses(self):
        clock = [1000.0]
        with mock.patch.object(vs_stats.time, 'monotonic', side_effect=lambda: clock[0]), \
             mock.patch.object(vs_stats.time, 'time', side_effect=lambda: self.at('2026-12-27T10:00:00') + clock[0] - 1000):
            vs_stats.begin()
            clock[0] += 1800 + 600          # Active until 10:40.
            vs_stats.record(True, {'chrome': 3, 'firefox': 2})
            clock[0] += 1800                 # Away and paused until 11:10.
            vs_stats.record(False, {})
            clock[0] += 60
            vs_stats.finish()
        day = json.loads(self.path.read_text())['days']['2026-12-27']
        self.assertEqual(day['watched'][10], 3600)
        self.assertEqual(day['watched'][11], 660)
        self.assertEqual((day['away'][10], day['away'][11]), (1200, 600))
        self.assertEqual(day['pauses'][10], 2)
        self.assertEqual(day['apps'], {'chrome': 1800, 'firefox': 1800})
        self.assertEqual(sum(day['gaming']), 0)
        self.assertEqual(day['periods'], [1800])

    def test_away_period_spans_changes_and_ends_on_exit(self):
        clock = [0.0]
        with mock.patch.object(vs_stats.time, 'monotonic', side_effect=lambda: clock[0]), \
             mock.patch.object(vs_stats.time, 'time', side_effect=lambda: self.at('2026-12-27T09:00:00') + clock[0]):
            vs_stats.begin()
            clock[0] += 60
            vs_stats.record(True, {})
            clock[0] += 120
            vs_stats.record(True, {'chrome': 1})   # Still away; an app pauses.
            clock[0] += 300
            vs_stats.finish()                       # Stopped while away.
        day = json.loads(self.path.read_text())['days']['2026-12-27']
        self.assertEqual(day['periods'], [420])
        self.assertEqual(sum(day['away']), 420)

    def test_gaming_time_and_newly_paused_apps(self):
        clock = [0.0]
        with mock.patch.object(vs_stats.time, 'monotonic', side_effect=lambda: clock[0]), \
             mock.patch.object(vs_stats.time, 'time', side_effect=lambda: self.at('2026-12-27T20:00:00') + clock[0]):
            vs_stats.begin(gaming=True)
            clock[0] += 30
            vs_stats.record(False, {'chrome': 1})
            clock[0] += 30
            vs_stats.record(False, {'chrome': 1, 'firefox': 1})
            clock[0] += 30
            vs_stats.finish()
        day = json.loads(self.path.read_text())['days']['2026-12-27']
        self.assertEqual((day['gaming'][20], day['pauses'][20], day['away'][20]), (90, 2, 0))

    def test_bad_data_and_old_days_are_dropped(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({'days': {
            '2024-01-01': {'watched': [1] * 24},
            '2026-12-26': {'watched': [9999] * 24, 'away': [1] * 24, 'apps': {'<b>': 5, 'x' * 99: 1}},
            '2026-12-25': {'periods': [5, -1, 'x', 7]},
            'junk': {}}}))
        data = vs_stats.load(self.path)
        vs_stats.prune(data, datetime(2026, 12, 27).date())
        self.assertEqual(sorted(data['days']), ['2026-12-25', '2026-12-26'])
        self.assertEqual(data['days']['2026-12-25']['periods'], [5, 7])
        day = data['days']['2026-12-26']
        self.assertEqual((day['watched'][0], day['away'][0], day['apps']), (0, 1, {'<b>': 5}))
        self.path.write_text('not json')
        self.assertEqual(vs_stats.load(self.path)['days'], {})


class ViewSettingTests(unittest.TestCase):
    def test_views_validate(self):
        import vs_policy
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'p.toml'
            config.write_text('')
            policy = vs_policy.load_policy(config)
            self.assertEqual((policy.hover_view, policy.click_view), (['week'], ['year', 'week', 'stats']))
            config.write_text('hover_view = []\nclick_view = ["stats", "year"]\n')
            policy = vs_policy.load_policy(config)
            self.assertEqual((policy.hover_view, policy.click_view), ([], ['stats', 'year']))
            for text in ('hover_view = "week"', 'hover_view = ["month"]', 'click_view = ["week", "week"]'):
                config.write_text(text)
                with self.assertRaises(ValueError):
                    vs_policy.load_policy(config)


if __name__ == '__main__':
    unittest.main()
