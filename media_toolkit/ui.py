"""Lightweight Tk interface. Only the worker touches large folders or media tools."""
from pathlib import Path
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from .jobs import Worker
from .modules import analyze
from .files import Journal
from .duplicates import exact_duplicates
from .operations import convert, cut, frames, remux_candidate, enhance, ENCODERS, FILTERS

MODULES = [('Duplicate Video','Identificare clipuri duplicate'),('Duplicate Photo','Identificare fotografii duplicate'),
           ('Media Sorter','Sortare prin previzualizare'),('Video Converter','Conversie video'),
           ('File Analyzer','Format, rezoluție, durată, FPS'),('Thumbnail Fixer','Repararea miniaturilor'),
           ('Video Cut','Decupare precisă'),('Frame Extractor','Extragerea cadrelor'),
           ('Video Repair','Recuperarea videoclipurilor'),('Video Enhance','Îmbunătățire video')]


def state_dir():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local'/'share')/'MediaToolkit'


class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Media Toolkit — Windows development'); self.geometry('850x580'); self.minsize(680,480)
        self.worker=Worker(); self.state_dir=state_dir(); self.state_dir.mkdir(parents=True,exist_ok=True)
        self.profile=tk.StringVar(value='Echilibrat'); self.working=tk.StringVar(value='Pregătit'); self.detail=tk.StringVar()
        self.style=ttk.Style(self)
        if 'clam' in self.style.theme_names(): self.style.theme_use('clam')
        self.style.configure('Title.TLabel',font=('Segoe UI',23,'bold'))
        self.style.configure('Subtitle.TLabel',font=('Segoe UI',11))
        header=ttk.Frame(self,padding=16); header.pack(fill='x')
        ttk.Label(header,text='MEDIA TOOLKIT',style='Title.TLabel').pack(side='left')
        ttk.Combobox(header,textvariable=self.profile,values=('Economic','Echilibrat','Maxim'),state='readonly',width=13).pack(side='right')
        self.body=ttk.Frame(self,padding=(16,0,16,12)); self.body.pack(fill='both',expand=True)
        bottom=ttk.Frame(self,padding=12); bottom.pack(fill='x',side='bottom')
        ttk.Label(bottom,textvariable=self.working).pack(anchor='w'); ttk.Label(bottom,textvariable=self.detail,wraplength=730).pack(anchor='w')
        self.progress=ttk.Progressbar(bottom,mode='determinate'); self.progress.pack(fill='x',pady=4)
        ttk.Button(bottom,text='Anulează lucrarea activă',command=self.worker.cancel_current).pack(side='left')
        ttk.Button(bottom,text='Undo ultima operațiune',command=self.undo).pack(side='right')
        self.protocol('WM_DELETE_WINDOW',self.on_close)
        self.home(); self.after(150,self.poll)

    def clear(self):
        for child in self.body.winfo_children(): child.destroy()

    def home(self):
        self.clear(); ttk.Label(self.body,text='Alege modulul',style='Subtitle.TLabel').grid(row=0,column=0,columnspan=2,sticky='w',pady=8)
        for i,(name,desc) in enumerate(MODULES):
            box=ttk.Frame(self.body,padding=7,relief='ridge'); box.grid(row=1+i//2,column=i%2,sticky='nsew',padx=4,pady=4)
            ttk.Button(box,text=name,command=lambda n=name:self.open_module(n)).pack(fill='x')
            ttk.Label(box,text=desc+' · preliminar' if name!='Media Sorter' else desc+' · în dezvoltare').pack(anchor='w',pady=3)
        self.body.columnconfigure(0,weight=1); self.body.columnconfigure(1,weight=1)

    def open_module(self,name):
        if name=='File Analyzer': self.analyzer()
        elif name=='Media Sorter': self.unavailable(name)
        elif name in ('Duplicate Video','Duplicate Photo'): self.duplicate(name)
        else: self.transform_screen(name)

    def path_field(self,label,var,folder=False,allow_folder=False):
        ttk.Label(self.body,text=label).pack(anchor='w')
        row=ttk.Frame(self.body); row.pack(fill='x',pady=4)
        ttk.Entry(row,textvariable=var).pack(side='left',fill='x',expand=True)
        def pick(is_folder):
            value=filedialog.askdirectory(parent=self) if is_folder else filedialog.askopenfilename(parent=self)
            if value:var.set(value)
        ttk.Button(row,text='Folder…' if folder else 'Fișier…',command=lambda:pick(folder)).pack(side='right')
        if allow_folder and not folder:ttk.Button(row,text='Folder…',command=lambda:pick(True)).pack(side='right')

    def duplicate(self,name):
        self.clear(); ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        ttk.Label(self.body,text=name,style='Title.TLabel').pack(anchor='w')
        source=tk.StringVar(); recursive=tk.BooleanVar(value=False)
        self.path_field('Folder sursă',source,True)
        ttk.Checkbutton(self.body,text='Include subfolderele (opțional)',variable=recursive).pack(anchor='w')
        ttk.Label(self.body,text='Etapa actuală: identificare exactă SHA-256. Analiza vizuală și modurile Rapid/Medie/Strict, numerotarea unicelor și clasificarea corupției urmează.',wraplength=620).pack(anchor='w',pady=10)
        def begin():
            src=source.get().strip(); rec=recursive.get(); kind='video' if name=='Duplicate Video' else 'photo'
            if not src: messagebox.showwarning('Media Toolkit','Alege sursa.');return
            if not messagebox.askyesno('Duplicate exacte','Mutați toate exemplarele grupurilor exacte? Unicele nu sunt modificate.'):return
            self.submit(name,lambda ctx:exact_duplicates(Path(src),self.state_dir,kind,rec,ctx))
        ttk.Button(self.body,text='Caută duplicate exacte',command=begin).pack(anchor='w')

    def transform_screen(self,name):
        self.clear();ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        ttk.Label(self.body,text=name,style='Title.TLabel').pack(anchor='w')
        source=tk.StringVar(); dest=tk.StringVar(value=str(Path.home()/'Desktop'/'Media Toolkit Results'))
        self.path_field('Sursă',source,allow_folder=name=='Video Converter');self.path_field('Destinație',dest,True)
        fields={}
        def option(key,label,values=None,default=''):
            var=tk.StringVar(value=default);fields[key]=var
            row=ttk.Frame(self.body);row.pack(fill='x',pady=3);ttk.Label(row,text=label,width=25).pack(side='left')
            if values:ttk.Combobox(row,textvariable=var,values=values,state='readonly').pack(side='left')
            else:ttk.Entry(row,textvariable=var,width=20).pack(side='left')
        if name=='Video Converter':
            option('format','Format',tuple(ENCODERS),'mp4');option('scale','Înălțime opțională (px)');option('fps','FPS opțional')
        elif name=='Video Cut':option('start','Început (secunde)',default='0');option('end','Sfârșit (secunde)')
        elif name=='Frame Extractor':
            option('format','Format cadre',('png','jpg','webp'),'png');option('interval','Interval secunde (gol=toate)');option('start','Început opțional');option('end','Sfârșit opțional')
        elif name=='Video Enhance':option('filter','Filtru',tuple(FILTERS),'Claritate');option('preview','Mod',('Preview 5 secunde','Clip complet'),'Preview 5 secunde')
        limitations={'Video Converter':'Conversie CPU; originalul este mutat după validarea rezultatului. Setările avansate și recuperarea corupției rămân în dezvoltare.', 'Video Cut':'Păstrarea unui interval în secunde; editarea cadru cu cadru și eliminarea intro-urilor nu sunt încă disponibile.', 'Frame Extractor':'Extrage cadre disponibile; rezultatul parțial poate rămâne pe disc la eroare. Estimarea exactă a spațiului este în dezvoltare.', 'Thumbnail Fixer':'Remux manual fără recomprimare; nu verifică încă miniaturile Explorer.', 'Video Repair':'Remux candidat, nu confirmă reparare completă.', 'Video Enhance':'Filtre convenționale, preview exportat separat. AI și comparația în UI sunt în dezvoltare.'}
        ttk.Label(self.body,text=limitations.get(name,''),wraplength=620).pack(anchor='w',pady=8)
        def begin():
            a,b=source.get().strip(),dest.get().strip();opts={k:v.get().strip() for k,v in fields.items()}
            if not a or not b:messagebox.showwarning('Media Toolkit','Alege sursa și destinația.');return
            src,out=Path(a),Path(b)
            try:
                def num(key,typ=float):return typ(opts[key]) if opts.get(key) else None
                if name=='Video Converter':
                    if not messagebox.askyesno('Conversie','După conversie, originalul se mută în destinație. Continui?'):return
                    height,fps=num('scale',int),num('fps');action=lambda ctx:convert(src,out,opts['format'],ctx,self.state_dir,height,fps)
                elif name=='Video Cut':
                    start,end=num('start'),num('end');action=lambda ctx:cut(src,out,start,end,ctx)
                elif name=='Frame Extractor':
                    interval,start,end=num('interval'),num('start'),num('end');action=lambda ctx:frames(src,out,opts['format'],interval,ctx,start,end)
                elif name=='Video Enhance':action=lambda ctx:enhance(src,out,opts['filter'],ctx,opts['preview']=='Preview 5 secunde')
                else:action=lambda ctx:remux_candidate(src,out,ctx,name=='Video Repair')
                self.submit(name,action)
            except (ValueError,TypeError) as e:messagebox.showerror('Media Toolkit',str(e))
        ttk.Button(self.body,text='Pornește',command=begin).pack(anchor='w',pady=8)

    def unavailable(self,name):
        self.clear(); ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        ttk.Label(self.body,text=f'{name} — în dezvoltare',style='Subtitle.TLabel').pack(pady=25)
        ttk.Label(self.body,text='Acest modul nu este declarat funcțional încă.').pack()

    def analyzer(self):
        self.clear(); ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        ttk.Label(self.body,text='File Analyzer',style='Title.TLabel').pack(anchor='w',pady=8)
        root=tk.StringVar(); mode=tk.StringVar(value='Format'); recursive=tk.BooleanVar(value=False)
        ttk.Label(self.body,text='Folder sursă').pack(anchor='w')
        row=ttk.Frame(self.body); row.pack(fill='x',pady=6)
        ttk.Entry(row,textvariable=root).pack(side='left',fill='x',expand=True)
        def pick():
            value=filedialog.askdirectory(parent=self)
            if value: root.set(value)
        ttk.Button(row,text='Alege…',command=pick).pack(side='right')
        ttk.Combobox(self.body,textvariable=mode,state='readonly',values=('Format','Rezoluție','Durată','FPS')).pack(anchor='w',pady=8)
        ttk.Checkbutton(self.body,text='Include subfolderele (opțional)',variable=recursive).pack(anchor='w')
        ttk.Label(self.body,text='Fișierele vor fi mutate automat în subfoldere. Mutările confirmate pot fi anulate din jurnal.',wraplength=620).pack(anchor='w',pady=8)
        def start():
            p=root.get().strip(); m=mode.get(); rec=recursive.get()
            if not p: messagebox.showwarning('Media Toolkit','Alege un folder sursă.'); return
            if not messagebox.askyesno('Mutare automată',f'Sortezi automat fișierele din:\n{p}\nDupă: {m}?'):return
            self.submit('File Analyzer',lambda ctx:analyze(Path(p),self.state_dir,m,rec,ctx))
        ttk.Button(self.body,text='Pornește analiza',command=start).pack(anchor='w',pady=8)

    def submit(self,name,action):
        try: self.worker.submit(name,action,self.profile.get())
        except RuntimeError as e: messagebox.showerror('Media Toolkit',str(e))

    def undo(self):
        def action(ctx):
            with Journal(self.state_dir/'journal.sqlite3') as journal: return journal.undo(ctx)
        self.submit('Undo',action)

    def poll(self):
        s=self.worker.snapshot()
        self.working.set(f'{s.title} · {s.state} · {s.done}'+(f'/{s.total}' if s.total is not None else '')+f' · Coada: {s.pending}')
        self.detail.set(s.message)
        self.progress.configure(maximum=max(s.total or 1,1),value=s.done if s.total else 0)
        self.after(150,self.poll)

    def on_close(self):
        self.worker.close()
        def wait():
            if self.worker.stopped: self.destroy()
            else: self.after(100,wait)
        wait()


def main(): App().mainloop()
