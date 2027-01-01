"""Local preview of existing duplicate groups."""
import json,os
from pathlib import Path
from tkinter import ttk,messagebox
from .reclassify import apply,undo

def show(app,plan):
    rows=json.loads(Path(plan).read_text('utf-8'))
    app.clear()
    ttk.Button(app.body,text='← Duplicate Video',command=lambda:app.duplicate('Duplicate Video')).pack(anchor='w')
    columns=('group','old','new','duration','resolution','fps','codec','rate','rate_source','audio','size','score','clarity','noise','blocking','confidence','reason')
    tree=ttk.Treeview(app.body,columns=columns,show='headings',height=16)
    titles=('Grup','Nume actual','Recomandat','Durată','Rezoluție','FPS','Codec','Bitrate video','Proveniență bitrate','Bitrate audio','Octeți','Scor relativ','Claritate','Zgomot','Blocuri','Încredere','Motiv')
    for key,title in zip(columns,titles):
        tree.heading(key,text=title)
        tree.column(key,width=110)
    tree.pack(fill='both',expand=True)
    filter_bar=ttk.Frame(app.body)
    filter_bar.pack(fill='x')
    import tkinter as tk
    selected=tk.StringVar(value='Toate')
    selector=ttk.Combobox(filter_bar,textvariable=selected,state='readonly',
        values=('Toate','Nume de corectat','Nume corect','Corectate','Diferențe mari de calitate','Durate diferite','Codecuri diferite','Cazuri ambigue','Erori de analiză'))
    selector.pack(side='left')
    for i,r in enumerate(rows):
        m=r.get('metadata',{})
        v=m.get('video',{})
        audio=m.get('audio',[])
        metrics=r.get('quality_metrics',{})
        suffix=Path(r['dst']).stem.rsplit('_',1)[-1]
        tree.insert('','end',iid=str(i),values=(r['group'],Path(r['src']).name,Path(r['dst']).name,
            m.get('duration',''),f"{v.get('width','')} × {v.get('height','')}",m.get('fps',''),v.get('codec_name',''),
            m.get('bitrate') or 'indisponibil',m.get('bitrate_source',''),sum(int(s.get('bit_rate') or 0) for s in audio) or 'indisponibil',
            m.get('size',''),r.get('quality_score',''),*(round(metrics[k],3) if k in metrics else '' for k in ('clarity','noise','blocking')),
            r.get('confidence','neconfirmată'),r.get('reason','Cadre aliniate, toleranțe durată și FPS')),tags=(suffix,))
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
            scores=[s['quality_score'] for s in siblings if s.get('quality_score') is not None]
            visible=(choice=='Toate' or choice=='Nume de corectat' and r['src']!=r['dst'] or
                choice=='Nume corect' and r['src']==r['dst'] or
                choice=='Corectate' and r['status']=='applied' or
                choice=='Diferențe mari de calitate' and bool(scores) and max(scores)-min(scores)>10 or
                choice=='Cazuri ambigue' and (r['status']=='ambiguous' or r.get('confidence')!='exactă') or
                choice=='Erori de analiză' and r['status']=='ambiguous' or
                choice=='Durate diferite' and max(durations)-min(durations)>.5 or
                choice=='Codecuri diferite' and len(codecs)>1)
            if visible:tree.reattach(str(i),'','end')
            else:tree.detach(str(i))
    selected.trace_add('write',filter_rows)
    scroll=ttk.Scrollbar(app.body,orient='horizontal',command=tree.xview)
    tree.configure(xscrollcommand=scroll.set)
    scroll.pack(fill='x')
    def open_selected():
        for key in tree.selection():
            row=rows[int(key)]
            os.startfile(row['dst'] if row['status']=='applied' else row['src'])
    ttk.Button(app.body,text='Deschide clipul selectat',command=open_selected).pack(anchor='w')
    allow_estimates=tk.BooleanVar(value=False)
    ttk.Checkbutton(app.body,text='Include estimările orientative după verificarea mea vizuală',variable=allow_estimates).pack(anchor='w')
    def confirm():
        allow=allow_estimates.get()
        if messagebox.askyesno('Reclasificare','Aplic recomandările previzualizate? Estimările incerte sunt incluse numai dacă ai bifat opțiunea de verificare manuală.'):
            app.submit('Reclasificare',lambda ctx:apply(Path(plan),app.state_dir,ctx,allow_estimates=allow))
    ttk.Button(app.body,text='Aplică numele recomandate',command=confirm).pack(anchor='w')
    ttk.Button(app.body,text='Undo întreaga reclasificare',command=lambda:app.submit('Undo reclasificare',lambda ctx:undo(Path(plan),app.state_dir,ctx))).pack(anchor='w')

