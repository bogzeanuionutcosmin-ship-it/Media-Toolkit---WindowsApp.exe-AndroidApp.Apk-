from pathlib import Path
import sqlite3,tempfile,unittest,os,shutil
from media_toolkit.duplicate_checks import windows
from media_toolkit.duplicate_plan import full_duplicates,resume_duplicate_plan
from media_toolkit.duplicate_review import preview_pair
from media_toolkit.engine import ffmpeg
from test_core import context


class Adaptive(unittest.TestCase):
    def test_windows(self):
        for d in (10,61,120,360,3600,10800):
            parts=list(windows(d))
            for t in (0,d/2,d-.1):
                self.assertTrue(any(start<=t<start+length for start,length in parts))
        self.assertLess(len(list(windows(360))),len(list(windows(3600))))

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg')
    def test_middle_and_tail(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'source'
            root.mkdir()
            state=Path(d)/'state'
            ctx=context()
            a=root/'long.mp4'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=176x144:rate=10,hue=h=1.6*t,drawbox=x=5:y=4:w=60:h=30:color=black:t=fill:enable=gt(t\\,120)','-t','180','-c:v','libx264','-threads','1',a],ctx)
            for t in (87,173):
                ffmpeg(['-ss',str(t),'-i',a,'-t','6','-c:v','libx264','-threads','1',root/f'{t}.mp4'],ctx)
            full_duplicates(root,state,'video','Strict',False,ctx,apply=False)
            plan=next(state.glob('duplicate-plan-*.sqlite3'))
            db=sqlite3.connect(plan)
            rows=db.execute('SELECT rowid,* FROM candidates').fetchall()
            db.close()
            self.assertFalse(any(row[3] for row in rows),rows)
            rows=[row for row in rows if str(a) in row[1:3]]
            self.assertEqual(len(rows),2,rows)
            for row in rows:
                self.assertIn('manual:fragment:',row[4])
                frames=preview_pair(plan,state,row,0,ctx)
                self.assertFalse(any(f['error'] for f in frames))
                for frame in frames:
                    self.assertFalse(frame['error'])
                    expected=float(Path(next(p for p in row[1:3] if p!=str(a))).stem)
                    self.assertAlmostEqual(frame['position'],expected if Path(frame['path']).resolve()==a.resolve() else 0,delta=0.5)
            self.assertEqual(len(list(root.iterdir())),3)

    @unittest.skipUnless(os.environ.get('MT_MODELS') and shutil.which('ffmpeg'),'local models')
    def test_readonly_photos(self):
        from media_toolkit.photo_search import probable_photos,cv2,np
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'source'
            root.mkdir()
            state=Path(d)/'state'
            ctx=context()
            img=np.random.default_rng(42).integers(0,255,(25,25,3),dtype=np.uint8)
            img=cv2.resize(img,(420,420))
            cv2.imwrite(str(root/'a.png'),img)
            shutil.copyfile(root/'a.png',root/'copy.png')
            img[50:100,100:160]=0
            cv2.imwrite(str(root/'b.png'),img)
            cv2.imwrite(str(root/'c.png'),255-img)
            before={p:p.read_bytes() for p in root.iterdir()}
            result=probable_photos(root,state,False,ctx,True)
            plan=next(state.glob('duplicate-plan-*.sqlite3'))
            db=sqlite3.connect(plan)
            self.assertEqual(db.execute('SELECT * FROM scan_errors').fetchall(),[])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM candidates').fetchone()[0],1,result)
            self.assertFalse(db.execute('SELECT * FROM moves WHERE dst IS NOT NULL').fetchall())
            db.close()
            with self.assertRaises(ValueError):resume_duplicate_plan(plan,state,ctx)
            self.assertEqual(before,{p:p.read_bytes() for p in root.iterdir()})
