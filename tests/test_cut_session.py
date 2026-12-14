from pathlib import Path
from fractions import Fraction
import shutil
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch, Mock

from media_toolkit.cut_session import CutSession
from media_toolkit.jobs import Cancelled
from test_core import context


class CutSessionLifecycle(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.state=Path(self.temp.name)
        self.session=CutSession(self.state/'video.mp4',self.state)
        self.index=Mock(count=10,duration=2.0)
        self.index.seconds.side_effect=lambda n:n*.2

    def tearDown(self):
        self.session.retire()
        self.temp.cleanup()

    def load(self):
        with patch('media_toolkit.cut_session.make_index',return_value=self.index),patch('media_toolkit.cut_session.preview_frame',return_value=b'ppm'):
            return self.session.load(context())

    def test_idle_retirement_closes_once_and_returns_only_metadata(self):
        data=self.load()
        self.assertEqual(data,{'frame':0,'count':10,'seconds':0.,'duration':2.,'image':b'ppm'})
        self.session.retire();self.session.retire()
        self.index.close.assert_called_once()
        with self.assertRaises(Cancelled):self.session.seek(1,context())

    def test_failed_first_preview_closes_index(self):
        with patch('media_toolkit.cut_session.make_index',return_value=self.index),patch('media_toolkit.cut_session.preview_frame',side_effect=ValueError('decode')):
            with self.assertRaises(ValueError):self.session.load(context())
        self.index.close.assert_called_once()
        self.session.retire();self.index.close.assert_called_once()

    def test_retirement_during_indexing_discards_result_and_closes(self):
        entered=Event();release=Event();errors=[]
        def build(*args):
            entered.set()
            if not release.wait(5):raise RuntimeError('test timeout')
            return self.index
        def worker():
            try:self.session.load(context())
            except BaseException as e:errors.append(e)
        with patch('media_toolkit.cut_session.make_index',side_effect=build),patch('media_toolkit.cut_session.preview_frame',return_value=b'ppm'):
            t=Thread(target=worker);t.start()
            try:
                self.assertTrue(entered.wait(5))
                self.session.retire()
                self.index.close.assert_not_called()
            finally:release.set();t.join(5)
            self.assertFalse(t.is_alive())
        self.assertEqual(len(errors),1);self.assertIsInstance(errors[0],Cancelled)
        self.index.close.assert_called_once()

    def test_active_export_keeps_index_until_completion(self):
        self.load();entered=Event();release=Event();results=[];errors=[]
        def encode(*args):
            entered.set()
            if not release.wait(5):raise RuntimeError('test timeout')
            self.index.close.assert_not_called()
            return self.state/'result.mp4'
        def worker():
            try:results.append(self.session.export(self.state,0,5,context(),'keep'))
            except BaseException as e:errors.append(e)
        with patch('media_toolkit.cut_session.cut_indexed',side_effect=encode):
            t=Thread(target=worker);t.start()
            try:
                self.assertTrue(entered.wait(5));self.session.retire()
                self.index.close.assert_not_called()
            finally:release.set();t.join(5)
            self.assertFalse(t.is_alive())
        self.assertEqual(errors,[]);self.assertEqual(results,[str(self.state/'result.mp4')])
        self.index.close.assert_called_once()
        with self.assertRaises(Cancelled):self.session.export(self.state,0,5,context(),'keep')

    def test_reload_closes_previous_index(self):
        self.load();second=Mock(count=10,duration=2.0)
        second.seconds.return_value=0.
        with patch('media_toolkit.cut_session.make_index',return_value=second),patch('media_toolkit.cut_session.preview_frame',return_value=b'ppm'):
            self.session.load(context())
        self.index.close.assert_called_once()
        self.session.retire();second.close.assert_called_once()


    def test_playback_maps_container_time_then_redecodes_exact_frame(self):
        self.load()
        self.index.first=10;self.index.time_base=Fraction(1,10);self.index.origin=.5
        self.index.source=self.session.source;self.index.before=[1,2,3,4];self.index.video=2
        self.index.frame_at.return_value=4
        seen=[];stop=Event()
        def playback(path,before,start,ctx,event,emit,*,video_stream):
            self.assertAlmostEqual(start,.9)
            self.assertEqual(video_stream,2)
            emit(1.3,b'approximate')
            event.set()
            return 1.3
        with patch('media_toolkit.cut_session.play_preview',side_effect=playback),patch('media_toolkit.cut_session.preview_frame',return_value=b'exact') as preview:
            result=self.session.play(2,context(),stop,lambda t,data:seen.append((t,data)))
            preview.assert_called_once()
            self.assertEqual(preview.call_args.args[1],4)
        self.assertAlmostEqual(self.index.frame_at.call_args.args[0],.8)
        self.assertAlmostEqual(seen[0][0],.8)
        self.assertEqual(seen[0][1],b'approximate')
        self.assertEqual(result['frame'],4)
        self.assertEqual(result['image'],b'exact')

    def test_playback_already_stopped_or_last_frame_uses_exact_only(self):
        self.load()
        stop=Event();stop.set()
        with patch('media_toolkit.cut_session.play_preview') as play,patch('media_toolkit.cut_session.preview_frame',return_value=b'exact'):
            self.assertEqual(self.session.play(3,context(),stop,lambda *_:None)['frame'],3)
            self.assertEqual(self.session.play(9,context(),Event(),lambda *_:None)['frame'],9)
            play.assert_not_called()

    def test_retirement_during_playback_prevents_final_decode(self):
        self.load()
        self.index.first=0;self.index.time_base=Fraction(1,10);self.index.origin=0
        self.index.source=self.session.source;self.index.before=[1,2,3,4];self.index.video=0
        def playback(*args,**kwargs):
            self.session.retire()
            self.index.close.assert_not_called()
            return .5
        with patch('media_toolkit.cut_session.play_preview',side_effect=playback),patch('media_toolkit.cut_session.preview_frame') as preview:
            with self.assertRaises(Cancelled):self.session.play(0,context(),Event(),lambda *_:None)
            preview.assert_not_called()
        self.index.close.assert_called_once()


    def test_audio_preview_uses_selected_track_and_interval_keeps_frame(self):
        self.load()
        self.index.first=10;self.index.time_base=Fraction(1,10);self.index.origin=.5
        self.index.source=self.session.source;self.index.before=[1,2,3,4];self.index.video=2;self.index.audio=(0,1)
        with patch('media_toolkit.cut_session.play_audio_video') as play,patch('media_toolkit.cut_session.preview_frame',return_value=b'exact') as preview:
            result=self.session.audio_preview(3,context(),Event(),interval=(2,7),track=1)
            self.assertAlmostEqual(play.call_args.args[2],.9)
            self.assertEqual(play.call_args.kwargs['video_stream'],2)
            self.assertEqual(play.call_args.kwargs['audio_stream'],1)
            self.assertAlmostEqual(play.call_args.kwargs['duration'],1.)
            self.assertEqual(preview.call_args.args[1],3)
            self.assertEqual(result['frame'],3);self.assertEqual(result['image'],b'exact')

    def test_audio_preview_rejects_missing_track_and_invalid_interval(self):
        self.load()
        self.index.audio=()
        with patch('media_toolkit.cut_session.play_audio_video') as play:
            with self.assertRaisesRegex(ValueError,'flux audio'):self.session.audio_preview(0,context(),Event())
            self.index.audio=(1,)
            with self.assertRaisesRegex(ValueError,'Pistă'):self.session.audio_preview(0,context(),Event(),track=1)
            with self.assertRaisesRegex(ValueError,'Interval'):self.session.audio_preview(0,context(),Event(),interval=(2,2))
            play.assert_not_called()

    def test_retirement_during_audio_prevents_stale_preview(self):
        self.load()
        self.index.first=0;self.index.time_base=Fraction(1,10);self.index.origin=0
        self.index.source=self.session.source;self.index.before=[1,2,3,4];self.index.video=0;self.index.audio=(1,)
        def playback(*args,**kwargs):
            self.session.retire();self.index.close.assert_not_called()
        with patch('media_toolkit.cut_session.play_audio_video',side_effect=playback),patch('media_toolkit.cut_session.preview_frame') as preview:
            with self.assertRaises(Cancelled):self.session.audio_preview(0,context(),Event())
            preview.assert_not_called()
        self.index.close.assert_called_once()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class CutPlaybackRealMedia(unittest.TestCase):
    def test_silent_playback_pause_returns_verified_frame_and_releases_source(self):
        from media_toolkit.engine import ffmpeg
        from media_toolkit.files import identity
        from media_toolkit.playback import PPM_HEADER,FRAME_BYTES
        with TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'clip.mp4'
            ffmpeg(['-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                    '-f','lavfi','-i','testsrc2=size=128x96:rate=20',
                    '-map','0:a','-map','1:v','-t','2','-c:a','aac',
                    '-c:v','libx264','-threads','1',source],context())
            before=identity(source);session=CutSession(source,root)
            try:
                first=session.load(context());self.assertEqual(first['count'],40)
                stop=Event();seen=[]
                def emit(t,data):
                    self.assertTrue(data.startswith(PPM_HEADER))
                    self.assertEqual(len(data),len(PPM_HEADER)+FRAME_BYTES)
                    seen.append(t)
                    if len(seen)==3:stop.set()
                result=session.play(0,context(),stop,emit)
                self.assertEqual(len(seen),3)
                self.assertGreaterEqual(result['seconds'],seen[-1]-.000001)
                self.assertLess(result['seconds']-seen[-1],.051)
                exact=session.seek(result['frame'],context())
                self.assertEqual(result['image'],exact['image'])
                self.assertEqual(identity(source),before)
                moved=root/'moved.mp4';source.rename(moved);moved.rename(source)
            finally:session.retire()
            self.assertFalse(list(root.glob('mt-cut-index-*')))
