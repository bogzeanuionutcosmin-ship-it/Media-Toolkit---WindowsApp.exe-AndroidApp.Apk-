"""Local preview of existing duplicate groups."""
import json,os
from pathlib import Path
from tkinter import ttk,messagebox
from .reclassify import apply

def show(app,plan):
    rows=json.loads(Path(plan).read_text('utf-8'))
    app.clear()
    ttk.Button(app.body,text='← Duplicate Video',command=lambda:app.duplicate('Duplicate Video')).pack(anchor='w')
    columns=('group','old','new','duration','resolution','fps','codec','rate','audio','score','confidence','reason')
    tree=ttk.Treeview(app.body,columns=columns,show='headings',height=16)
    titles=('Grup','Nume actual','Recomandat','Durată','Rezoluție','FPS','Codec','Bitrate video','Bitrate audio','Scor vizual','Încredere','Motiv')
    for key,title in zip(columns,titles):
        tree.heading(key,text=title)
        tree.column(key,width=110)
    tree.pack(fill='both',expand=True)
    filter_bar=ttk.Frame(app.body)
    filter_bar.pack(fill='x')
    import tkinter as tk
    selected=tk.StringVar(value='Toate')
    selector=ttk.Combobox(filter_bar,textvariable=selected,state='readonly',
        values=('Toate','Nume de corectat','Nume corect','Durate diferite','Codecuri diferite','Cazuri ambigue'))
    selector.pack(side='left')
    for i,r in enumerate(rows):
        m=r.get('metadata',{})
        v=m.get('video',{})
        audio=m.get('audio',[])
        suffix=Path(r['dst']).stem.rsplit('_',1)[-1]
        tree.insert('','end',iid=str(i),values=(r['group'],Path(r['src']).name,Path(r['dst']).name,
            m.get('duration',''),f"{v.get('width','')} × {v.get('height','')}",m.get('fps',''),v.get('codec_name',''),
            m.get('bitrate') or 'indisponibil',sum(int(s.get('bit_rate') or 0) for s in audio) or 'indisponibil',
            r.get('quality_score',''),r.get('confidence','neconfirmată'),r.get('reason','Cadre aliniate, toleranțe durată și FPS')),tags=(suffix,))
    tree.tag_configure('a',background='#165c36')
    tree.tag_configure('b',background='#163c70')
    tree.tag_configure('ab',background='#603482')
    def filter_rows(*_):
        choice=selected.get()
        groups={}
        for r in rows:groups.setdefault((str(Path(r['src']).parent),r['group']),[]).append(r)
        for i,r in enumerate(rows):
            siblings=groups[(str(Path(r['src']).parent),r['group'])]
            durations=[s.get('metadata',{}).get('duration') or 0 for s in siblings]
            codecs={s.get('metadata',{}).get('video',{}).get('codec_name') for s in siblings}
            visible=(choice=='Toate' or choice=='Nume de corectat' and r['src']!=r['dst'] or
                choice=='Nume corect' and r['src']==r['dst'] or
                choice=='Cazuri ambigue' and r['status']=='ambiguous' or
                choice=='Durate diferite' and max(durations)-min(durations)>.5 or
                choice=='Codecuri diferite' and len(codecs)>1)
            if visible:tree.reattach(str(i),'','end')
            else:tree.detach(str(i))
    selected.trace_add('write',filter_rows)
    scroll=ttk.Scrollbar(app.body,orient='horizontal',command=tree.xview)
    tree.configure(xscrollcommand=scroll.set)
    scroll.pack(fill='x')
    def open_selected():
        for key in tree.selection():os.startfile(rows[int(key)]['src'])
    ttk.Button(app.body,text='Deschide clipul selectat',command=open_selected).pack(anchor='w')
    def confirm():
        if messagebox.askyesno('Reclasificare','Aplic recomandările previzualizate?'):
            app.submit('Reclasificare',lambda ctx:apply(Path(plan),app.state_dir,ctx))
    ttk.Button(app.body,text='Aplică numele recomandate',command=confirm).pack(anchor='w')

