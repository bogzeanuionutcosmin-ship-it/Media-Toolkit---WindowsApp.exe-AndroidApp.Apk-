import unittest
from unittest.mock import patch,Mock
from media_toolkit import mp4_shell as shell
from media_toolkit.thumbnail import Thumbnail,FileProgress
from media_toolkit.jobs import Cancelled


class MP4(unittest.TestCase):
    def run_setup(self,result,rollback):
        with patch.object(shell,'ffmpeg',side_effect=lambda args,ctx:args[-1].touch()), \
             patch.object(shell,'probe_thumbnail',side_effect=[Thumbnail('not-returned','missing'),result]), \
             patch.object(shell,'notify'),patch.object(shell,'install') as install,patch.object(shell,'remove') as remove:
            if rollback:
                with self.assertRaises((ValueError,Cancelled)):shell.configure(Mock())
            else:self.assertIn('F5',shell.configure(Mock()))
            install.assert_called_once()
            self.assertEqual(remove.call_count,int(rollback))

    def test_available(self):self.run_setup(Thumbnail('available','ok'),False)
    def test_rollback(self):self.run_setup(Thumbnail('not-returned','missing'),True)
    def test_cancel(self):self.run_setup(Cancelled(),True)
    def test_existing(self):
        with patch.object(shell,'ffmpeg'),patch.object(shell,'probe_thumbnail',return_value=Thumbnail('available','ok')),patch.object(shell,'install') as install:
            shell.configure(Mock())
            install.assert_not_called()

    def test_separate_bars(self):
        p=Mock()
        f=FileProgress(p,5,223,'clip.mp4')
        f.progress(60,100,'test')
        f.progress(0,None,'decodare')
        self.assertEqual(p.file_percent,60)
        self.assertEqual(p.progress.call_args.args[:2],(5,223))
        f.finish()
        self.assertEqual(p.progress.call_args.args[:2],(6,223))
        self.assertEqual(p.file_percent,100)
        FileProgress(p,6,223,'next.mp4').progress(5,100,'test')
        self.assertEqual(p.file_percent,5)
