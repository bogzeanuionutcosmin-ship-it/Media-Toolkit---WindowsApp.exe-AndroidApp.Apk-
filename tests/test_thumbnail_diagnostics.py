from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from media_toolkit import mp4_shell as shell
from media_toolkit.thumbnail_diagnostics import _inspect, explain_missing


def box(kind, data=b''):
    return (len(data) + 8).to_bytes(4, 'big') + kind + data


FTYP = box(b'ftyp', b'isom0000')


class ThumbnailDiagnostics(unittest.TestCase):
    def hint(self, data, ext='.mp4'):
        with TemporaryDirectory() as d:
            clip = Path(d) / ('test' + ext)
            clip.write_bytes(data)
            before = clip.stat()
            result = explain_missing(clip)
            self.assertEqual(list(clip.parent.iterdir()), [clip])
            self.assertEqual(before.st_mtime_ns, clip.stat().st_mtime_ns)
            self.assertEqual(clip.read_bytes(), data)
            return result

    def test_prefixed_truncated(self):
        data = bytes(16384) + FTYP + box(b'mdat', b'1234')[:-1]
        report = self.hint(data, '.M4V')
        self.assertIn('16 KiB', report)
        self.assertIn('mdat trunchiat', report)
        self.assertNotIn('moov', report)

    def test_missing_index_only_after_complete_walk(self):
        data = FTYP + box(b'mdat', b'fake moov')
        self.assertIn('moov negăsit', self.hint(data))
        self.assertEqual(self.hint(data + box(b'moov')), '')
        self.assertEqual(self.hint(FTYP + box(b'moof') + box(b'mdat')), '')
        self.assertIn('incomplet', self.hint(data + b'abc'))

    def test_extended_and_zero_size(self):
        large = (1).to_bytes(4, 'big') + b'moov' + (16).to_bytes(8, 'big')
        self.assertEqual(self.hint(FTYP + large + bytes(4) + b'mdat'), '')
        self.assertIn('extins incomplet', self.hint(FTYP + large[:-1]))
        self.assertIn('nevalidă', self.hint(FTYP + large[:8] + bytes(8)))

    def test_other_types_and_unavailable(self):
        self.assertEqual(self.hint(b'abc', '.mkv'), '')
        self.assertIn('gol', self.hint(b''))
        self.assertIn('nerecunoscut', self.hint(b'bad data'))
        with patch.object(Path, 'lstat', side_effect=PermissionError()):
            self.assertIn('nu a putut fi verificată', explain_missing('x.mp4'))

    def test_read_budget(self):
        stream = BytesIO(FTYP + box(b'mdat', bytes(400000)) + box(b'free')*200)
        with patch.object(stream, 'read', wraps=stream.read) as read:
            result = _inspect(stream, len(stream.getbuffer()))
            self.assertIn('parțială', result)
            self.assertEqual(read.call_count, 64)
            self.assertTrue(all(c.args == (8,) for c in read.call_args_list))


class FormatProgress(unittest.TestCase):
    def test_counts_include_nested_steps(self):
        def simulate(progress, ext):
            for done in range(3):
                progress.progress(done, 2, 'test')
            return 'test'

        for special, count in ((True, 4), (False, 25)):
            ctx = Mock()
            with patch.object(shell, 'registered', return_value=None), \
                 patch.object(shell, 'configure', side_effect=simulate):
                shell.configure_all(ctx, special_only=special)
            calls = ctx.progress.call_args_list
            self.assertEqual([c.args[0] for c in calls],
                             [i for i in range(count) for _ in range(4)] + [count])
            self.assertEqual({c.args[1] for c in calls}, {count})

    def test_skip_and_undo(self):
        ctx = Mock()
        with patch.object(shell, 'owned', return_value=False):
            shell.configure_all(ctx, undo=True, special_only=True)
        self.assertEqual(ctx.progress.call_args.args[:2], (4, 4))
