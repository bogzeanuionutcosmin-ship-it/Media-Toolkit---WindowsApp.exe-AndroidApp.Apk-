import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit import entrypoint
from media_toolkit import profile_comparison as compare
from media_toolkit.jobs import Cancelled, Context, PROFILES
from test_core import context


def passed(profile, seconds):
    return {
        'schema': 1,
        'profile': profile,
        'ready': True,
        'status': 'pass',
        'encode_seconds': seconds,
        'verify_seconds': 0.5,
        'requested_encode_threads': PROFILES[profile].threads,
        'foreground_playback_measured': False,
    }


class ProfileComparison(unittest.TestCase):
    def test_runs_identical_duration_sequentially_and_writes_complete_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / 'profiles.json'
            calls = []

            def measure(path, ctx, *, duration):
                name = ctx.profile.name
                calls.append((name, duration, path.parent))
                return passed(name, {'Economic': 9.0, 'Echilibrat': 6.0, 'Maxim': 7.0}[name])

            with patch.object(compare, 'run_target_load', side_effect=measure):
                report = compare.run_profile_comparison(output, context(), duration=3)

            self.assertTrue(report['ready'])
            self.assertEqual(report['status'], 'pass')
            self.assertEqual(report['profile_order'], ['Economic', 'Echilibrat', 'Maxim'])
            self.assertEqual([(name, duration) for name, duration, _ in calls], [
                ('Economic', 3), ('Echilibrat', 3), ('Maxim', 3)
            ])
            self.assertEqual(len({parent for _, _, parent in calls}), 1)
            self.assertEqual(report['summary']['fastest_profile_by_encode_seconds'], 'Echilibrat')
            self.assertEqual(report['results'][1]['encode_speed_vs_economic'], 1.5)
            self.assertFalse(report['foreground_playback_measured'])
            self.assertFalse(report['personal_media_read'])
            self.assertFalse(report['network_used'])
            self.assertEqual(json.loads(output.read_text(encoding='utf-8')), report)
            self.assertEqual({item.name for item in root.iterdir()}, {'profiles.json'})

    def test_failed_profile_is_recorded_and_later_profiles_still_run(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'profiles.json'
            calls = []

            def measure(path, ctx, *, duration):
                name = ctx.profile.name
                calls.append(name)
                if name == 'Echilibrat':
                    return {'profile': name, 'ready': False, 'status': 'failed', 'error': 'synthetic failure'}
                return passed(name, 5.0)

            with patch.object(compare, 'run_target_load', side_effect=measure):
                report = compare.run_profile_comparison(output, context(), duration=1)

            self.assertEqual(calls, ['Economic', 'Echilibrat', 'Maxim'])
            self.assertFalse(report['ready'])
            self.assertEqual(report['status'], 'partial')
            self.assertEqual(report['results'][1]['error'], 'synthetic failure')
            self.assertTrue(output.is_file())

    def test_existing_output_is_rejected_before_work(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'profiles.json'
            output.write_text('keep', encoding='utf-8')
            with patch.object(compare, 'run_target_load') as measure:
                with self.assertRaises(FileExistsError):
                    compare.run_profile_comparison(output, context(), duration=1)
            measure.assert_not_called()
            self.assertEqual(output.read_text(encoding='utf-8'), 'keep')

    def test_invalid_duration_and_cancellation_leave_no_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx = context()
            with patch.object(compare, 'run_target_load') as measure:
                for duration in (0, 61, 1.5, True):
                    with self.assertRaises(ValueError):
                        compare.run_profile_comparison(root / 'invalid.json', ctx, duration=duration)
                measure.assert_not_called()

            def cancel_after_first(path, profile_ctx, *, duration):
                profile_ctx.cancel.set()
                return passed(profile_ctx.profile.name, 1.0)

            with patch.object(compare, 'run_target_load', side_effect=cancel_after_first):
                with self.assertRaises(Cancelled):
                    compare.run_profile_comparison(root / 'cancelled.json', context(), duration=1)
            self.assertEqual(list(root.iterdir()), [])

    def test_cli_accepts_optional_duration_and_rejects_bad_values(self):
        with patch.object(compare, 'run_profile_comparison', return_value={'ready': True, 'status': 'pass'}) as run:
            with redirect_stdout(StringIO()):
                self.assertEqual(entrypoint.main(['--compare-profiles', 'new.json', '2']), 0)
            self.assertEqual(run.call_args.kwargs['duration'], 2)
            with redirect_stderr(StringIO()):
                self.assertEqual(entrypoint.main(['--compare-profiles', 'new.json', '2.5']), 2)
            self.assertEqual(entrypoint.main(['--compare-profiles']), 2)


if __name__ == '__main__':
    unittest.main()
