from test_core import context
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from media_toolkit.live_scan import scan
import tempfile

class Preview(TestCase):
    def test_preview_keeps_exact_and_bad(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'input'
            state=Path(d)/'state'
            root.mkdir()
            for name in ('a.mp4','b.mp4','c.mp4'):
                (root/name).write_bytes(b'copy')
            (root/'zero.mp4').touch()
            ctx=context()
            ctx.preview_only=True
            with patch('media_toolkit.live_scan.Journal',side_effect=AssertionError()):
                msg=scan(root,state,'video','Exacte','Rapid',lambda:0,ctx)
            self.assertIn('Duplicate 2',msg)
            self.assertIn('mutate 0',msg)
            self.assertEqual(len(list(root.iterdir())),4)
            self.assertEqual(next(state.glob('duplicate-errors-*')).read_text('utf-8-sig').count('↔'),2)

