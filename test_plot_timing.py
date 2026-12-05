"""Deterministic timer checks: no wall-clock waits, drivers, or USB."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plot_timing import PlotTiming


class Clock:
    def __init__(self):
        self.seconds = 0

    def __call__(self):
        return self.seconds


class PlotTimingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'timer.json'
        self.clock = Clock()
        self.timer = PlotTiming(self.path, self.clock)
        self.job = dict(id='queue', index=0, status='awaiting_pen',
                        passes=[dict(status='pending'), dict(status='pending')])
        self.timer.reset('queue', 2, [100, 50])

    def start(self):
        self.job['status'] = 'running'
        self.job['passes'][self.job['index']]['status'] = 'plotting'
        self.timer.start(self.job)

    def test_multiple_passes_pause_resume_and_pen_change(self):
        self.clock.seconds = 1000  # Waiting to load the first pen does not count.
        self.start()
        self.clock.seconds += 20
        self.assertEqual(self.timer.snapshot(self.job)['remaining_seconds'], 130)
        self.timer.stop()
        self.job['status'] = 'paused'
        self.clock.seconds += 400
        self.assertEqual(self.timer.snapshot(self.job)['elapsed_seconds'], 20)
        self.start()
        self.clock.seconds += 30
        self.timer.stop()
        self.job['passes'][0]['status'] = 'completed'
        self.job.update(index=1, status='awaiting_pen')
        self.clock.seconds += 500
        state = self.timer.snapshot(self.job)
        self.assertEqual((state['elapsed_seconds'], state['remaining_seconds']), (50, 50))
        self.assertEqual(state['pass_elapsed_seconds'], 0)
        self.start()
        self.clock.seconds += 40
        self.timer.stop()
        self.job['passes'][1]['status'] = self.job['status'] = 'completed'
        self.assertEqual(self.timer.snapshot(self.job)['elapsed_seconds'], 90)
        self.assertEqual(self.timer.snapshot(self.job)['remaining_seconds'], 0)

    def test_restart_after_pause_preserves_elapsed_and_excludes_downtime(self):
        self.start()
        self.clock.seconds = 35
        self.timer.stop()
        self.job['status'] = 'paused'
        self.clock.seconds = 5000
        recovered = PlotTiming(self.path, self.clock)
        self.assertEqual(recovered.snapshot(self.job)['elapsed_seconds'], 35)
        self.assertFalse(recovered.snapshot(self.job)['partial'])
        recovered.start(self.job)
        self.clock.seconds += 10
        recovered.stop()
        self.assertEqual(recovered.snapshot(self.job)['elapsed_seconds'], 45)

    def test_crash_recovery_is_a_lower_bound_not_offline_time(self):
        self.start()
        self.clock.seconds = 12
        self.timer.checkpoint()
        self.clock.seconds = 9000
        recovered = PlotTiming(self.path, self.clock)
        state = recovered.snapshot(self.job)
        self.assertEqual(state['elapsed_seconds'], 12)
        self.assertTrue(state['partial'])
        self.assertFalse(state['running'])
        self.assertIsNone(state['remaining_seconds'])
        self.assertIsNone(json.loads(self.path.read_text())['running'])

    def test_exceeded_estimate_never_claims_completion(self):
        self.start()
        self.clock.seconds = 100
        state = self.timer.snapshot(self.job)
        self.assertIsNone(state['remaining_seconds'])
        self.assertTrue(state['over_estimate'])
        self.assertEqual(self.job['status'], 'running')
        self.clock.seconds = 125
        self.assertEqual(self.timer.snapshot(self.job)['elapsed_seconds'], 125)
        self.timer.stop()
        self.job['status'] = 'interrupted'
        self.assertIsNone(self.timer.snapshot(self.job)['remaining_seconds'])

    def test_unknown_estimates_legacy_jobs_and_snapshot_isolation(self):
        self.timer.reset('queue', 2)
        self.assertFalse(self.timer.snapshot(self.job)['has_estimate'])
        self.assertIsNone(self.timer.snapshot(self.job)['remaining_seconds'])
        state = self.timer.snapshot(self.job)
        state['elapsed_seconds'] = 9999
        self.assertEqual(self.timer.snapshot(self.job)['elapsed_seconds'], 0)
        self.job['id'] = 'older-job'
        self.assertIsNone(self.timer.snapshot(self.job))
        self.start()
        self.clock.seconds = 10
        self.assertTrue(self.timer.snapshot(self.job)['partial'])
        self.assertEqual(self.timer.snapshot(self.job)['elapsed_seconds'], 10)

    def test_failed_checkpoint_does_not_stop_plotting_and_marks_uncertainty(self):
        self.start()
        self.clock.seconds = 10
        with patch('plot_timing.atomic_text', side_effect=OSError('Disk full')):
            self.timer.checkpoint()
            self.timer.stop()
        state = self.timer.snapshot(self.job)
        self.assertEqual(state['elapsed_seconds'], 10)
        self.assertTrue(state['partial'])
        self.assertFalse(state['running'])

    def test_invalid_checkpoint_is_ignored(self):
        for contents in ('invalid', '{}', '[]', '{"elapsed": []}'):
            with self.subTest(contents=contents):
                self.path.write_text(contents)
                self.assertIsNone(PlotTiming(self.path, self.clock).snapshot(self.job))


if __name__ == '__main__':
    unittest.main()
