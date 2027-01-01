import tempfile,unittest,shutil,os
from pathlib import Path
from media_toolkit.live_scan import scan
from media_toolkit.engine import ffmpeg
from test_core import context

class Live(unittest.TestCase):
    def test_change_parallelism(self):
        from threading import Lock
        from unittest.mock import patch
        from time import sleep
        from media_toolkit.files import identity
        limit=[1]
        peak=[0]
        lock=Lock()
        running=set()
        def watch(path):
            with lock:
                running.add(path)
                peak[0]=max(peak[0],len(running))
                if len(running)==4:limit[0]=1
                elif peak[0]==1:limit[0]=4
            sleep(.4)
            with lock:running.discard(path)
            return identity(path)
        for i in range(10):(self.root/f'{i}.mp4').write_bytes(bytes([i]))
        with patch('media_toolkit.live_scan.identity',side_effect=watch):
            scan(self.root,self.state,'video','Exacte','Rapid',lambda:limit[0],self.ctx)
        self.assertEqual(peak[0],4)
        self.assertEqual(limit[0],1)
        self.assertEqual(len(list(self.root.iterdir())),10)

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg')
    def test_local_thumbnail(self):
        from unittest.mock import Mock
        from media_toolkit.thumbnail import fix_one,Thumbnail
        path=self.root/'test.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96','-t','2','-c:v','libx264',path],self.ctx)
        before=path.read_bytes()
        self.state.mkdir()
        session=Mock()
        session.probe.return_value=Thumbnail('not-returned','missing')
        result=fix_one(path,None,self.state,self.ctx,session=session)
        self.assertEqual(result.status,'unfixed')
        self.assertFalse(list(Path(self.state).parent.rglob('*.jpg')))
        self.assertEqual(path.read_bytes(),before)

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg')
    def test_probable_photos(self):
        from media_toolkit.photo_search import cv2,np
        img=cv2.resize(np.random.default_rng(42).integers(0,255,(25,25,3),dtype=np.uint8),(420,420))
        cv2.imwrite(str(self.root/'a.png'),img)
        img[50:100,100:160]=0
        cv2.imwrite(str(self.root/'b.png'),img)
        before=sorted(p.read_bytes() for p in self.root.iterdir())
        scan(self.root,self.state,'photo','Probabile','Mediu',lambda:2,self.ctx,faces=False)
        self.assertEqual(before,sorted(p.read_bytes() for p in (self.root/'Duplicate probabile').iterdir()))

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
        self.assertEqual(next(p for p in (self.root/'Duplicate posibile').iterdir() if p.stem.endswith(('_b','_ab'))).stat().st_size,size)

    @unittest.skipUnless(os.name=='nt' and shutil.which('ffmpeg'),'Windows')
    def test_shell(self):
        from media_toolkit.shell_session import ShellSession
        path=self.root/'test.png'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=320x240','-frames:v','1',path],self.ctx)
        with ShellSession() as session:
            self.assertEqual(session.probe(path,self.ctx,force=True).status,'available')
