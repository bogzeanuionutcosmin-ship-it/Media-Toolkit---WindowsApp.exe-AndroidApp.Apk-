import tempfile,unittest,shutil,os
from pathlib import Path
from media_toolkit.live_scan import scan
from media_toolkit.engine import ffmpeg
from test_core import context

class Live(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'source'
        self.root.mkdir()
        self.state=Path(tmp.name)/'state'
        self.ctx=context()

    def test_exact(self):
        for ext in ('QT','m1v','3gpp'):
            (self.root/('a.'+ext)).write_bytes(b'identical')
        (self.root/'unique.mp4').write_bytes(b'other')
        result=scan(self.root,self.state,'video','Exacte','Rapid',lambda:4,self.ctx)
        self.assertIn('Mutate'.lower(),result)
        self.assertEqual(len(list((self.root/'Duplicate exacte').iterdir())),3)
        self.assertTrue((self.root/'unique.mp4').exists())

    def test_photo(self):
        for name in ('a','b'):
            (self.root/(name+'.png')).write_bytes(b'copy')
        scan(self.root,self.state,'photo','Exacte','Rapid',lambda:2,self.ctx)
        self.assertTrue((self.root/'Duplicate exacte'/'Foto1_a.png').is_file())

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg')
    def test_full(self):
        long=self.root/'z.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=176x144:rate=10,hue=h=2*t','-t','150','-c:v','libx264',long],self.ctx)
        for t in (98,99):
            ffmpeg(['-ss',str(t),'-i',long,'-t','9','-c:v','libx264',self.root/f'{t}.mp4'],self.ctx)
        size=long.stat().st_size
        result=scan(self.root,self.state,'video','Totală','Mediu',lambda:1,self.ctx)
        self.assertIn('mutate 3',result)
        self.assertEqual((self.root/'Duplicate posibile'/'Video1_a.mp4').stat().st_size,size)

    @unittest.skipUnless(os.name=='nt' and shutil.which('ffmpeg'),'Windows')
    def test_shell(self):
        from media_toolkit.shell_session import ShellSession
        path=self.root/'test.png'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=320x240','-frames:v','1',path],self.ctx)
        with ShellSession() as session:
            self.assertEqual(session.probe(path,self.ctx,force=True).status,'available')
