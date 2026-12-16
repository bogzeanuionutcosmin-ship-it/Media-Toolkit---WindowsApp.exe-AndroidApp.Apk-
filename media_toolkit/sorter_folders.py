"""Recoverable same-volume directory actions for a Sorter session.

No recursive deletion/copy. Directory journal operations precede mapping changes;
unresolved intents are held, not replayed.
"""
import json
import os
from pathlib import Path
import re
import uuid

from .catalog import EXCLUDED
from .files import Journal,direct_directory_identity,verified_presence


def plain_folder_name(name):
    if (not name or name in ('.','..') or name[-1] in ' .' or name.casefold() in EXCLUDED
        or re.search(r'[<>:"/\\|?*\x00-\x1f]',name)
        or re.fullmatch(r'(?:CON|CONIN\$|CONOUT\$|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])',name.split('.')[0],re.I)
        or len(name)>240):
        raise ValueError('Nume de folder invalid sau rezervat')
    return name


def same_path(a,b):
    return os.path.normcase(os.path.normpath(a))==os.path.normcase(os.path.normpath(b))


class FolderActions:
    def init_folder_actions(self):
        self.db.executescript('''CREATE TABLE IF NOT EXISTS folder_intent(
            slot INTEGER PRIMARY KEY CHECK(slot=1),key TEXT,kind TEXT,src TEXT,dst TEXT,
            ident TEXT,floor INTEGER,op INTEGER);
            CREATE TABLE IF NOT EXISTS folder_actions(op INTEGER PRIMARY KEY,key TEXT,kind TEXT,src TEXT,dst TEXT,
            state TEXT NOT NULL DEFAULT 'active'); CREATE INDEX IF NOT EXISTS folder_active ON folder_actions(state,op);''')

    def _folder_target(self,key):
        row=self.db.execute('SELECT path FROM destinations WHERE key=?',(key,)).fetchone()
        if not row:raise ValueError('Tastă fără folder')
        folder=Path(row[0])
        if not same_path(folder.parent,self.root) or folder.name.casefold() in EXCLUDED:
            raise ValueError('Redenumește/șterge doar subfoldere directe, ne-rezervate ale sursei. Pentru alte foldere elimină doar asocierea.')
        before=direct_directory_identity(folder)
        # A registered nested destination would lose its saved path.
        for other,raw in self.destinations():
            if other!=key and (same_path(raw,folder) or any(same_path(parent,folder) for parent in Path(raw).parents)):
                raise ValueError('Folderul conține altă destinație asociată. Elimină mai întâi acea asociere.')
        return folder,before

    def _record_folder_intent(self,key,kind,src,dst,ident,floor,op=None):
        self.db.execute('INSERT INTO folder_intent VALUES(1,?,?,?,?,?,?,?)',
                        (key,kind,str(src),str(dst),json.dumps(ident),floor,op))
        self.db.commit()

    def _finish_folder_move(self,op,key,kind,src,dst):
        row=self.db.execute('SELECT path FROM destinations WHERE key=?',(key,)).fetchone()
        mapped=row is not None and same_path(row[0],src)
        if mapped:
            if kind=='folder-delete':self.db.execute('DELETE FROM destinations WHERE key=?',(key,))
            elif not any(other!=key and same_path(raw,dst) for other,raw in self.destinations()):
                self.db.execute('UPDATE destinations SET path=? WHERE key=?',(dst,key))
            else:mapped=False
        self.db.execute('INSERT INTO folder_actions VALUES(?,?,?,?,?,?)',
                        (op,key,kind,src,dst,'active' if mapped else 'mapping_conflict'))
        self.db.execute('DELETE FROM folder_intent');self.db.commit()
        if not mapped:raise ValueError('Folder mutat în siguranță; asocierea tastă s-a schimbat. Verifică destinațiile.')

    def _finish_folder_undo(self,op,key,kind,src,dst):
        mappings=self.destinations()
        renamed=[other for other,raw in mappings if kind=='folder-rename' and same_path(raw,dst)]
        restored=[other for other,raw in mappings if same_path(raw,src)]
        row=self.db.execute('SELECT path FROM destinations WHERE key=?',(key,)).fetchone()
        # A renamed folder may have received a different shortcut since the
        # operation. Follow its registered destination, not an old key that
        # could now belong to an unrelated folder. Never steal another key.
        if len(renamed)==1 and not restored and renamed[0] not in self.shortcuts().values():
            self.db.execute('UPDATE destinations SET path=? WHERE key=?',(src,renamed[0]));mapped=True
        elif not renamed and len(restored)==1:
            mapped=True
        elif not renamed and not restored and row is None and key not in self.shortcuts().values():
            self.db.execute('INSERT INTO destinations(key,path) VALUES(?,?)',(key,src));mapped=True
        else:mapped=False
        self.db.execute('UPDATE folder_actions SET state=? WHERE op=?',('undone' if mapped else 'undo_mapping_conflict',op))
        self.db.execute('DELETE FROM folder_intent');self.db.commit()
        if not mapped:raise ValueError('Folder restaurat; tasta sau destinația a fost realocată. Adaugă folderul manual.')

    def recover_folders(self,ctx,sync=True):
        intent=self.db.execute('SELECT key,kind,src,dst,ident,floor,op FROM folder_intent').fetchone()
        if not intent and (not sync or not self.db.execute("SELECT 1 FROM folder_actions WHERE state IN ('active','mapping_conflict') LIMIT 1").fetchone()):
            return
        with Journal(self.state/'journal.sqlite3') as journal:
            if intent:
                key,kind,src,dst,ident,floor,op=intent
                journal.reconcile(ctx)
                expected=json.loads(ident)
                if kind=='undo':
                    record=self.db.execute('SELECT kind FROM folder_actions WHERE op=?',(op,)).fetchone()
                    row=journal.db.execute('SELECT state,before FROM operations WHERE id=?',(op,)).fetchone()
                    if record and row and row[0]=='undone' and not verified_presence(dst) and direct_directory_identity(src)==expected:
                        self._finish_folder_undo(op,key,record[0],src,dst)
                    elif record and row and row[0]=='confirmed' and journal.confirmed_at(op,src,dst,row[1],record[0]):
                        self.db.execute('DELETE FROM folder_intent');self.db.commit()
                    else:raise ValueError('Undo folder întrerupt și neclar; verifică jurnalul.')
                else:
                    row=journal.db.execute('SELECT id,state FROM operations WHERE id>? AND src=? AND dst=? AND before=? AND kind=? ORDER BY id DESC LIMIT 1',
                                           (floor,src,dst,ident,kind)).fetchone()
                    if row and row[1]=='confirmed' and journal.confirmed_at(row[0],src,dst,ident,kind):
                        self._finish_folder_move(row[0],key,kind,src,dst)
                    elif (not row or row[1] in ('aborted','undone')) and direct_directory_identity(src)==expected:
                        self.db.execute('DELETE FROM folder_intent');self.db.commit()
                    else:raise ValueError('Operațiune folder întreruptă și neclară; nu se repetă automat.')
            if sync:
                # The global Undo button can restore directories outside this
                # screen. Reconcile only folder history, newest first.
                ceiling=2**63-1
                while True:
                    rows=self.db.execute("SELECT op,key,kind,src,dst FROM folder_actions WHERE state IN ('active','mapping_conflict') AND op<? ORDER BY op DESC LIMIT 128",(ceiling,)).fetchall()
                    if not rows:break
                    for op,key,kind,src,dst in rows:
                        ctx.check();ceiling=op
                        state=journal.db.execute('SELECT state FROM operations WHERE id=?',(op,)).fetchone()
                        if state and state[0]=='undone':
                            # Earlier undo may have moved the same tree again.
                            # Only its journal effect is reconciled here.
                            self._finish_folder_undo(op,key,kind,src,dst)

    def _folder_action(self,key,kind,ctx,name=None):
        self.recover(ctx);self.recover_folders(ctx)
        key=key.lower().strip()
        with Journal(self.state/'journal.sqlite3') as journal:
            src,before=self._folder_target(key)
            if kind=='folder-delete':dst=self.root/'.media-toolkit-trash'/uuid.uuid4().hex/src.name
            else:
                dst=self.root/plain_folder_name(name)
                if same_path(src,dst):raise ValueError('Alege un nume diferit (nu doar litere mari/mici).')
                if any(same_path(raw,dst) for _,raw in self.destinations()):raise ValueError('Destinație deja asociată')
            if verified_presence(dst):raise FileExistsError(dst)
            floor=journal.db.execute('SELECT COALESCE(MAX(id),0) FROM operations').fetchone()[0]
            self._record_folder_intent(key,kind,src,dst,before,floor)
            op=journal.move_directory(src,dst,ctx,kind,expected=before)
            self._finish_folder_move(op,key,kind,str(src),str(dst))

    def rename_folder(self,key,name,ctx):self._folder_action(key,'folder-rename',ctx,name)

    def delete_folder(self,key,ctx):self._folder_action(key,'folder-delete',ctx)

    def undo_folder(self,ctx):
        self.recover(ctx);self.recover_folders(ctx)
        row=self.db.execute("SELECT op,key,kind,src,dst FROM folder_actions WHERE state IN ('active','mapping_conflict') ORDER BY op DESC LIMIT 1").fetchone()
        if row is None:return
        op,key,kind,src,dst=row
        with Journal(self.state/'journal.sqlite3') as journal:
            record=journal.db.execute('SELECT before,after,state FROM operations WHERE id=?',(op,)).fetchone()
            if not record or record[2]!='confirmed' or not journal.confirmed_at(op,src,dst,record[0],kind):
                raise ValueError('Folder indisponibil pentru Undo; verifică jurnalul.')
            # Refuse conflicts before writing an intent.
            if verified_presence(src):raise FileExistsError(src)
            journal._guard_folder_undo(op,dst,ctx)
            self._record_folder_intent(key,'undo',src,dst,json.loads(record[1]),0,op)
            journal.undo(ctx,op)
            self._finish_folder_undo(op,key,kind,src,dst)
