from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
import subprocess
import sys
import unittest
from unittest.mock import patch

from media_toolkit.engine import MediaError
from media_toolkit.files import identity
from media_toolkit.jobs import Cancelled
from media_toolkit.playback import play_audio_video
from test_core import context


class AudioPreview(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.path=Path(self.temp.name)/'clip.mp4';self.path.write_bytes(b'media')
        self.original=identity(self.path)
    def tearDown(self):self.temp.cleanup()
    def test_optional_tool_and_stale_identity(self):
        with patch('media_toolkit.playback.find_tool',side_effect=MediaError('missing')):
            with self.assertRaisesRegex(MediaError,'FFplay opțional'):play_audio_video(self.path,self.original,0.,context(),Event())
        self.path.write_bytes(b'changed')
        with patch('media_toolkit.playback.find_tool',side_effect=AssertionError('spawned')):
            with self.assertRaises(ValueError):play_audio_video(self.path,self.original,0.,context(),Event())
    def test_stream_selection_duration_and_invalid_options(self):
        from unittest.mock import Mock
        child=Mock(returncode=0);child.poll.return_value=0
        with patch('media_toolkit.playback.find_tool',return_value='ffplay'),patch('media_toolkit.playback.subprocess.Popen',return_value=child) as spawn,patch('media_toolkit.playback.stop_process'):
            play_audio_video(self.path,self.original,.2,context(),Event(),video_stream=2,audio_stream=1,duration=.5)
            args=spawn.call_args.args[0]
            for option,value in (('-vst','2'),('-ast','1'),('-t','0.500000000'),('-ss','0.200000000')):
                self.assertEqual(args[args.index(option)+1],value)
            spawn.reset_mock()
            for options in ({'video_stream':-1},{'audio_stream':'0'},{'duration':0},{'duration':float('inf')}):
                with self.assertRaises(ValueError):play_audio_video(self.path,self.original,0.,context(),Event(),**options)
            spawn.assert_not_called()
    def test_stop_before_start_never_spawns(self):
        stop=Event();stop.set()
        with patch('media_toolkit.playback.find_tool',side_effect=AssertionError('spawned')):
            play_audio_video(self.path,self.original,0.,context(),stop)
    def test_stop_and_cancel_wait_for_process_before_return(self):
        for cancel in (False,True):
            with self.subTest(cancel=cancel):
                started=Event();stop=Event();ctx=context();children=[];errors=[]
                real=subprocess.Popen
                def spawn(args,**kwargs):
                    self.assertIn('file,pipe',args);self.assertIn('-autoexit',args);self.assertIn('-sync',args)
                    p=real([sys.executable,'-c','import time;time.sleep(30)'],**kwargs)
                    children.append(p);started.set();return p
                def run():
                    try:play_audio_video(self.path,self.original,0.,ctx,stop)
                    except BaseException as e:errors.append(e)
                with patch('media_toolkit.playback.find_tool',return_value='ffplay'),patch('media_toolkit.playback.subprocess.Popen',side_effect=spawn):
                    # stop_process on Windows uses subprocess.run -> Popen
                    # too; only intercept the FFplay invocation, not taskkill.
                    def spawn_or_real(args,**kwargs):
                        return spawn(args,**kwargs) if args[0]=='ffplay' else real(args,**kwargs)
                    with patch('media_toolkit.playback.subprocess.Popen',side_effect=spawn_or_real):
                        t=Thread(target=run);t.start()
                        try:
                            self.assertTrue(started.wait(5))
                            if cancel:ctx.cancel.set()
                            else:stop.set()
                        finally:t.join(15)
                self.assertFalse(t.is_alive())
                self.assertIsNotNone(children[0].poll())
                self.assertEqual(len(errors),int(cancel))
                if cancel:self.assertIsInstance(errors[0],Cancelled)
                renamed=self.path.with_name('renamed.mp4');self.path.rename(renamed);renamed.rename(self.path)
