import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from media_toolkit.catalog import Catalog
from media_toolkit.duplicate_plan import analyze_index, plan_moves, apply_plan, resume_duplicate_plan
from media_toolkit.files import Journal, identity
from media_toolkit.jobs import Cancelled
from test_core import context


class Recovery(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)/'source';self.root.mkdir()
        self.state=Path(self.temp.name)/'state'
        self.db=self.state/'journal.sqlite3'
    def tearDown(self):self.temp.cleanup()
    def item(self,name):
        return self.root/(name+'.jpg'),self.root/'dest'/(name+'.jpg')
    def pending(self,journal,src,dst):
        src.write_bytes(b'original')
        dst.parent.mkdir(exist_ok=True)
        op=journal.db.execute("INSERT INTO operations(kind,src,dst,before,state) VALUES('move',?,?,?,'planned')",
            (str(src),str(dst),json.dumps(identity(src)))).lastrowid
        journal.db.commit();return op
    def test_journal_recovery_proves_move_undo_or_aborted_without_touching_files(self):
        with Journal(self.db) as j:
            a,b=self.item('moved');op=self.pending(j,a,b);os.rename(a,b)
            c,d=self.item('not-started');aborted=self.pending(j,c,d)
            e,f=self.item('both');uncertain=self.pending(j,e,f);f.write_bytes(b'original')
            g,h=self.item('lost');lost=self.pending(j,g,h);g.unlink()
            i,k=self.item('different-id');different=self.pending(j,i,k);k.write_bytes(i.read_bytes());i.unlink()
            m,n=self.item('undo');m.write_bytes(b'undo');undone=j.move(m,n,context())
            j.db.execute("UPDATE operations SET state='undoing' WHERE id=?",(undone,));j.db.commit()
            os.rename(n,m)
            counts=j.reconcile(context())
            self.assertEqual(counts,{'confirmed':1,'aborted':1,'undone':1,'uncertain':3})
            states=dict(j.db.execute('SELECT id,state FROM operations'))
            self.assertEqual(states,{op:'confirmed',aborted:'aborted',uncertain:'uncertain',lost:'uncertain',different:'uncertain',undone:'undone'})
            self.assertFalse(a.exists());self.assertEqual(b.read_bytes(),b'original')
            self.assertTrue(c.exists());self.assertFalse(d.exists());self.assertTrue(e.exists());self.assertTrue(f.exists())
            self.assertEqual(j.undo(context(),op),f'Operațiunea {op} anulată.')
            self.assertEqual(a.read_bytes(),b'original')
    def test_other_instance_cannot_reconcile_live_writer(self):
        with Journal(self.db):
            with self.assertRaises(RuntimeError):Journal(self.db)
        with Journal(self.db) as j:self.assertEqual(j.unresolved(),0)

    def plan(self):
        a,b=self.root/'a.jpg',self.root/'b.jpg'
        a.write_bytes(b'photo');b.write_bytes(a.read_bytes())
        filename=self.state/'duplicate-plan-test.sqlite3'
        with Catalog(self.state) as index:
            plan=sqlite3.connect(filename)
            try:
                total=index.scan(self.root,context(),False,'photo')
                with patch('media_toolkit.duplicate_plan.probe',return_value={'width':100,'height':100,'fps':None,'duration':None}), patch('media_toolkit.duplicate_plan.rich_samples',return_value=[]):
                    analyze_index(index,'photo','Rapid',context(),total)
                plan_moves(index,plan,self.root,'photo',context())
            finally:plan.close()
        return filename,a,b
    def interrupt(self,filename):
        # Crash/cancel after journal confirms, before plan acknowledges move.
        original=Journal.move
        def crash(j,*args,**kwargs):
            original(j,*args,**kwargs)
            raise Cancelled('simulated restart')
        plan=sqlite3.connect(filename)
        try:
            with patch.object(Journal,'move',crash),self.assertRaises(Cancelled):
                apply_plan(plan,self.state,context())
            self.assertEqual(plan.execute("SELECT value FROM run WHERE key='status'").fetchone()[0],'applying')
            self.assertEqual(plan.execute("SELECT COUNT(*) FROM moves WHERE status='planned'").fetchone()[0],2)
        finally:plan.close()

    def test_resume_after_confirmed_move_before_plan_commit(self):
        filename,a,b=self.plan();self.interrupt(filename)
        self.assertEqual(sum(p.exists() for p in (a,b)),1)
        result=resume_duplicate_plan(filename,self.state,context())
        self.assertIn('Exacte: 2',result)
        with Journal(self.db) as j:
            self.assertEqual(j.db.execute("SELECT COUNT(*) FROM operations WHERE state='confirmed'").fetchone()[0],2)
            j.undo(context());j.undo(context())
        self.assertEqual(a.read_bytes(),b'photo');self.assertEqual(b.read_bytes(),b'photo')
        with self.assertRaises(ValueError):resume_duplicate_plan(filename,self.state,context())
    def test_resume_refuses_undone_member(self):
        filename,a,b=self.plan();self.interrupt(filename)
        with Journal(self.db) as j:j.undo(context())
        result=resume_duplicate_plan(filename,self.state,context())
        self.assertIn('nemodificate/neconfirmate: 2',result)
        self.assertTrue(a.exists());self.assertTrue(b.exists())
    def test_resume_refuses_changed_destination(self):
        filename,a,b=self.plan();self.interrupt(filename)
        moved=next((self.root/'Duplicate exacte').iterdir());moved.write_bytes(b'external modification')
        result=resume_duplicate_plan(filename,self.state,context())
        self.assertIn('nemodificate/neconfirmate: 2',result)
        self.assertEqual(moved.read_bytes(),b'external modification')
        self.assertEqual(sum(p.exists() for p in (a,b)),1)
    def test_resume_ready_report_then_no_repeat(self):
        filename,a,b=self.plan()
        self.assertIn('Exacte: 2',resume_duplicate_plan(filename,self.state,context()))
        with self.assertRaises(ValueError):resume_duplicate_plan(filename,self.state,context())
    def test_reject_plan_destination_outside_root(self):
        filename,a,b=self.plan()
        plan=sqlite3.connect(filename)
        try:
            plan.execute('UPDATE moves SET dst=? WHERE id=(SELECT MIN(id) FROM moves)',
                         (str(self.root.parent/'other.jpg'),));plan.commit()
        finally:plan.close()
        with self.assertRaises(ValueError):resume_duplicate_plan(filename,self.state,context())
        self.assertTrue(a.exists());self.assertTrue(b.exists())
    def test_resume_legacy_interrupted_plan_requires_manual_review(self):
        filename,a,b=self.plan()
        plan=sqlite3.connect(filename)
        try:plan.execute("UPDATE run SET value='applying' WHERE key='status'");plan.commit()
        finally:plan.close()
        with self.assertRaisesRegex(ValueError,'Plan vechi'):resume_duplicate_plan(filename,self.state,context())
        self.assertTrue(a.exists());self.assertTrue(b.exists())
