from pathlib import Path
import tempfile,unittest,shutil,sqlite3,os
from unittest.mock import patch
from media_toolkit.engine import ffmpeg
from media_toolkit.duplicate_plan import full_duplicates
from media_toolkit.duplicate_checks import same_detail,overlap
from media_toolkit.thumbnail import fix_one,Thumbnail
from media_toolkit.shell_session import ShellSession
from test_core import context

class Windows68(unittest.TestCase):
    def test_patch(self):
        a=bytes([40])*108*108*3
        b=bytearray(a)
        for i in range(6):b[324*i:324*i+18]=bytes(18)
        self.assertFalse(same_detail(a,b))
        self.assertTrue(same_detail(a,a))

    def test_static(self):
        frames=[(t,1,80,40,b'aaa') for t in range(20)]
        self.assertIsNone(overlap(frames,frames,context()))

    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'prefix.mp4'
            data=bytes(16384)+bytes.fromhex('00000008')+b'ftyp'
            p.write_bytes(data)
            with patch('media_toolkit.thumbnail.probe_thumbnail',return_value=Thumbnail('not-returned','missing')):
                self.assertIn('16 KiB',fix_one(p,None,None,context()).detail)
            self.assertEqual(p.read_bytes(),data)

    @unittest.skipUnless(os.name=='nt','Windows')
    def test_process_restart(self):
        with ShellSession() as session:
            with patch.object(session,'_start',side_effect=OSError('unavailable')):
                self.assertEqual(session.probe('missing.mp4',context()).status,'unavailable')
            session.probe('missing.mp4',context())
            pid=session.process.pid
            session.process.kill()
            session.process.wait()
            session.probe('missing.mp4',context())
            self.assertNotEqual(pid,session.process.pid)
        self.assertIsNone(session.process)

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg')
    def test_local_edit_is_not_moved(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'source'
            root.mkdir()
            a=root/'original.png'
            b=root/'edit.png'
            ctx=context()
            ctx.collect_possible=True
            ffmpeg(['-f','lavfi','-i','testsrc2=size=216x216:rate=1','-frames:v','1',a],ctx)
            ffmpeg(['-i',a,'-vf','drawbox=x=80:y=70:w=12:h=10:color=white:t=fill','-frames:v','1',b],ctx)
            before=[p.read_bytes() for p in (a,b)]
            result=full_duplicates(root,Path(d)/'state','photo','Strict',False,ctx)
            self.assertEqual(before,[p.read_bytes() for p in (a,b)])
            self.assertIn('perechi de revizuit: 1',result)

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg')
    def test_video_fragment(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'source'
            root.mkdir()
            a=root/'long.mp4'
            b=root/'excerpt.mp4'
            ctx=context()
            ctx.collect_possible=True
            ffmpeg(['-f','lavfi','-i','testsrc2=size=176x144:rate=20','-t','26','-c:v','libx264','-threads','1',a],ctx)
            ffmpeg(['-ss','16.5','-i',a,'-t','6','-c:v','libx264','-threads','1',b],ctx)
            state=Path(d)/'state'
            full_duplicates(root,state,'video','Strict',False,ctx,apply=False)
            db=sqlite3.connect(next(state.glob('duplicate-plan-*.sqlite3')))
            try:
                rows=db.execute('SELECT evidence FROM candidates').fetchall()
                self.assertTrue(rows)
                self.assertIn('manual:fragment',rows[0][0])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM moves WHERE status='held'").fetchone()[0],2)
            finally:db.close()
