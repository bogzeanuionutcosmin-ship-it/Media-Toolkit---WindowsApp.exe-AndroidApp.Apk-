from pathlib import Path
import json
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from media_toolkit import duplicate_plan
from media_toolkit.engine import ffmpeg,probe,MediaError
from media_toolkit.jobs import Cancelled
from media_toolkit.visual_transforms import RGB_BYTES
from test_core import context


def metadata(**changes):
    return dict({'batch_safe':True,'duration':4.,'width':128,'height':96,
                 'fps':12.,'codec':'h264','format':'mov,mp4,m4a,3gp,3g2,mj2'},**changes)


class SamplingPolicy(unittest.TestCase):
    def test_batch_uses_same_anchors_and_fallback_counters(self):
        meta=metadata();times=duplicate_plan.sample_times('video',4.,'Rapid')
        raw=bytes(i%256 for i in range(RGB_BYTES));stats=dict(batch=0,fallback=0,independent=0)
        with patch('media_toolkit.duplicate_plan.batch_frames',return_value=[raw]*len(times)) as batch, \
             patch('media_toolkit.duplicate_plan.rich_samples') as old:
            result=duplicate_plan.sample_media('clip.mp4','video',4.,'Rapid',meta,context(),stats)
            self.assertEqual(result,[duplicate_plan.sample(t,raw) for t in times])
            batch.assert_called_once();old.assert_not_called()
        self.assertEqual(stats,dict(batch=1,fallback=0,independent=0))
        with patch('media_toolkit.duplicate_plan.batch_frames',side_effect=MediaError('decode')), \
             patch('media_toolkit.duplicate_plan.rich_samples',return_value=['old']) as old:
            self.assertEqual(duplicate_plan.sample_media('clip.mp4','video',4.,'Rapid',meta,context(),stats),['old'])
            old.assert_called_once()
        self.assertEqual(stats,dict(batch=1,fallback=1,independent=1))

    def test_unknown_or_large_media_stays_independent(self):
        for kind,meta in (('photo',metadata()),('video',metadata(batch_safe=False)),
                          ('video',metadata(width=1920)),('video',metadata(duration=120.))):
            with patch('media_toolkit.duplicate_plan.batch_frames') as batch, \
                 patch('media_toolkit.duplicate_plan.rich_samples',return_value=[]) as old:
                duplicate_plan.sample_media('clip.mp4',kind,meta['duration'],'Rapid',meta,context())
                batch.assert_not_called();old.assert_called_once()

    def test_cancel_never_falls_back(self):
        with patch('media_toolkit.duplicate_plan.batch_frames',side_effect=Cancelled('cancel')), \
             patch('media_toolkit.duplicate_plan.rich_samples') as old:
            with self.assertRaises(Cancelled):
                duplicate_plan.sample_media('clip.mp4','video',4.,'Rapid',metadata(),context())
            old.assert_not_called()

    def test_probe_restricts_stream_metadata(self):
        stream={'width':128,'height':96,'avg_frame_rate':'12/1','r_frame_rate':'12/1',
                'codec_name':'h264','duration':'4.0','start_time':'0.0','nb_frames':'48',
                'pix_fmt':'yuv420p','disposition':{'attached_pic':0}}
        fmt={'format_name':'mov,mp4,m4a,3gp,3g2,mj2','duration':'4.0','start_time':'0.0'}
        for streams,format_,expected in (
            ([stream],fmt,True),([stream,stream],fmt,False),
            ([dict(stream,disposition={'attached_pic':1})],fmt,False),
            ([dict(stream,r_frame_rate='25/1')],fmt,False),
            ([dict(stream,side_data_list=[{'rotation':90}])],fmt,False),
            ([dict(stream,nb_frames='N/A')],fmt,False),
            ([stream],dict(fmt,start_time='1'),False)):
            with patch('media_toolkit.engine.run_tool',return_value=json.dumps({'streams':streams,'format':format_}).encode()):
                self.assertIs(probe('clip.mp4',context())['batch_safe'],expected)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class RealSampling(unittest.TestCase):
    def test_production_batch_plan_and_warm_cache(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=root.parent/'state'
            src=root/'a.mp4'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=12','-t','4',
                    '-c:v','libx264','-pix_fmt','yuv420p','-threads','1',src],context())
            meta=probe(src,context());self.assertTrue(meta['batch_safe'])
            old=duplicate_plan.rich_samples(src,'video',meta['duration'],'Rapid',context())
            new=duplicate_plan.sample_media(src,'video',meta['duration'],'Rapid',meta,context())
            self.assertEqual(old,new)
            original=src.read_bytes()
            duplicate_plan.full_duplicates(root,state,'video','Rapid',False,context(),apply=False)
            first=next(state.glob('duplicate-plan-*.sqlite3'))
            db=sqlite3.connect(first)
            try:self.assertEqual(dict(db.execute('SELECT key,value FROM run'))['sampling_batch'],'1')
            finally:db.close()
            with patch('media_toolkit.duplicate_plan.sample_media',side_effect=AssertionError('cache miss')):
                duplicate_plan.full_duplicates(root,state,'video','Rapid',False,context(),apply=False)
            self.assertEqual(src.read_bytes(),original)
