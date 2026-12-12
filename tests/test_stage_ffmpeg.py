from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from tools.stage_ffmpeg import stage_runtime, TOOLS


class RuntimeStaging(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / 'bin'; self.source.mkdir()
        self.dest = self.root / 'tools'
        for name in TOOLS:
            (self.source / name).write_bytes(name.encode())
    def tearDown(self):
        self.temp.cleanup()
    def test_only_runtime_files(self):
        (self.source / 'avcodec.dll').write_bytes(b'dll')
        (self.source / 'unrelated.exe').write_bytes(b'extra')
        self.assertEqual(stage_runtime(self.source,self.dest),4)
        self.assertEqual({p.name for p in self.dest.iterdir()},set(TOOLS)|{'avcodec.dll'})
        for p in self.dest.iterdir():
            self.assertEqual(p.read_bytes(),(self.source/p.name).read_bytes())
    def test_missing_or_empty_rejected_before_destination(self):
        (self.source / 'ffplay.exe').unlink()
        with self.assertRaises(FileNotFoundError):stage_runtime(self.source,self.dest)
        self.assertFalse(self.dest.exists())
        (self.source / 'ffplay.exe').touch()
        with self.assertRaises(ValueError):stage_runtime(self.source,self.dest)
        self.assertFalse(self.dest.exists())
    def test_existing_destination_preserved(self):
        self.dest.mkdir(); marker=self.dest/'keep';marker.write_bytes(b'original')
        with self.assertRaises(FileExistsError):stage_runtime(self.source,self.dest)
        self.assertEqual(marker.read_bytes(),b'original')
    def test_redirected_file_not_copied(self):
        target=self.source/'other';target.write_bytes(b'other')
        path=self.source/'ffplay.exe';path.unlink()
        try:path.symlink_to(target)
        except OSError:self.skipTest('symlink unavailable')
        with self.assertRaises(ValueError):stage_runtime(self.source,self.dest)
        self.assertFalse(self.dest.exists())
