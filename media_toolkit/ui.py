"""Lightweight Tk interface. Only the worker touches large folders or media tools."""
from pathlib import Path
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from .jobs import Worker
from .modules import analyze
from .files import Journal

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
            ttk.Button(box,text=name,command=self.analyzer if name=='File Analyzer' else lambda n=name:self.unavailable(n)).pack(fill='x')
            ttk.Label(box,text=desc if name=='File Analyzer' else desc+' · în dezvoltare').pack(anchor='w',pady=3)
        self.body.columnconfigure(0,weight=1); self.body.columnconfigure(1,weight=1)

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
