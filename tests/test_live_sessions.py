from threading import Event
from time import sleep, monotonic
from unittest import TestCase
from media_toolkit.jobs import Worker,Context,PROFILES
from media_toolkit.catalog import Catalog
from media_toolkit.duplicate_plan import analyze_index,plan_moves,apply_plan
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import sqlite3


class Sessions(TestCase):
    def test_control(self):
        a,b=Worker(),Worker()
        ready,changed,other=Event(),Event(),Event()
        def run(ctx):
            ready.set()
            while True:
                ctx.check()
                if ctx.profile.name=='Maxim':changed.set()
                sleep(.01)
        try:
            a.submit('a',run)
            self.assertTrue(ready.wait(5))
            a.paused.set()
            sleep(.1)
            a.requested='Maxim'
            b.submit('b',lambda ctx:other.set())
            self.assertTrue(other.wait(5))
            self.assertFalse(changed.is_set())
            a.paused.clear()
            self.assertTrue(changed.wait(5))
            a.paused.set()
            a.cancel_current()
            end=monotonic()+5
            while a.snapshot().state!='cancelled' and monotonic()<end:sleep(.02)
            self.assertEqual(a.snapshot().state,'cancelled')
        finally:
            a.close()
            b.close()

    def test_possible(self):
        ctx=Context(Event(),lambda *_:None,PROFILES['Economic'])
        ctx.collect_possible=True
        with TemporaryDirectory() as tmp:
            state=Path(tmp)
            root=state/'src'
            root.mkdir()
            for n in ('a.jpg','b.jpg','c.jpg'):(root/n).write_bytes(n.encode())
            with Catalog(state) as index,patch('media_toolkit.duplicate_plan.probe',return_value={'width':30,'height':30}),patch('media_toolkit.duplicate_plan.sample_media',return_value=[]):
                total=index.scan(root,ctx,False,'photo')
                analyze_index(index,'photo','Strict',ctx,total)
                index.db.execute("INSERT INTO edges VALUES(1,2,0,'review:corner-top-left')")
                plan=sqlite3.connect(':memory:')
                plan_moves(index,plan,root,'photo',ctx)
                self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE category='possible'").fetchone()[0],2)
                apply_plan(plan,state,ctx)
                self.assertEqual(len(list((root/'Duplicate posibile').glob('Foto*_*'))),2)
                self.assertEqual(len(list(root.glob('?.jpg'))),1)
                plan.close()
