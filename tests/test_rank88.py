import unittest
from pathlib import Path
from unittest.mock import patch
from media_toolkit.live_scan import Entry,video_labels
from media_toolkit.scan_report import diagnose
from media_toolkit.engine import MediaError
from test_core import context

class LargeFamily(unittest.TestCase):
    def test_reserved_suffix_is_unique(self):
        items=[Entry(Path(str(i)),[],str(i),(10,100,30,1)) for i in range(60)]
        with patch('media_toolkit.visual_quality.winner',return_value=items[0]):
            labels=video_labels(items,context())
        self.assertEqual(labels[0],'ab')
        self.assertEqual(len(set(labels)),60)
        self.assertNotIn('a',labels)
        self.assertNotIn('b',labels)
    def test_longer_low_quality_has_b(self):
        items=[Entry(Path('quality'),[],'x',(10,100,30,1)),Entry(Path('longer'),[],'y',(12,100,30,1))]
        with patch('media_toolkit.visual_quality.winner',return_value=items[0]):
            self.assertEqual(video_labels(items,context()),['a','b'])
        items[1].rank=(10.4,100,30,1)
        with patch('media_toolkit.visual_quality.winner',return_value=items[0]):
            self.assertEqual(video_labels(items,context()),['ab','c'])
    def test_decode_rate_diagnostic(self):
        label,hint=diagnose(Path('unused'),MediaError('Decode error rate 0.88 exceeds maximum 0.666'))
        self.assertIn('decodare',label)
        self.assertIn('nu este o eroare FFprobe',hint)

