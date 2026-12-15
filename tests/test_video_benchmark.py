from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import unittest

from tools.benchmark_video_duplicates import score_groups, run


class BenchmarkScoring(unittest.TestCase):
    def test_pair_metrics_wrong_group_and_missed_pair(self):
        truth={'a':0,'b':0,'c':1,'d':1,'e':2}
        rows=[('a',1,'probable','planned'),('b',1,'probable','planned'),
              ('c',1,'probable','planned'),('d',2,'held','held'),('e',3,'unique','planned')]
        score=score_groups(truth,rows)
        self.assertEqual(score['expected_pairs'],2)
        self.assertEqual(score['true_positive_pairs'],1)
        self.assertEqual(score['false_positive_pairs'],2)
        self.assertEqual(score['false_negative_pairs'],1)
        self.assertEqual(score['cross_family_groups'],1)
        self.assertAlmostEqual(score['precision'],1/3)
        self.assertEqual(score['recall'],.5)

    def test_reject_missing_duplicate_or_unknown_plan_rows(self):
        truth={'a':0,'b':0}
        a=('a',1,'exact','planned')
        for rows in ([a],[a,a],[a,('c',1,'exact','planned')]):
            with self.assertRaises(ValueError):score_groups(truth,rows)

    def test_zero_pairs_null_precision_recall(self):
        score=score_groups({'a':0},[('a',1,'unique','planned')])
        self.assertIsNone(score['precision']);self.assertIsNone(score['recall'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
    def test_generated_video_smoke_cold_and_warm(self):
        result=run(2,'Rapid','Economic',True)
        self.assertEqual(result['files'],4)
        self.assertTrue(result['originals_unchanged'])
        self.assertTrue(result['no_mutation_journal'])
        self.assertEqual(result['cold']['expected_pairs'],3)
        self.assertGreater(result['cold']['visual_decode_calls'],0)
        self.assertEqual(result['warm']['visual_decode_calls'],0)
        self.assertEqual(result['warm']['cache_hits'],3)
        self.assertEqual(result['cold']['proposed_pairs'],result['warm']['proposed_pairs'])
