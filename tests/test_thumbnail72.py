import os,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from media_toolkit.thumbnail import fix_one,Thumbnail
from media_toolkit.thumbnail_repair import fingerprints,layout
from media_toolkit.engine import ffmpeg
from media_toolkit.shell_session import ShellSession
from test_core import context

@unittest.skipUnless(os.name=='nt' and shutil.which('ffmpeg'),'Windows FFmpeg')
class Repair72(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.p=self.root/'film.mp4'
        self.ctx=context()
        ffmpeg(['-f','lavfi','-i','testsrc2=size=320x240:rate=25','-f','lavfi','-i',
                'anullsrc=r=44100:cl=stereo','-t','2','-c:v','libx264','-c:a','aac',self.p],self.ctx)
        self.original=self.p.read_bytes()
        self.sha=fingerprints(self.p,self.ctx)
        self.miss=Thumbnail('not-returned','missing')
        self.ok=Thumbnail('available','bitmap')
    def test_cover(self):
        session=Mock()
        with ShellSession() as real:
            def check(path,ctx,**kwargs):
                if session.probe.call_count<=3:return self.miss
                return real.probe(path,ctx,**kwargs)
            session.probe.side_effect=check
            result=fix_one(self.p,None,self.root,self.ctx,session=session)
            self.assertEqual(result.status,'fixed',result.detail)
        self.assertEqual(fingerprints(self.p,self.ctx),self.sha)
        layout(self.p,self.ctx,True)
        self.assertEqual(list(self.root.iterdir()),[self.p])
    def test_restore(self):
        session=Mock()
        session.probe.side_effect=[self.miss,self.miss,self.ok,self.miss]
        result=fix_one(self.p,None,self.root,self.ctx,session=session)
        self.assertIn('finală',result.detail)
        self.assertEqual(self.p.read_bytes(),self.original)
        self.assertEqual(list(self.root.iterdir()),[self.p])
