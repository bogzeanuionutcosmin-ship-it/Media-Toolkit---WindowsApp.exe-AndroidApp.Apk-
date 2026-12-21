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

    def test_all_samples(self):
        import tempfile,shutil
        from test_core import context
        if not shutil.which('ffmpeg'):self.skipTest('ffmpeg')
        self.assertEqual(set(shell.PROFILES),set(shell.VIDEO))
        with tempfile.TemporaryDirectory() as d:
            for ext in shell.VIDEO:
                path=shell.Path(d)/('sample'+ext)
                shell.make_sample(path,context())
                self.assertGreater(path.stat().st_size,0)

    def test_skip_existing(self):
        with patch.object(shell,'registered',side_effect=lambda e:None if e=='.3gp' else 'existing'),patch.object(shell,'configure',return_value='OK') as configure:
            shell.configure_all(Mock())
            configure.assert_called_once()
            self.assertEqual(configure.call_args.kwargs['ext'],'.3gp')

    def test_undo_only_owned(self):
        with patch.object(shell,'owned',side_effect=lambda e:e=='.mxf'),patch.object(shell,'remove') as remove:
            shell.configure_all(Mock(),True)
            remove.assert_called_once_with('.mxf')

    def test_invalid_extension(self):
        with self.assertRaises(ValueError):shell.slot('.exe')

    def test_second_format_rollback(self):
        with patch.object(shell,'make_sample',side_effect=lambda p,c:p.touch()),patch.object(shell,'probe_thumbnail',return_value=Thumbnail('not-returned','missing')),patch.object(shell,'install') as install,patch.object(shell,'notify'),patch.object(shell,'remove') as remove:
            with self.assertRaises(ValueError):shell.configure(Mock(),ext='.3gp')
            install.assert_called_once_with('.3gp')
            remove.assert_called_once_with('.3gp')

    def test_only_requested_extensions(self):
        with patch.object(shell,'registered',return_value=None),patch.object(shell,'configure',return_value='OK') as configure:
            shell.configure_all(Mock(),special_only=True)
            self.assertEqual([x.kwargs['ext'] for x in configure.call_args_list],sorted(shell.SPECIAL))

    def test_custom_rollback(self):
        with patch.object(shell,'make_sample',side_effect=lambda p,c:p.touch()),patch.object(shell,'probe_thumbnail',return_value=Thumbnail('not-returned','missing')),patch.object(shell,'register_provider') as register,patch.object(shell,'install') as install,patch.object(shell,'notify'),patch.object(shell,'remove') as remove:
            with self.assertRaises(ValueError):shell.configure(Mock(),ext='.mxf')
            register.assert_called_once()
            install.assert_called_once_with('.mxf')
            remove.assert_called_once_with('.mxf')
