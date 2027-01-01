import unittest,json,tempfile
from pathlib import Path
from unittest.mock import patch
from media_toolkit.quality_metadata import metadata,choose_equal
from media_toolkit.engine import MediaError
from test_core import context

class Metadata(unittest.TestCase):
    def test_missing_video(self):
        with patch('media_toolkit.quality_metadata.run_tool',return_value=b'{"streams": [], "format": {}}'):
            with self.assertRaises(MediaError):metadata(Path('none'),context())
    def test_packet_estimate_not_container(self):
        data={'streams':[dict(codec_type='video',codec_name='h264',width=100,height=100)],'format':{'size':'999999','duration':'20'}}
        packets={'packets':[dict(dts_time='0',duration_time='1',size='100'),dict(dts_time='1',duration_time='1',size='300')]}
        with patch('media_toolkit.quality_metadata.run_tool',side_effect=[json.dumps(data).encode(),json.dumps(packets).encode()]):
            m=metadata(Path('none'),context())
        self.assertEqual(m['bitrate'],1600)
        self.assertEqual(m['bitrate_source'],'packet sample (estimate)')
        self.assertEqual(m['integrity'],'not fully decoded')
    def test_cross_codec_and_estimates_not_bitrate_race(self):
        a,b=object(),object()
        def info(codec,rate,source='stream'):
            return dict(video=dict(codec_name=codec,width=100,height=100),fps=30,duration=10,bitrate=rate,bitrate_source=source)
        for codecs,source in [(('h264','hevc'),'stream'),(('hevc','av1'),'stream'),(('h264','h264'),'packet sample (estimate)')]:
            data={id(a):info(codecs[0],1000,source),id(b):info(codecs[1],10000,source)}
            self.assertIs(choose_equal([a,b],data),a)
    def test_black_frame_rejected(self):
        from media_toolkit.visual_quality import measurements
        self.assertFalse(measurements(bytes(640*360*3))['usable'])

class Cache(unittest.TestCase):
    def test_cache_version_and_changed_source(self):
        from media_toolkit.visual_quality import frame_metrics
        from media_toolkit.live_scan import Entry
        from media_toolkit.files import identity
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'video.mp4';p.write_bytes(b'fake content')
            entry=Entry(p,identity(p),'test-hash',(10,100,30,1))
            ctx=context();ctx.quality_cache=root/'quality'
            fake=dict(score=9,clarity=10,noise=1,blocking=0,usable=True)
            with patch('media_toolkit.visual_quality.ffmpeg',return_value=bytes(640*360*3)),patch('media_toolkit.visual_quality.measurements',return_value=fake):
                self.assertEqual(frame_metrics(entry,2,ctx),fake)
            with patch('media_toolkit.visual_quality.ffmpeg',side_effect=AssertionError('cache miss')):
                self.assertEqual(frame_metrics(entry,2,ctx),fake)
            target=next(ctx.quality_cache.glob('*.json'))
            for metrics,version in [(dict(fake,noise='broken'),4),(dict(fake,score=float('nan')),4),(fake,3)]:
                target.write_text(json.dumps(dict(version=version,metrics=metrics)))
                with patch('media_toolkit.visual_quality.ffmpeg',return_value=bytes(640*360*3)) as decoder,patch('media_toolkit.visual_quality.measurements',return_value=fake):
                    self.assertEqual(frame_metrics(entry,2,ctx),fake)
                    decoder.assert_called_once()
            p.write_bytes(b'changed source')
            with self.assertRaises(MediaError):frame_metrics(entry,2,ctx)

