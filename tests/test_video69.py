import sqlite3
import unittest
from unittest.mock import Mock,patch
from pathlib import Path
from media_toolkit.duplicate_plan import fragment_candidates
from media_toolkit.ui import App


class Video69(unittest.TestCase):
    def test_aligned_clip_beats_ten_reversed_sequences(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TEMP TABLE anchors(k INTEGER,item INTEGER,pos INTEGER,PRIMARY KEY(k,item)) WITHOUT ROWID;
            CREATE TEMP TABLE query_frames(k INTEGER PRIMARY KEY,pos INTEGER);
            CREATE TABLE details(id INTEGER PRIMARY KEY,duration REAL);
        """)
        db.executemany('INSERT INTO details VALUES(?,60)',[(i,) for i in range(12)])
        track=[(i/2,(100+i)*0x10001000100010001000100010001) for i in range(15)]
        for i in range(10):
            fragment_candidates(db,i,track[::-1],60)
        fragment_candidates(db,10,[None]*6+track[:9],60)
        result=fragment_candidates(db,11,track,7.5)
        self.assertEqual(result[10],0)
        self.assertEqual(len(result),8)

    def test_review_action_forces_strict_without_moves(self):
        app=Mock()
        app.state_dir=Path('state')
        app.scan_job.side_effect=lambda name,path,job:job('context')
        buttons={}
        with patch('media_toolkit.ui.tk.StringVar') as var,patch('media_toolkit.ui.tk.BooleanVar') as flag,\
                patch('media_toolkit.ui.ttk') as widgets,patch('media_toolkit.ui.full_duplicates') as analyze:
            var.return_value.get.return_value='source'
            flag.return_value.get.return_value=False
            def button(parent,text,command):
                buttons[text]=command
                return Mock()
            widgets.Button.side_effect=button
            App.duplicate(app,'Duplicate Video')
            next(fn for text,fn in buttons.items() if 'fragmente' in text)()
            analyze.assert_called_once_with(Path('source'),app.state_dir,'video','Strict',False,'context',apply=False)
