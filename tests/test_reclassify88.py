import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from media_toolkit.files import Journal,digest,identity
from media_toolkit.reclassify import apply
from media_toolkit.jobs import Cancelled
from test_core import context

class Recovery(unittest.TestCase):
    def test_estimates_require_manual_opt_in(self):
        with tempfile.TemporaryDirectory() as d:
            state,a,b,ctx,rows,plan=self.make(Path(d))
            for row in rows:row['confidence']='orientativă'
            plan.write_text(json.dumps(rows))
            apply(plan,state,ctx)
            self.assertEqual(a.read_bytes(),b'quality')
            apply(plan,state,ctx,allow_estimates=True)
            self.assertEqual(a.read_bytes(),b'duration')

    def make(self,root):
        state=root/'state';state.mkdir()
        a,b=root/'Video12_a.mp4',root/'Video12_b.mp4'
        a.write_bytes(b'quality');b.write_bytes(b'duration')
        ctx=context()
        rows=[dict(src=str(x),dst=str(y),identity=identity(x),hash=digest(x,ctx),status='preview',confidence='exactă') for x,y in [(a,b),(b,a)]]
        plan=state/('reclassify-'+'c'*32+'.json')
        plan.write_text(json.dumps(rows))
        return state,a,b,ctx,rows,plan
    def test_cancel_rolls_back_first_stage(self):
        with tempfile.TemporaryDirectory() as d:
            state,a,b,ctx,rows,plan=self.make(Path(d))
            original=Journal.move
            calls=[]
            def move(journal,*args,**kw):
                if calls:raise Cancelled('test')
                calls.append(1)
                return original(journal,*args,**kw)
            with patch.object(Journal,'move',move):
                with self.assertRaises(Cancelled):apply(plan,state,ctx)
            self.assertEqual(a.read_bytes(),b'quality')
            self.assertEqual(b.read_bytes(),b'duration')
            self.assertFalse(any('temp' in r for r in json.loads(plan.read_text())))
    def test_resume_crash_during_second_stage(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            state,a,b,ctx,rows,plan=self.make(root)
            with Journal(state/'journal.sqlite3') as journal:
                for i,row in enumerate(rows):
                    tmp=root/('.mt-reclass-'+format(i,'032x')+'.mp4')
                    row['temp']=str(tmp)
                    journal.move(row['src'],tmp,ctx,expected=row['identity'])
                journal.move(rows[0]['temp'],rows[0]['dst'],ctx,expected=identity(rows[0]['temp']))
            plan.write_text(json.dumps(rows))
            apply(plan,state,ctx)
            self.assertEqual(a.read_bytes(),b'duration')
            self.assertEqual(b.read_bytes(),b'quality')
            self.assertTrue(all(r['status']=='applied' for r in json.loads(plan.read_text())))
            self.assertEqual(list(root.glob('.mt-reclass-*')),[])
    def test_changed_source_is_not_renamed(self):
        with tempfile.TemporaryDirectory() as d:
            state,a,b,ctx,rows,plan=self.make(Path(d))
            a.write_bytes(b'edited independently')
            with self.assertRaises(ValueError):apply(plan,state,ctx)
            self.assertEqual(a.read_bytes(),b'edited independently')
            self.assertEqual(b.read_bytes(),b'duration')

