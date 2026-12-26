"""Regression checks for the streaming mixed-folder inventory."""
from contextlib import nullcontext
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from media_toolkit.catalog import entries
from media_toolkit.jobs import Cancelled


class CatalogEnumeration(unittest.TestCase):
    def test_junction_checks_only_on_descent(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('fixate', 'Duplicate posibile', 'junction', 'nested.jpg'):
                sub = root / name
                sub.mkdir()
                (sub / 'clip.Mp4').touch()
            (root / 'photo.JPG').touch()
            (root / 'doc.txt').touch()
            with patch.object(os.path, 'isjunction', create=True,
                              side_effect=lambda path: Path(path).name == 'junction') as probe:
                flat = list(entries(root))
                probe.assert_not_called()
                nested = list(entries(root, recursive=True))
            self.assertCountEqual([c.args[0] for c in probe.call_args_list],
                                  [str(root / 'junction'), str(root / 'nested.jpg')])
            self.assertEqual([(Path(r[0]).name, *r[3:]) for r in flat],
                             [('photo.JPG', 'photo', '.jpg')])
            self.assertCountEqual([Path(r[0]).relative_to(root) for r in nested],
                                  [Path('photo.JPG'), Path('nested.jpg/clip.Mp4')])

    def test_only_media_reaches_metadata_and_errors_are_forwarded(self):
        def fake(name):
            item = Mock(path=name)
            item.name = name
            item.is_symlink.return_value = False
            item.is_dir.return_value = False
            item.is_file.return_value = True
            return item

        other = fake('document.txt')
        link = fake('link.mp4')
        link.is_symlink.return_value = True
        blocked = fake('locked.jpg')
        error = PermissionError('synthetic')
        blocked.stat.side_effect = error
        ok = fake('photo.WeBP')
        ok.stat.return_value.st_size = 100
        ok.stat.return_value.st_mtime_ns = 120
        failed = Mock()
        with patch('media_toolkit.catalog.os.scandir',
                   return_value=nullcontext([other, link, blocked, ok])):
            found = list(entries(Path('.'), on_error=failed))
        other.stat.assert_not_called()
        link.stat.assert_not_called()
        failed.assert_called_once_with('locked.jpg', error)
        ok.stat.assert_called_once_with(follow_symlinks=False)
        self.assertEqual(found, [(str(Path('photo.WeBP').absolute()), 100, 120, 'photo', '.webp')])

    def test_cancellation_reaches_every_skipped_item(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for index in range(10):
                (root / f'{index}.txt').touch()
            check = Mock(side_effect=[None] * 6 + [Cancelled('stop')])
            with self.assertRaises(Cancelled):
                list(entries(root, check=check))
            self.assertEqual(check.call_count, 7)
