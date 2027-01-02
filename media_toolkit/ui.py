"""Lightweight Tk interface. Only the worker touches large folders or media tools."""
from pathlib import Path
import os
import base64
import sqlite3
from queue import Queue, Empty, Full
from threading import Event, Lock
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from .jobs import Worker, Cancelled
from .modules import analyze
from .files import Journal, history_page
from .sorter import SortSession
from .playback import play_preview, play_audio_video, latest, ScopedPreview, PrefetchCancelled
from .sorter_frames import ExactFramePreview
from .duplicates import exact_duplicates
from .duplicate_plan import full_duplicates, resume_duplicate_plan
from . import duplicate_review
from .operations import frames
from .video_enhance import EnhanceOptions,enhance_video
from .thumbnail import fix_thumbnails
from .video_repair import repair
from .video_cut import auto_trim
from .cut_session import CutSession
from .intro import scan_intros, apply_intro_plan
from .converter import FORMATS, QUALITY, Options
from .conversion_queue import ConversionQueue
from .diagnostics import doctor_report
from .target_load import target_load_report

MODULES = [('Duplicate Video','Identificare clipuri duplicate'),('Duplicate Photo','Identificare fotografii duplicate'),
           ('Media Sorter','Sortare prin previzualizare'),('Video Converter','Conversie video'),
           ('File Analyzer','Format, rezoluție, durată, FPS'),('Thumbnail Fixer','Repararea miniaturilor'),
           ('Video Cut','Decupare precisă'),('Frame Extractor','Extragerea cadrelor'),
           ('Video Repair','Recuperarea videoclipurilor'),('Video Enhance','Îmbunătățire video')]

PALETTE = {
    'background': '#0A0F1E',
    'surface': '#111A2B',
    'surface_alt': '#17243A',
    'field': '#0D1526',
    'text': '#EAF0FC',
    'muted': '#A4B2C9',
    'blue': '#3B82F6',
    'blue_hover': '#5594FF',
    'blue_pressed': '#2563EB',
    'border': '#26364F',
}


def state_dir():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local'/'share')/'MediaToolkit'


class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Media Toolkit'); self.geometry('1100x760'); self.minsize(900,650)
        self.results=Queue()
        self.result_window=None
        self.closing=False
        self.worker=Worker(self.results); self.conversion_jobs={};self.conversion_lock=Lock(); self.sort_updates=Queue(maxsize=1); self.play_updates=Queue(maxsize=1); self.play_stop=None; self.prefetch_stop=None; self.sort_exact=None; self.cut_session=None; self.sort_token=0; self.sort_keys=[]; self.state_dir=state_dir(); self.state_dir.mkdir(parents=True,exist_ok=True)
        self.main_worker=self.worker
        self.scans={}
        self.profile=tk.StringVar(value='Echilibrat'); self.working=tk.StringVar(value='Pregătit'); self.detail=tk.StringVar()
        self.style=ttk.Style(self)
        if 'clam' in self.style.theme_names(): self.style.theme_use('clam')
        self.configure(background=PALETTE['background'])
        self.option_add('*Text.background',PALETTE['field'])
        self.option_add('*Text.foreground',PALETTE['text'])
        self.option_add('*Text.insertBackground',PALETTE['text'])
        self.option_add('*Text.selectBackground',PALETTE['blue_pressed'])
        self.option_add('*Canvas.background',PALETTE['background'])
        self.option_add('*Canvas.highlightBackground',PALETTE['background'])
        self.option_add('*Listbox.background',PALETTE['field'])
        self.option_add('*Listbox.foreground',PALETTE['text'])
        self.option_add('*Listbox.selectBackground',PALETTE['blue_pressed'])
        self._configure_theme()
        header=ttk.Frame(self,padding=(24,16,24,14),style='Header.TFrame'); header.pack(fill='x')
        brand=ttk.Frame(header,style='Header.TFrame');brand.pack(side='left')
        ttk.Label(brand,text='MT',style='LogoMark.TLabel',padding=(8,5)).pack(side='left',padx=(0,12))
        brand_copy=ttk.Frame(brand,style='Header.TFrame');brand_copy.pack(side='left')
        ttk.Label(brand_copy,text='MEDIA TOOLKIT',style='Brand.TLabel').pack(anchor='w')
        ttk.Label(brand_copy,text='SPAȚIU DE LUCRU LOCAL',style='Eyebrow.TLabel').pack(anchor='w',pady=(2,0))
        profile_box=ttk.Frame(header,style='Header.TFrame');profile_box.pack(side='right')
        ttk.Label(profile_box,text='PROFIL DE LUCRU',style='Eyebrow.TLabel').pack(anchor='e',pady=(0,4))
        ttk.Combobox(profile_box,textvariable=self.profile,values=('Economic','Echilibrat','Maxim'),state='readonly',width=16).pack(anchor='e')
        self.profile.trace_add('write',lambda *_:setattr(self.worker,'requested',self.profile.get()))
        self.body=ttk.Frame(self,padding=(24,0,24,12)); self.body.pack(fill='both',expand=True)
        bottom=ttk.Frame(self,padding=(24,12,24,16),style='Bottom.TFrame'); bottom.pack(fill='x',side='bottom')
        status=ttk.Frame(bottom,style='Bottom.TFrame');status.pack(fill='x')
        ttk.Label(status,text='●',style='StatusDot.TLabel').pack(side='left',padx=(0,7))
        ttk.Label(status,textvariable=self.working,style='Status.TLabel').pack(side='left')
        ttk.Label(bottom,textvariable=self.detail,style='Detail.TLabel',wraplength=1020).pack(anchor='w',pady=(2,5))
        self.file_row=ttk.Frame(bottom,style='Bottom.TFrame')
        self.file_text=ttk.Label(self.file_row,style='Detail.TLabel',width=33)
        self.file_text.pack(side='left')
        self.file_bar=ttk.Progressbar(self.file_row,maximum=100,style='Accent.Horizontal.TProgressbar')
        self.file_bar.pack(side='left',fill='x',expand=True)
        self.tracks=[]
        for _ in range(9):
            line=ttk.Frame(bottom,style='Bottom.TFrame')
            label=ttk.Label(line,style='Detail.TLabel',width=55)
            label.pack(side='left')
            bar=ttk.Progressbar(line,maximum=100,style='Accent.Horizontal.TProgressbar')
            bar.pack(side='left',fill='x',expand=True)
            self.tracks.append((line,label,bar))
        self.progress=ttk.Progressbar(bottom,mode='determinate',style='Accent.Horizontal.TProgressbar'); self.progress.pack(fill='x',pady=(2,9))
        ttk.Button(bottom,text='Anulează',style='Secondary.TButton',command=lambda:self.worker.cancel_current()).pack(side='left')
        ttk.Button(bottom,text='Undo',style='Secondary.TButton',command=self.undo).pack(side='right')
        self.pause_btn=ttk.Button(bottom,text='Pauză',command=self.toggle_pause)
        self.pause_btn.pack(side='left')
        self.tabs=ttk.Frame(header)
        self.tabs.pack(side='left',padx=12)
        ttk.Button(self.tabs,text='Principal',command=lambda:self.select_worker(self.main_worker)).pack(side='left')
        self.metrics=ttk.Label(bottom,style='Detail.TLabel')
        self.metrics.pack(side='left',padx=6)
        from .meter import Meter
        self.meter=Meter()
        self.protocol('WM_DELETE_WINDOW',self.on_close)
        self.home(); self.after(150,self.poll)

    def _configure_theme(self):
        p=PALETTE;style=self.style
        style.configure('.',background=p['background'],foreground=p['text'],font=('Segoe UI',10))
        style.configure('TFrame',background=p['background'])
        style.configure('Header.TFrame',background=p['background'])
        style.configure('Bottom.TFrame',background=p['background'])
        style.configure('TLabel',background=p['background'],foreground=p['text'],font=('Segoe UI',10))
        style.configure('Title.TLabel',font=('Segoe UI',23,'bold'),foreground=p['text'])
        style.configure('Subtitle.TLabel',font=('Segoe UI',11),foreground=p['muted'])
        style.configure('Brand.TLabel',font=('Segoe UI',14,'bold'),foreground=p['text'])
        style.configure('Eyebrow.TLabel',font=('Segoe UI',8,'bold'),foreground=p['muted'])
        style.configure('LogoMark.TLabel',font=('Segoe UI',11,'bold'),foreground='#FFFFFF',background=p['blue'])
        style.configure('Status.TLabel',font=('Segoe UI',10,'bold'),foreground=p['text'])
        style.configure('StatusDot.TLabel',font=('Segoe UI',10,'bold'),foreground='#48D597')
        style.configure('Detail.TLabel',font=('Segoe UI',9),foreground=p['muted'])
        style.configure('Section.TLabel',font=('Segoe UI',11,'bold'),foreground=p['text'])
        style.configure('CardDesc.TLabel',font=('Segoe UI',9),foreground=p['muted'])
        style.configure('CardIndex.TLabel',font=('Segoe UI',9,'bold'),foreground=p['blue'],background=p['surface'])
        style.configure('HeroTitle.TLabel',font=('Segoe UI',22,'bold'),foreground=p['text'],background=p['surface'])
        style.configure('HeroCopy.TLabel',font=('Segoe UI',10),foreground=p['muted'],background=p['surface'])
        style.configure('HeroEyebrow.TLabel',font=('Segoe UI',8,'bold'),foreground='#78AFFF',background=p['surface'])
        style.configure('Hero.TFrame',background=p['surface'],relief='solid',borderwidth=1,bordercolor=p['border'])
        style.configure('ModuleCard.TFrame',background=p['surface'],relief='solid',borderwidth=1,bordercolor=p['border'])
        style.configure('TButton',background=p['surface_alt'],foreground=p['text'],bordercolor=p['border'],font=('Segoe UI',9,'bold'),padding=(10,7),relief='flat')
        style.map('TButton',background=[('disabled',p['surface_alt']),('pressed',p['blue_pressed']),('active',p['blue_hover'])],foreground=[('disabled',p['muted'])])
        style.configure('Secondary.TButton',background=p['surface_alt'],foreground=p['text'],bordercolor=p['border'],padding=(11,8))
        style.map('Secondary.TButton',background=[('pressed',p['blue_pressed']),('active','#22334E')])
        style.configure('Primary.TButton',background=p['blue'],foreground='#FFFFFF',bordercolor=p['blue'],padding=(14,10),font=('Segoe UI',10,'bold'))
        style.map('Primary.TButton',background=[('disabled','#34445F'),('pressed',p['blue_pressed']),('active',p['blue_hover'])],foreground=[('disabled',p['muted'])])
        style.configure('Module.TButton',background=p['surface'],foreground=p['text'],borderwidth=0,anchor='w',padding=(0,3),font=('Segoe UI',11,'bold'))
        style.map('Module.TButton',background=[('pressed',p['surface']),('active',p['surface'])],foreground=[('active',p['blue_hover'])])
        style.configure('TEntry',fieldbackground=p['field'],foreground=p['text'],insertcolor=p['text'],bordercolor=p['border'],lightcolor=p['blue'],darkcolor=p['border'],padding=7)
        style.map('TEntry',fieldbackground=[('disabled',p['surface_alt']),('focus',p['field'])],bordercolor=[('focus',p['blue'])])
        style.configure('TCombobox',fieldbackground=p['field'],foreground=p['text'],background=p['surface_alt'],arrowcolor=p['muted'],bordercolor=p['border'],padding=6)
        style.map('TCombobox',fieldbackground=[('readonly',p['field']),('focus',p['field'])],foreground=[('readonly',p['text'])],selectbackground=[('readonly',p['field'])],selectforeground=[('readonly',p['text'])],background=[('active',p['blue_hover'])])
        style.configure('TCheckbutton',background=p['background'],foreground=p['text'],font=('Segoe UI',9))
        style.map('TCheckbutton',background=[('active',p['background'])],foreground=[('disabled',p['muted'])])
        style.configure('Treeview',background=p['field'],fieldbackground=p['field'],foreground=p['text'],rowheight=27,bordercolor=p['border'])
        style.map('Treeview',background=[('selected',p['blue_pressed'])],foreground=[('selected','#FFFFFF')])
        style.configure('Treeview.Heading',background=p['surface_alt'],foreground=p['text'],font=('Segoe UI',9,'bold'),relief='flat')
        style.map('Treeview.Heading',background=[('active',p['blue_pressed'])])
        style.configure('TScrollbar',background=p['surface_alt'],troughcolor=p['background'],bordercolor=p['background'],arrowcolor=p['muted'])
        style.configure('Accent.Horizontal.TProgressbar',background=p['blue'],troughcolor=p['surface_alt'],bordercolor=p['border'],lightcolor=p['blue'],darkcolor=p['blue'])
        style.configure('TNotebook',background=p['background'],borderwidth=0)
        style.configure('TNotebook.Tab',background=p['surface_alt'],foreground=p['muted'],padding=(12,7))
        style.map('TNotebook.Tab',background=[('selected',p['blue_pressed']),('active',p['surface'])],foreground=[('selected','#FFFFFF'),('active',p['text'])])

    def clear(self):
        if self.play_stop is not None:self.play_stop.set();self.play_stop=None
        if self.prefetch_stop is not None:self.prefetch_stop.set();self.prefetch_stop=None
        if self.sort_exact is not None:self.sort_exact.retire();self.sort_exact=None
        if self.cut_session is not None:self.cut_session.retire();self.cut_session=None
        self.sort_token+=1
        self.sort_undo=None
        for key in self.sort_keys:self.unbind(key)
        self.sort_keys.clear()
        for child in self.body.winfo_children(): child.destroy()

    def home(self):
        self.clear()
        for column in range(3):self.body.columnconfigure(column,weight=1,uniform='module-column')
        hero=ttk.Frame(self.body,padding=(22,19,22,19),style='Hero.TFrame');hero.grid(row=0,column=0,columnspan=3,sticky='ew',pady=(0,17))
        hero_copy=ttk.Frame(hero,style='Hero.TFrame');hero_copy.pack(side='left',fill='both',expand=True)
        ttk.Label(hero_copy,text='BIBLIOTECĂ MEDIA · PROCESARE LOCALĂ',style='HeroEyebrow.TLabel').pack(anchor='w',pady=(0,6))
        ttk.Label(hero_copy,text='Toate instrumentele media, într-un singur loc',style='HeroTitle.TLabel').pack(anchor='w')
        ttk.Label(hero_copy,text='Organizează, analizează, convertește și recuperează fișierele tale.',style='HeroCopy.TLabel').pack(anchor='w',pady=(7,0))
        actions=ttk.Frame(hero,style='Hero.TFrame');actions.pack(side='right',anchor='center',padx=(18,0))
        ttk.Button(actions,text='Test sarcină Full HD',style='Primary.TButton',command=lambda:self.submit('Test sarcină PC',lambda ctx:target_load_report(self.state_dir,ctx))).pack(fill='x')
        ttk.Button(actions,text='Diagnostic PC',style='Secondary.TButton',command=lambda:self.submit('Diagnostic PC',lambda ctx:doctor_report(self.state_dir,ctx))).pack(fill='x',pady=(8,0))
        section=ttk.Frame(self.body);section.grid(row=1,column=0,columnspan=3,sticky='ew',pady=(0,5))
        ttk.Label(section,text='MODULE',style='Eyebrow.TLabel').pack(side='left')
        ttk.Label(section,text='  10 instrumente disponibile',style='Section.TLabel').pack(side='left')
        for i,(name,desc) in enumerate(MODULES):
            row=2+i//3;column=i%3
            box=ttk.Frame(self.body,padding=(14,11,14,10),style='ModuleCard.TFrame')
            box.grid(row=row,column=column,sticky='nsew',padx=(0 if column==0 else 6,0 if column==2 else 6),pady=6)
            heading=ttk.Frame(box,style='ModuleCard.TFrame');heading.pack(fill='x')
            ttk.Label(heading,text=f'{i+1:02d}',style='CardIndex.TLabel').pack(side='left',padx=(0,10))
            ttk.Button(heading,text=name+'   ›',style='Module.TButton',command=lambda n=name:self.open_module(n)).pack(side='left',fill='x',expand=True)
            ttk.Label(box,text=desc,style='CardDesc.TLabel').pack(anchor='w',padx=(27,0),pady=(4,0))
        for row in range(2,6):self.body.rowconfigure(row,weight=1,uniform='module-row')

    def open_module(self,name):
        if name=='File Analyzer': self.analyzer()
        elif name=='Media Sorter': self.sorter()
        elif name=='Video Cut': self.cut_screen()
        elif name=='Video Enhance': self.enhance_screen()
        elif name in ('Duplicate Video','Duplicate Photo'): self.duplicate(name)
        else: self.transform_screen(name)

    def path_field(self,label,var,folder=False,allow_folder=False,parent=None,on_pick=None):
        parent=parent or self.body
        ttk.Label(parent,text=label).pack(anchor='w')
        row=ttk.Frame(parent); row.pack(fill='x',pady=4)
        ttk.Entry(row,textvariable=var).pack(side='left',fill='x',expand=True)
        def pick(is_folder):
            value=filedialog.askdirectory(parent=self) if is_folder else filedialog.askopenfilename(parent=self)
            if value:
                var.set(value)
                if on_pick:on_pick()
        ttk.Button(row,text='Folder…' if folder else 'Fișier…',command=lambda:pick(folder)).pack(side='right')
        if allow_folder and not folder:ttk.Button(row,text='Folder…',command=lambda:pick(True)).pack(side='right')

    def sorter(self):
        self.clear();token=self.sort_token
        exact_cache=ExactFramePreview(self.state_dir);self.sort_exact=exact_cache
        ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        source=tk.StringVar();self.path_field('Folder sursă',source,True,on_pick=lambda:load())
        split=ttk.Frame(self.body);split.pack(fill='both',expand=True)
        left=ttk.Frame(split,padding=4);left.pack(side='left',fill='both',expand=True)
        # Keep the new folder/undo controls reachable on the minimum window.
        side=ttk.Frame(split);side.pack(side='right',fill='both',expand=True)
        side_canvas=tk.Canvas(side,width=320,height=200,highlightthickness=0)
        side_scroll=ttk.Scrollbar(side,orient='vertical',command=side_canvas.yview)
        side_canvas.configure(yscrollcommand=side_scroll.set)
        side_scroll.pack(side='right',fill='y');side_canvas.pack(side='left',fill='both',expand=True)
        right=ttk.Frame(side_canvas,padding=4);side_win=side_canvas.create_window(0,0,window=right,anchor='nw')
        right.bind('<Configure>',lambda e:side_canvas.configure(scrollregion=side_canvas.bbox('all')))
        side_canvas.bind('<Configure>',lambda e:side_canvas.itemconfigure(side_win,width=e.width))
        image=ttk.Label(left,text='Alege folderul');image.pack(fill='both',expand=True)
        caption=tk.StringVar();ttk.Label(left,textvariable=caption,wraplength=390).pack()
        seek=tk.StringVar(value='0');zoom=tk.StringVar(value='1');frame_number=tk.StringVar(value='')
        preview_controls=ttk.Frame(left);preview_controls.pack(fill='x',pady=3)
        ttk.Label(preview_controls,text='Secunde:').pack(side='left')
        ttk.Entry(preview_controls,textvariable=seek,width=8).pack(side='left')
        ttk.Label(preview_controls,text='Zoom foto:').pack(side='left',padx=(8,0))
        zoom_box=ttk.Combobox(preview_controls,textvariable=zoom,values=('1','2','3','4'),width=3,state='readonly')
        zoom_box.pack(side='left')
        target_scroll=ttk.Frame(right);target_scroll.pack(fill='both',expand=True)
        canvas=tk.Canvas(target_scroll,highlightthickness=0,height=100,width=220)
        scrollbar=ttk.Scrollbar(target_scroll,orient='vertical',command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        targets=ttk.Frame(canvas);target_window=canvas.create_window(0,0,window=targets,anchor='nw')
        targets.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(target_window,width=e.width))
        key=tk.StringVar();folder=tk.StringVar()
        ttk.Label(right,text='Tastă (literă/cifră) și nume subfolder').pack(anchor='w')
        ttk.Entry(right,textvariable=key,width=5).pack(anchor='w');ttk.Entry(right,textvariable=folder).pack(fill='x')
        prefetch_enabled=tk.BooleanVar(value=True);cache=[None]
        current={'root':None,'id':None,'busy':False,'image':None,'keys':set(),
                 'identity':None,'duration':0.,'fps':0.,'position':0.,'kind':None,'path':None,'playing':False,'play_generation':0,
                 'shortcuts':{'skip':'s','delete':'x','undo':'z'},'frame':None,'frame_count':None}
        def stop_play():
            if self.play_stop is not None:self.play_stop.set();self.play_stop=None
            current['playing']=False;current['play_generation']+=1
        def stop_prefetch():
            if self.prefetch_stop is not None:self.prefetch_stop.set();self.prefetch_stop=None
        def enqueue(action,root=None,seconds=0.,scale=1.,metadata=None,reload_folders=False,exact_request=None):
            if current['busy']:return
            stop_play();stop_prefetch()
            root=root or current['root']
            if not root:return
            current['busy']=True
            prefetch=Event();self.prefetch_stop=prefetch;want_prefetch=prefetch_enabled.get()
            def job(ctx):
                if token!=self.sort_token and action is None:return 'Preview anterior abandonat'
                payload={'error':'','row':None,'destinations':[],'total':0,'done':0,'image':None}
                published=False
                def publish():
                    nonlocal published
                    if token==self.sort_token:latest(self.sort_updates,(token,payload));published=True
                try:
                    with SortSession(self.state_dir,root) as session:
                        session.load(ctx,sync_folders=reload_folders)
                        action_error='';note=''
                        if action:
                            try:note=action(session,ctx) or ''
                            except Cancelled:raise
                            except Exception as e:action_error=str(e)
                        if token!=self.sort_token:return 'Sesiune anterioară; preview abandonat'
                        if exact_request is not None:
                            item,expected,position,number,step=exact_request
                            try:payload=session.preview_exact(exact_cache,item,expected,position,ctx,number=number,step=step)
                            except Cancelled:raise
                            except Exception as e:
                                payload=session.preview(ctx,seconds,scale,metadata,cached=cache[0])
                                payload['error']='Cadre exacte: '+str(e)[:250]+' · '+payload['error']
                        else:payload=session.preview(ctx,seconds,scale,metadata,cached=cache[0])
                        row=payload['row']
                        exact_cache.retain_only(row[1] if row else None,payload.get('identity'))
                        if action_error:payload['error']=action_error+' · '+payload['error']
                        if isinstance(note,str) and note:payload['notice']=note
                        publish()  # current preview arrives before prefetch
                        if (exact_request is None and want_prefetch and ctx.profile.name!='Economic' and not prefetch.is_set()
                            and token==self.sort_token and not self.worker.snapshot().pending and payload['row']):
                            try:
                                next_row=session.next_pending(payload['row'][0])
                                if next_row and (not cache[0] or cache[0].get('row')!=next_row):
                                    upcoming=session.preview(ScopedPreview(ctx,prefetch),row=next_row)
                                    if upcoming.get('image') and not upcoming.get('error'):cache[0]=upcoming
                            except PrefetchCancelled:pass
                except Cancelled as e:
                    if not published:payload['error']=str(e)
                    raise
                except Exception as e:
                    if not published:payload['error']=str(e)
                finally:
                    if not published:publish()
                return payload['error'] or payload.get('notice') or 'Preview pregătit'
            if not self.submit('Media Sorter · cadru' if action is None and not reload_folders else 'Media Sorter',job):current['busy']=False
        def load():
            if current['busy'] or not source.get().strip():return
            image.configure(image='',text='Se încarcă inventarul…')
            caption.set('Se pregătește previzualizarea…')
            current['root']=Path(source.get().strip()).absolute();current['id']=None;current['identity']=None;cache[0]=None
            enqueue(None,reload_folders=True)
        def move(action):
            if current['busy'] or current['id'] is None:return
            if action!='skip' and current['identity'] is None:
                messagebox.showwarning('Preview','Reîncarcă fișierul înainte de mutare.');return
            if action=='delete' and not messagebox.askyesno('Ștergere recuperabilă','Mută fișierul în carantină?'):return
            item=current['id'];expected=current['identity']
            enqueue(lambda session,ctx:session.apply(item,action,ctx,expected))
        def reposition(delta=None):
            if current['busy'] or current['id'] is None:return
            if delta not in (None,0.) and current['kind']!='video':return
            try:
                position=float(seek.get()) if delta is None else current['position']+delta
                scale=float(zoom.get())
                if not (0<=position<float('inf') or delta is not None):raise ValueError()
            except ValueError:
                messagebox.showwarning('Preview','Introdu o poziție numerică în secunde.');return
            metadata={k:current[k] for k in ('identity','duration','fps')}
            enqueue(None,seconds=max(0.,position),scale=scale,metadata=metadata)
        ttk.Button(preview_controls,text='Salt',command=reposition).pack(side='left',padx=2)
        step_controls=ttk.Frame(left);step_controls.pack(pady=2)
        ttk.Button(step_controls,text='− cadru ~',command=lambda:reposition(-1/(current['fps'] or 25))).pack(side='left')
        ttk.Button(step_controls,text='+ cadru ~',command=lambda:reposition(1/(current['fps'] or 25))).pack(side='left')
        exact_controls=ttk.Frame(left);exact_controls.pack(fill='x',pady=2)
        def exact_seek(step=0,direct=False):
            if current['busy'] or current['kind']!='video' or current['identity'] is None:return
            try:
                number=int(frame_number.get()) if direct else current['frame']
            except ValueError:caption.set('Introdu un număr de cadru întreg.');return
            request=(current['id'],current['identity'],current['position'],number,step)
            enqueue(None,seconds=current['position'],exact_request=request)
        ttk.Button(exact_controls,text='Index exact',command=exact_seek).pack(side='left')
        ttk.Button(exact_controls,text='−',width=3,command=lambda:exact_seek(-1)).pack(side='left')
        ttk.Entry(exact_controls,textvariable=frame_number,width=7).pack(side='left')
        ttk.Button(exact_controls,text='Salt cadru',command=lambda:exact_seek(direct=True)).pack(side='left')
        ttk.Button(exact_controls,text='+',width=3,command=lambda:exact_seek(1)).pack(side='left')
        def start_play():
            if current['playing'] or current['busy'] or current['kind']!='video' or current['identity'] is None:return
            stop_play();stop_prefetch();stop=Event();self.play_stop=stop
            current['playing']=True;current['frame']=None;current['frame_count']=None;frame_number.set('');generation=current['play_generation']
            path=current['path'];expected=current['identity'];position=current['position']
            def job(ctx):
                if stop.is_set() or token!=self.sort_token:return 'Redare oprită'
                error='';lastpos=position
                def emit(t,data):
                    nonlocal lastpos
                    lastpos=t
                    if token==self.sort_token:latest(self.play_updates,(token,generation,t,data,''))
                try:
                    play_preview(path,expected,position,ctx,stop,emit)
                except Cancelled:raise
                except Exception as e:error=str(e)[:250]
                finally:
                    if token==self.sort_token:latest(self.play_updates,(token,generation,lastpos,None,error))
                return error or 'Redare silențioasă oprită'
            if not self.submit('Media Sorter · redare',job):stop_play()
        def start_audio():
            if current['playing'] or current['busy'] or current['kind']!='video' or current['identity'] is None:return
            stop_play();stop_prefetch();stop=Event();self.play_stop=stop
            current['playing']=True;generation=current['play_generation']
            path=current['path'];expected=current['identity'];position=current['position']
            caption.set('Redare audio/video în fereastra FFplay; poziția Tk rămâne neschimbată.')
            def job(ctx):
                if stop.is_set() or token!=self.sort_token:return 'Redare oprită'
                error=''
                try:play_audio_video(path,expected,position,ctx,stop)
                except Cancelled:raise
                except Exception as e:error=str(e)[:250]
                finally:
                    if token==self.sort_token:latest(self.play_updates,(token,generation,position,None,error))
                return error or 'Redare audio/video încheiată'
            if not self.submit('Media Sorter · audio/video',job):stop_play()
        ttk.Button(step_controls,text='Redă ▶',command=start_play).pack(side='left')
        ttk.Button(step_controls,text='Pauză / Stop',command=stop_play).pack(side='left')
        ttk.Button(left,text='Redă cu sunet (FFplay)',command=start_audio).pack(anchor='w')
        def consume_play():
            if token!=self.sort_token:return
            try:
                t,g,pos,data,error=self.play_updates.get_nowait()
                if t==token and g==current['play_generation'] and current['playing']:
                    current['position']=min(pos,current['duration']) if current['duration'] else pos
                    seek.set(f"{current['position']:.3f}")
                    if data is None:
                        current['playing']=False
                        caption.set(error or f"{Path(current['path']).name} · preview oprit")
                    else:
                        try:
                            current['image']=tk.PhotoImage(data=data,format='PPM')
                            image.configure(image=current['image'],text='')
                            caption.set(f"{Path(current['path']).name} · {current['position']:.2f}/{current['duration']:.2f}s · preview silențios")
                        except tk.TclError:stop_play();caption.set('Preview video indisponibil')
            except Empty:pass
            self.after(60,consume_play)
        consume_play()

        zoom_box.bind('<<ComboboxSelected>>',lambda e:reposition(0.) if current['kind']=='photo' else zoom.set('1'))
        def add(create):
            root=current['root'];k=key.get().strip();name=folder.get().strip()
            if not root or current['busy']:
                messagebox.showinfo('Sortare','Încarcă sursa și așteaptă finalizarea inventarului.')
                return
            if create:
                if not name or Path(name).name!=name or name in ('.','..'):messagebox.showwarning('Folder','Introdu un nume simplu.');return
                p=root/name
            else:
                selected=filedialog.askdirectory(parent=self)
                if not selected:return
                p=Path(selected)
            enqueue(lambda session,ctx:session.add_destination(k,p,create))
        ttk.Button(right,text='Creează folder',command=lambda:add(True)).pack(fill='x')
        ttk.Button(right,text='Alege folder existent',command=lambda:add(False)).pack(fill='x')
        def unlink_target():
            k=key.get().strip().lower()
            if k in current['keys'] and messagebox.askyesno('Elimină asociere','Elimină tasta din sesiune, fără a șterge folderul sau fișierele?'):
                enqueue(lambda session,ctx:session.remove_destination(k))
        ttk.Button(right,text='Elimină asociere tastă (nu folder)',command=unlink_target).pack(fill='x')
        def reassign_target():
            if current['busy'] or not current['root']:return
            old=key.get().strip().lower()
            if old not in current['keys']:
                messagebox.showwarning('Taste','Introdu tasta actuală a folderului.');return
            new=simpledialog.askstring('Schimbă tasta folderului',f'Noua tastă pentru {old.upper()} (literă sau cifră):',parent=self)
            if new is not None:
                enqueue(lambda session,ctx:session.reassign_destination(old,new,ctx))
        ttk.Button(right,text='Schimbă tasta folderului',command=reassign_target).pack(fill='x')
        def rename_target():
            k=key.get().strip().lower();name=folder.get().strip()
            if k in current['keys'] and name:
                enqueue(lambda session,ctx:session.rename_folder(k,name,ctx))
        def delete_target():
            k=key.get().strip().lower()
            if k in current['keys'] and messagebox.askyesno('Șterge folder recuperabil','Mută întregul folder și conținutul acestuia în carantina sursei? Nu se șterge definitiv nimic.'):
                enqueue(lambda session,ctx:session.delete_folder(k,ctx))
        folder_controls=ttk.Frame(right);folder_controls.pack(fill='x',pady=2)
        ttk.Button(folder_controls,text='Redenumește',command=rename_target).pack(side='left',expand=True,fill='x')
        ttk.Button(folder_controls,text='Șterge folder',command=delete_target).pack(side='left',expand=True,fill='x')
        ttk.Button(folder_controls,text='Undo folder',command=lambda:enqueue(lambda session,ctx:session.undo_folder(ctx))).pack(side='left',expand=True,fill='x')
        controls=ttk.Frame(right);controls.pack(fill='x',pady=4)
        skip_button=ttk.Button(controls,text='Skip (S)',command=lambda:move('skip'));skip_button.pack(side='left')
        delete_button=ttk.Button(controls,text='Delete (X)',command=lambda:move('delete'));delete_button.pack(side='left')
        self.sort_undo=lambda:enqueue(lambda session,ctx:session.undo(ctx))
        undo_button=ttk.Button(controls,text='Undo (Z)',command=self.sort_undo);undo_button.pack(side='left')
        navigation=ttk.Frame(right);navigation.pack(fill='x',pady=2)
        ttk.Button(navigation,text='← Fișier anterior',command=lambda:enqueue(lambda session,ctx:session.navigate(-1,ctx))).pack(side='left',expand=True,fill='x')
        ttk.Button(navigation,text='Fișier următor →',command=lambda:enqueue(lambda session,ctx:session.navigate(1,ctx))).pack(side='left',expand=True,fill='x')
        ttk.Label(right,text='Navigarea revizitează fișierele în așteptare și Skip, fără Undo. Pentru fișiere mutate/șterse, folosește Undo.',wraplength=310).pack(anchor='w')
        undo_controls=ttk.Frame(right);undo_controls.pack(fill='x',pady=2)
        ttk.Button(undo_controls,text='Undo Move',command=lambda:enqueue(lambda session,ctx:session.undo(ctx,'move'))).pack(side='left',expand=True,fill='x')
        ttk.Button(undo_controls,text='Undo Delete',command=lambda:enqueue(lambda session,ctx:session.undo(ctx,'delete'))).pack(side='left',expand=True,fill='x')
        ttk.Button(undo_controls,text='Undo Skip',command=lambda:enqueue(lambda session,ctx:session.undo(ctx,'skip'))).pack(side='left',expand=True,fill='x')
        def configure_shortcuts():
            if current['busy'] or not current['root']:return
            keys=current['shortcuts']
            result=simpledialog.askstring('Taste acțiuni','Skip, Delete, Undo (trei litere/cifre separate prin virgulă)',
                initialvalue=','.join(keys[k].upper() for k in ('skip','delete','undo')),parent=self)
            if result is None:return
            new=[k.strip() for k in result.split(',')]
            if len(new)!=3:messagebox.showwarning('Taste','Introdu trei taste distincte.');return
            enqueue(lambda session,ctx:session.set_shortcuts(*new))
        ttk.Button(right,text='Configurează taste acțiuni',command=configure_shortcuts).pack(fill='x')
        ttk.Button(right,text='Actualizează inventarul (căi noi)',command=lambda:enqueue(lambda session,ctx:session.refresh_inventory(ctx))).pack(fill='x')
        ttk.Checkbutton(right,text='Prefetch următorul (nu Economic)',variable=prefetch_enabled,
                        command=lambda:stop_prefetch() if not prefetch_enabled.get() else None).pack(anchor='w')
        ttk.Button(right,text='Încarcă / reia sursa',command=load).pack(fill='x')
        ttk.Label(right,text='Folder: introdu tasta și noul nume. Redenumirea/ștergerea fizică este permisă doar pentru subfolderele directe ale sursei; ștergerea este recuperabilă. Preview silențios și index exact opțional; redare cu sunet prin FFplay în fereastră separată.',wraplength=320).pack(anchor='w')
        def invalidate_source(*_):
            # Editing the source invalidates the displayed session immediately.
            # A previously submitted job may finish against its captured root,
            # but its stale preview must never authorize a new action.
            stop_play();stop_prefetch()
            current.update(root=None,id=None,identity=None,kind=None,path=None,image=None,
                           frame=None,frame_count=None,keys=set())
            cache[0]=None
            frame_number.set('');seek.set('0');zoom.set('1')
            image.configure(image='',text='Încarcă noua sursă')
            caption.set('Sursa s-a schimbat. Apasă Încarcă / reia sursa.')
            for child in targets.winfo_children():child.destroy()
        source.trace_add('write',invalidate_source)
        def keypress(event):
            if isinstance(event.widget,(ttk.Entry,tk.Entry,ttk.Combobox)):return
            if not current['root']:return
            k=event.char.lower()
            keys=current['shortcuts']
            if k==keys['undo']:enqueue(lambda session,ctx:session.undo(ctx))
            elif k==keys['skip']:move('skip')
            elif k==keys['delete']:move('delete')
            elif k in current['keys']:move(k)
        self.bind('<KeyPress>',keypress);self.sort_keys.append('<KeyPress>')
        def consume():
            if token!=self.sort_token:return
            try:
                t,payload=self.sort_updates.get_nowait()
                if t==token:
                    current['busy']=False
                    if current['root'] is None:
                        self.after(150,consume);return
                    row=payload['row'];current['id']=row[0] if row else None
                    for field in ('identity','duration','fps','position'):current[field]=payload.get(field,0. if field!='identity' else None)
                    current['kind']=row[2] if row else None;current['path']=row[1] if row else None
                    current['frame']=payload.get('frame');current['frame_count']=payload.get('frame_count')
                    frame_number.set('' if current['frame'] is None else str(current['frame']))
                    seek.set(f"{current['position']:.3f}");zoom.set(str(int(payload.get('zoom',1))))
                    meta=f" · {current['position']:.2f}/{current['duration']:.2f}s · {current['fps']:.2f} FPS" if current['kind']=='video' else ''
                    if current['frame'] is not None:meta+=f" · cadru exact {current['frame']}/{current['frame_count']-1}"
                    if payload.get('item_state')=='skipped':meta+=' · Skip anterior (revizuire)'
                    caption.set((Path(row[1]).name if row else 'Fără fișier disponibil')+f" · {payload['done']}/{payload['total']}"+meta+' · '+payload['error']+' '+payload.get('notice',''))
                    current['shortcuts']=payload.get('shortcuts',{'skip':'s','delete':'x','undo':'z'})
                    for button,label,key_name in ((skip_button,'Skip','skip'),(delete_button,'Delete','delete'),(undo_button,'Undo','undo')):
                        button.configure(text=f"{label} ({current['shortcuts'][key_name].upper()})")
                    if payload['image']:
                        try:
                            current['image']=tk.PhotoImage(data=payload['image'],format='PPM') if payload.get('image_format')=='PPM' else tk.PhotoImage(data=base64.b64encode(payload['image']))
                            image.configure(image=current['image'],text='')
                        except tk.TclError:image.configure(image='',text='Preview indisponibil')
                    else:image.configure(image='',text='Preview indisponibil')
                    for child in targets.winfo_children():child.destroy()
                    current['keys']={k for k,p in payload['destinations']}
                    for k,p in payload['destinations']:
                        ttk.Button(targets,text=f'{k.upper()} · {Path(p).name}',command=lambda key=k:move(key)).pack(fill='x',pady=2)
            except Empty:pass
            self.after(150,consume)
        consume()

    def duplicate(self,name):
        self.clear(); ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        ttk.Label(self.body,text=name,style='Title.TLabel').pack(anchor='w')
        source=tk.StringVar(); recursive=tk.BooleanVar(value=False)
        self.path_field('Folder sursă',source,True)
        ttk.Checkbutton(self.body,text='Include subfolderele (opțional)',variable=recursive).pack(anchor='w')
        photo=name=='Duplicate Photo'
        mode=tk.StringVar(value='Exacte' if photo else 'Parțială')
        speed=tk.StringVar(value='Mediu')
        faces=tk.BooleanVar(value=True)
        if not hasattr(self,'limits'):self.limits={}
        limit=self.limits.setdefault(name,[2])
        parallel=tk.StringVar(value=str(limit[0] or 'Auto'))
        parallel.trace_add('write',lambda *_:limit.__setitem__(0,0 if parallel.get()=='Auto' else int(parallel.get())))
        controls=ttk.Frame(self.body)
        controls.pack(anchor='w',pady=8)
        ttk.Label(self.body,text='Auto măsoară debitul în timpul scanării. Economic până la 2, Echilibrat până la 4, Maxim până la 8.',wraplength=690).pack(anchor='w')
        for column,(title,var,choices) in enumerate((
            ('Analiză',mode,('Exacte','Probabile') if photo else ('Parțială','Totală','Exacte')),
            ('Viteză',speed,('Rapid','Mediu','Lent')),
            ('Fișiere simultan · live',parallel,('Auto','1','2','4','6','8')))):
            ttk.Label(controls,text=title).grid(row=0,column=column,sticky='w')
            ttk.Combobox(controls,textvariable=var,state='readonly',values=choices,width=20).grid(row=1,column=column,padx=(0,12))
        multi_rate=tk.BooleanVar(value=False)
        if photo:
            ttk.Checkbutton(self.body,text='Include chipuri similare la Probabile',variable=faces).pack(anchor='w')
        else:
            ttk.Checkbutton(self.body,text='Pregătește și vitezele mai rapide în aceeași trecere (PyAV pe H.264 compatibil, consum suplimentar la prima rulare)',variable=multi_rate).pack(anchor='w')
        ttk.Label(self.body,text=('Probabile include scene similare. Asemănarea unui chip nu confirmă identitatea.' if photo else
            'Parțială Rapid verifică ferestre scurte și poate rata fragmente. Mediu și Lent verifică mai multe cadre. _a = imagine · _b = durată · _ab = ambele.'),
            wraplength=680).pack(anchor='w',pady=5)
        preview=tk.BooleanVar(value=not photo)
        retry_errors=tk.BooleanVar(value=False)
        if not photo:
            ttk.Checkbutton(self.body,text='Reîncearcă fișierele cu erori de decodare memorate',variable=retry_errors).pack(anchor='w')
        ttk.Checkbutton(self.body,text='Simulare fără mutări · perechile apar în jurnal',variable=preview).pack(anchor='w')
        ttk.Label(self.body,text='Fără simulare: mută duplicatele și media neprocesabilă în Corupte, cu diagnostic separat. Erorile de acces, disc și timeout rămân pe loc.',wraplength=680).pack(anchor='w')
        def start():
            src=source.get().strip()
            if not src:messagebox.showwarning(name,'Alege sursa.');return
            selected,pace,rec,include=mode.get(),speed.get(),recursive.get(),faces.get()
            shared=multi_rate.get()
            dry=preview.get()
            retry=retry_errors.get()
            def run(ctx):
                from .live_scan import scan
                ctx.recursive_scan=rec
                ctx.multi_rate=shared
                ctx.preview_only=dry
                ctx.retry_errors=retry
                ctx.quarantine_unreadable=True
                return scan(Path(src),self.state_dir,'photo' if photo else 'video',selected,pace,lambda:limit[0],ctx,include)
            self.scan_job(name,src,run)
        ttk.Button(self.body,text='Start',style='Primary.TButton',command=start).pack(anchor='w',pady=8)
        if not photo:
            def reclassify():
                folder=filedialog.askdirectory(parent=self,title='Folder duplicate existente')
                if not folder:return
                def work(ctx):
                    from .reclassify import prepare
                    plan=prepare(Path(folder),self.state_dir,ctx)
                    return 'Previzualizare reclasificare salvată în '+str(plan)
                self.scan_job(name,folder,work)
            ttk.Button(self.body,text='Reclasificare duplicate existente',command=reclassify).pack(anchor='w')
            def apply_reclass():
                plan=filedialog.askopenfilename(parent=self,initialdir=self.state_dir,filetypes=[('Reclasificare','reclassify-*.json')])
                if not plan:return
                from .reclassify_view import show
                show(self,Path(plan))
            ttk.Button(self.body,text='Previzualizează / aplică reclasificare',command=apply_reclass).pack(anchor='w')
        def journals():
            import os
            logs=sorted(self.state_dir.glob('duplicate-errors-*.txt'),key=lambda p:p.stat().st_ctime,reverse=True)
            if logs:os.startfile(str(logs[0]))
            else:messagebox.showinfo(name,'Jurnalul se creează la prima analiză.')
        ttk.Button(self.body,text='Deschide ultimul jurnal de erori',command=journals).pack(anchor='w')
        ttk.Button(self.body,text='Toate jurnalele de erori',command=lambda:__import__('os').startfile(str(self.state_dir))).pack(anchor='w')

    def duplicate_review_screen(self,name='Duplicate Video'):
        self.clear();token=self.sort_token
        ttk.Button(self.body,text='← Duplicate',command=lambda:self.duplicate(name)).pack(anchor='w')
        ttk.Label(self.body,text='Verificare perechi · numai citire',style='Subtitle.TLabel').pack(anchor='w')
        plan=tk.StringVar();self.path_field('Plan SQLite salvat',plan)
        weak=tk.BooleanVar(value=True);seconds=tk.StringVar(value='0')
        caption=tk.StringVar(value='Alege un plan finalizat sau un raport fără mutări.')
        current={'busy':False,'rows':{},'first':None,'last':None,'previous':False,'next':False,
                 'plan':None,'weak':True,'images':[None,None],'generation':0}
        replies=Queue(maxsize=1)
        controls=ttk.Frame(self.body);controls.pack(fill='x')
        holder=ttk.Frame(self.body);holder.pack(fill='both',expand=True,pady=2)
        tree=ttk.Treeview(holder,columns=('a','b','evidence'),show='headings',selectmode='browse',height=4)
        for key,title,width in (('a','Sursă',230),('b','Candidat',230),('evidence','Dovadă',150)):
            tree.heading(key,text=title);tree.column(key,width=width,stretch=True)
        scroll=ttk.Scrollbar(holder,orient='vertical',command=tree.yview)
        tree.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');tree.pack(side='left',fill='both',expand=True)
        previews=ttk.Frame(self.body);previews.pack(fill='x')
        labels=[];paths=[]
        for i in range(2):
            col=ttk.Frame(previews,padding=2);col.pack(side='left',fill='both',expand=True)
            pic=ttk.Label(col,text='Fără preview',anchor='center');pic.pack(fill='both',expand=True);labels.append(pic)
            label=tk.StringVar();paths.append(label)
            ttk.Label(col,textvariable=label,wraplength=310).pack(fill='x')
        ttk.Label(self.body,textvariable=caption,wraplength=700).pack(anchor='w')
        def clear_images():
            current['images']=[None,None]
            for i in range(2):
                labels[i].configure(image='',text='Fără preview');paths[i].set('')
        def enqueue(action,work,selected=None):
            if current['busy']:return False
            generation=current['generation']
            def job(ctx):
                if token!=self.sort_token:return 'Verificare abandonată'
                try:
                    if generation!=current['generation']:raise Cancelled('Selecție schimbată')
                    value=work(ctx);status='ok'
                except Cancelled as e:value=str(e);status='cancelled'
                except Exception as e:value=str(e);status='error'
                if token==self.sort_token:latest(replies,(generation,action,status,value,selected))
                return 'Verificare numai citire' if status=='ok' else value
            if self.submit('Duplicate · '+action,job):
                current['busy']=True;return True
            return False
        def load(direction=0):
            if current['busy']:return
            raw=plan.get().strip()
            if not raw:caption.set('Alege planul.');return
            selected_plan=Path(raw).absolute();only_weak=weak.get()
            if direction and (selected_plan!=current['plan'] or only_weak!=current['weak']):direction=0
            if direction<0 and not current['previous']:return
            if direction>0 and not current['next']:return
            cursor=current['first'] if direction<0 else current['last'] if direction>0 else None
            if enqueue('pagină',lambda ctx:duplicate_review.page(selected_plan,self.state_dir,ctx,
                weak=only_weak,cursor=cursor,previous=direction<0)):
                current.update(plan=selected_plan,weak=only_weak);clear_images()
                caption.set('Citesc pagina...')
        def preview():
            if current['busy']:return
            chosen=tree.selection()
            row=current['rows'].get(chosen[0]) if chosen else None
            if row is None:return
            try:t=float(seconds.get())
            except ValueError:caption.set('Secunde invalide');return
            selected_plan=current['plan']
            if enqueue('preview pereche',lambda ctx:duplicate_review.preview_pair(selected_plan,self.state_dir,row,t,ctx),chosen[0]):
                clear_images();caption.set('Verific SHA-256 și decodez două cadre...')
        def selection(_):
            clear_images()
            chosen=tree.selection()
            row=current['rows'].get(chosen[0]) if chosen else None
            if row:
                paths[0].set(row[1]);paths[1].set(row[2])
                caption.set(('Potrivire vizuală confirmată' if row[3] else 'Candidat pentru verificare')+' · '+str(row[4]))
        tree.bind('<<TreeviewSelect>>',selection)
        def invalidate(*_):
            current.update(rows={},first=None,last=None,previous=False,next=False,plan=None,
                           generation=current['generation']+1)
            for item in tree.get_children():tree.delete(item)
            clear_images();caption.set('Încarcă planul / filtrul selectat.')
        plan.trace_add('write',invalidate);weak.trace_add('write',invalidate)
        def receive():
            if token!=self.sort_token:return
            try:
                generation,action,status,value,selected=replies.get_nowait();current['busy']=False
                if generation==current['generation']:
                    if status!='ok':caption.set(str(value))
                    elif action=='pagină':
                        rows=value['rows'];current['rows']={str(row[0]):row for row in rows}
                        current.update(first=rows[0][0] if rows else None,last=rows[-1][0] if rows else None,
                            previous=value['previous'],next=value['next'])
                        for item in tree.get_children():tree.delete(item)
                        for row in rows:tree.insert('', 'end',iid=str(row[0]),
                            values=(Path(row[1]).name,Path(row[2]).name,row[4]))
                        caption.set(f"{len(rows)} perechi în pagină · numai citire")
                    elif tree.selection()==(selected,):
                        for i,item in enumerate(value):
                            paths[i].set(item['path'])
                            if item['image']:
                                try:
                                    image=tk.PhotoImage(data=item['image'],format='PPM',master=self)
                                    current['images'][i]=image;labels[i].configure(image=image,text='')
                                except tk.TclError:labels[i].configure(text='Imagine indisponibilă')
                            else:labels[i].configure(text=item['error'])
                        caption.set('Cadre orientative la pozițiile '+', '.join(f"{item['position']:.3f}s" for item in value)
                            +' · nicio mutare efectuată')
            except Empty:pass
            self.after(100,receive)
        ttk.Checkbutton(controls,text='Doar ambigue',variable=weak).pack(side='left')
        for label,command in (('Încarcă',load),('‹',lambda:load(-1)),('›',lambda:load(1))):
            ttk.Button(controls,text=label,command=command).pack(side='left')
        ttk.Label(controls,text='Secunde:').pack(side='left',padx=(4,0))
        ttk.Entry(controls,textvariable=seconds,width=5).pack(side='left')
        ttk.Button(controls,text='Compară cadre',command=preview).pack(side='left')
        self.after(100,receive)


    def cut_screen(self):
        self.clear();token=self.sort_token
        ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        top=ttk.Frame(self.body);top.pack(fill='x')
        ttk.Label(top,text='Video Cut',style='Title.TLabel').pack(side='left')
        ttk.Button(top,text='Detectare intro…',command=self.intro_screen).pack(side='right')
        source=tk.StringVar();dest=tk.StringVar(value=str(Path.home()/'Desktop'/'Media Toolkit Results'))
        self.path_field('Fișier sursă sau folder pentru tăiere automată',source,allow_folder=True)
        self.path_field('Destinație',dest,True)
        split=ttk.Frame(self.body);split.pack(fill='both',expand=True)
        left=ttk.Frame(split);left.pack(side='left',fill='both',expand=True)
        right=ttk.Frame(split);right.pack(side='right',fill='y')
        panel=tk.Canvas(right,width=300,height=200,highlightthickness=0)
        bar=ttk.Scrollbar(right,orient='vertical',command=panel.yview)
        panel.configure(yscrollcommand=bar.set);bar.pack(side='right',fill='y');panel.pack(side='left',fill='y',expand=True)
        controls=ttk.Frame(panel,padding=(4,0));window=panel.create_window(0,0,window=controls,anchor='nw')
        controls.bind('<Configure>',lambda e:panel.configure(scrollregion=panel.bbox('all')))
        panel.bind('<Configure>',lambda e:panel.itemconfigure(window,width=e.width))
        img=ttk.Label(left,text='Încarcă indexul de cadre pentru previzualizare');img.pack(fill='both',expand=True)
        caption=tk.StringVar(value='Cadre indexate pe disc');ttk.Label(left,textvariable=caption,wraplength=390).pack()
        current={'session':None,'count':0,'frame':0,'busy':False,'image':None,'generation':0,
                 'exact':False,'playing':False,'stop':None}
        replies=Queue(maxsize=1);live_frames=Queue(maxsize=1)
        position=tk.StringVar(value='0');start=tk.StringVar(value='0');end=tk.StringVar(value='1')
        mode=tk.StringVar(value='Păstrează intervalul')
        head=tk.StringVar(value='0');tail=tk.StringVar(value='0');audio_track=tk.StringVar(value='1')
        def enqueue(title,work):
            if current['busy']:return False
            current['busy']=True;generation=current['generation']
            def action(ctx):
                try:
                    value=work(ctx)
                    if token==self.sort_token:latest(replies,(generation,'ok',value))
                    return value if isinstance(value,str) else 'Previzualizare / tăiere finalizată.'
                except Exception as e:
                    if token==self.sort_token:latest(replies,(generation,'error',str(e)))
                    raise
            if not self.submit(title,action):current['busy']=False;return False
            return True
        def display(value):
            n=value['frame'];count=value['count']
            current.update(count=count,frame=n,exact=True)
            position.set(str(n))
            try:
                photo=tk.PhotoImage(data=value['image'],format='PPM',master=self)
                current['image']=photo;img.configure(image=photo,text='')
            except tk.TclError:
                current['image']=None;img.configure(image='',text='Previzualizare indisponibilă')
            caption.set(f"Cadru {n} / {count-1} · {value['seconds']:.3f}s · durată {value['duration']:.3f}s"+(' · '+value['notice'] if value.get('notice') else ''))
        def receive():
            if token!=self.sort_token:return
            try:
                gen,seconds,data=live_frames.get_nowait()
                if gen==current['generation'] and current['playing']:
                    try:
                        photo=tk.PhotoImage(data=data,format='PPM',master=self)
                        current['image']=photo;img.configure(image=photo,text='')
                        caption.set(f'Redare silențioasă · ~{seconds:.3f}s · Pauză pentru cadru exact')
                    except tk.TclError:
                        pause();caption.set('Previzualizare indisponibilă')
            except Empty:pass
            try:
                generation,status,value=replies.get_nowait();current['busy']=False
                current['playing']=False;current['stop']=None
                if generation==current['generation']:
                    if status=='error':caption.set(value)
                    elif isinstance(value,dict):
                        display(value)
                        if value.get('loaded'):start.set('0');end.set(str(value['count']))
                    else:caption.set(value)
            except Empty:pass
            self.after(80,receive)
        def load():
            name=source.get().strip()
            if not name or current['busy']:return
            invalidate()
            session=CutSession(name,self.state_dir)
            current['session']=session;self.cut_session=session
            def work(ctx):
                value=session.load(ctx);value['loaded']=True;return value
            if not enqueue('Indexare Video Cut',work):invalidate()
        def selected():
            session=current['session']
            if session is None or not current['count'] or session.source!=Path(source.get().strip()).absolute():
                raise ValueError('Încarcă indexul fișierului sursă')
            return session
        def seek(step=None):
            if current['busy']:return
            try:
                session=selected();count=current['count']
                n=int(position.get()) if step is None else min(count-1,max(0,current['frame']+step))
                if not 0<=n<count:raise ValueError('Cadru în afara clipului')
                enqueue('Previzualizare cadru',lambda ctx:session.seek(n,ctx))
            except ValueError as e:caption.set(str(e))
        def start_play():
            if current['busy']:return
            try:
                session=selected()
                if not current['exact']:raise ValueError('Alege întâi un cadru exact')
                n=current['frame'];generation=current['generation'];stop=Event()
                try:live_frames.get_nowait()
                except Empty:pass
                def emit(t,data):
                    if token==self.sort_token:latest(live_frames,(generation,t,data))
                if enqueue('Video Cut · redare',lambda ctx:session.play(n,ctx,stop,emit)):
                    current.update(playing=True,stop=stop,exact=False)
                    caption.set('Redare silențioasă · marcaje disponibile după pauză')
            except ValueError as e:caption.set(str(e))
        def start_audio(selected_interval=False):
            if current['busy']:return
            try:
                session=selected()
                if not current['exact']:raise ValueError('Alege întâi un cadru exact')
                n=current['frame'];track=int(audio_track.get())-1;stop=Event()
                interval=None
                if selected_interval:
                    a,b=int(start.get()),int(end.get())
                    if not 0<=a<b<=current['count']:raise ValueError('Interval cadre invalid')
                    interval=(a,b)
                if track<0:raise ValueError('Pista audio se numerotează de la 1')
                if enqueue('Video Cut · audio/video',lambda ctx:session.audio_preview(n,ctx,stop,interval=interval,track=track)):
                    current.update(playing=False,stop=stop,exact=False)
                    caption.set('Redare audio/video în fereastra FFplay; poziția de tăiere rămâne fixă.')
            except ValueError as e:caption.set(str(e))
        def pause():
            if current['stop'] is not None:current['stop'].set()
        playback_controls=ttk.Frame(left);playback_controls.pack(fill='x',pady=2)
        ttk.Button(playback_controls,text='Redă ▶',command=start_play).pack(side='left',expand=True,fill='x')
        ttk.Button(playback_controls,text='Pauză / cadru exact',command=pause).pack(side='left',expand=True,fill='x')
        audio_controls=ttk.Frame(left);audio_controls.pack(fill='x',pady=2)
        ttk.Label(audio_controls,text='Pista audio:').pack(side='left')
        ttk.Entry(audio_controls,textvariable=audio_track,width=3).pack(side='left')
        ttk.Button(audio_controls,text='Redă A/V',command=start_audio).pack(side='left',expand=True,fill='x')
        ttk.Button(audio_controls,text='Ascultă interval',command=lambda:start_audio(True)).pack(side='left',expand=True,fill='x')
        def mark(var,offset=0):
            if current['busy']:return
            if not current['exact']:caption.set('Selectează un cadru exact înainte de marcare.');return
            try:selected();var.set(str(current['frame']+offset))
            except ValueError as e:caption.set(str(e))
        def line(label,var):
            row=ttk.Frame(controls);row.pack(fill='x',pady=1)
            ttk.Label(row,text=label).pack(side='left')
            ttk.Entry(row,textvariable=var,width=9).pack(side='right')
        ttk.Button(controls,text='Încarcă / indexează',command=load).pack(fill='x')
        nav=ttk.Frame(controls);nav.pack(fill='x')
        ttk.Button(nav,text='◀',width=3,command=lambda:seek(-1)).pack(side='left')
        ttk.Entry(nav,textvariable=position,width=9).pack(side='left',fill='x',expand=True)
        ttk.Button(nav,text='Mergi',command=seek,width=5).pack(side='left')
        ttk.Button(nav,text='▶',width=3,command=lambda:seek(1)).pack(side='left')
        line('Primul cadru',start);line('Limită exclusivă',end)
        marks=ttk.Frame(controls);marks.pack(fill='x')
        ttk.Button(marks,text='Marchează start',command=lambda:mark(start)).pack(side='left',expand=True,fill='x')
        ttk.Button(marks,text='Marchează final',command=lambda:mark(end,1)).pack(side='left',expand=True,fill='x')
        ttk.Combobox(controls,textvariable=mode,state='readonly',values=('Păstrează intervalul','Elimină intervalul')).pack(fill='x',pady=2)
        def manual():
            if current['busy']:return
            if not current['exact']:caption.set('Selectează un cadru exact înainte de export.');return
            try:
                session=selected();a,b=int(start.get()),int(end.get());m='keep' if mode.get().startswith('Păstrează') else 'remove'
                if not 0<=a<b<=current['count'] or (m=='remove' and a==0 and b==current['count']):
                    raise ValueError('Interval cadre invalid')
                directory=dest.get().strip()
                if not directory:raise ValueError('Alege destinația')
                enqueue('Video Cut',lambda ctx:session.export(directory,a,b,ctx,m))
            except ValueError as e:caption.set(str(e))
        ttk.Button(controls,text='Taie intervalul',command=manual).pack(fill='x')
        ttk.Separator(controls).pack(fill='x',pady=3)
        ttk.Label(controls,text='Tăiere automată (fișier/folder)').pack(anchor='w')
        line('Elimină început (s)',head);line('Elimină sfârșit (s)',tail)
        def automatic():
            try:
                a,b=float(head.get()),float(tail.get());name=source.get().strip();directory=dest.get().strip()
                if not name or not directory:raise ValueError('Alege sursa și destinația')
                enqueue('Tăiere automată',lambda ctx:auto_trim(name,directory,a,b,ctx,self.state_dir))
            except ValueError as e:caption.set(str(e))
        ttk.Button(controls,text='Taie automat',command=automatic).pack(fill='x')
        ttk.Label(controls,text='Cadre de la 0; finalul este exclus.\nRedare silențioasă: pauză pentru cadru exact. A/V: fereastră FFplay, interval orientativ, poziție fixă.\nMP4 recodat. Tăierea automată mută defectele structurale confirmate în Corupte cu Undo.',wraplength=240).pack(anchor='w',pady=2)
        def invalidate(*_):
            pause()
            session=current['session']
            if session is not None:session.retire()
            if self.cut_session is session:self.cut_session=None
            current.update(session=None,count=0,frame=0,image=None,generation=current['generation']+1,
                           exact=False,playing=False,stop=None)
            position.set('0');start.set('0');end.set('1')
            img.configure(image='',text='Încarcă indexul nou');caption.set('Indexul anterior a fost închis.')
        source.trace_add('write',invalidate)
        self.after(80,receive)

    def intro_screen(self):
        self.clear()
        ttk.Button(self.body,text='← Video Cut',command=self.cut_screen).pack(anchor='w')
        ttk.Label(self.body,text='Detectare și tăiere intro',style='Title.TLabel').pack(anchor='w')
        root=tk.StringVar();ref=tk.StringVar();dest=tk.StringVar(value=str(Path.home()/'Desktop'/'Media Toolkit Results'))
        self.path_field('Folder sursă',root,True)
        self.path_field('Model opțional (clip sau fragment din clip)',ref)
        self.path_field('Destinație rezultate',dest,True)
        row=ttk.Frame(self.body);row.pack(fill='x',pady=4)
        window=tk.StringVar(value='30');start=tk.StringVar(value='0');end=tk.StringVar()
        for label,var in (('Analizează primele s',window),('Model început s',start),('Model sfârșit s',end)):
            ttk.Label(row,text=label).pack(side='left',padx=(4,0));ttk.Entry(row,textvariable=var,width=7).pack(side='left')
        ttk.Label(self.body,text='Fără model: caută o secvență comună la începutul clipurilor. Cu model: compară fragmentul ales. Scanarea nu modifică nimic. Verifică raportul înainte de aplicare; propunerile ambigue nu se taie.',wraplength=630).pack(anchor='w',pady=6)
        def scan():
            try:
                source=root.get().strip();reference=ref.get().strip();limit=float(window.get());a=float(start.get());b=float(end.get()) if end.get().strip() else None
                if not source:raise ValueError('Alege folderul sursă')
                self.submit('Analiză intro',lambda ctx:scan_intros(source,self.state_dir,ctx,limit,reference or None,a,b))
            except ValueError as e:messagebox.showerror('Intro',str(e))
        actions=ttk.Frame(self.body);actions.pack(fill='x')
        ttk.Button(actions,text='Analizează / generează raport',command=scan).pack(side='left')
        def open_reports():
            try:
                if os.name=='nt':os.startfile(str(self.state_dir))
                else:messagebox.showinfo('Rapoarte',str(self.state_dir))
            except OSError as e:messagebox.showerror('Rapoarte',str(e))
        ttk.Button(actions,text='Deschide folder rapoarte',command=open_reports).pack(side='left',padx=4)
        def apply():
            directory=dest.get().strip()
            if not directory:messagebox.showwarning('Intro','Alege destinația');return
            plan=filedialog.askopenfilename(parent=self,initialdir=self.state_dir,title='Alege plan intro verificat',filetypes=[('Plan intro','intro-plan-*.sqlite3')])
            if not plan:return
            if not messagebox.askyesno('Aplică propuneri','Ai verificat fișierul CSV? Aplic numai propunerile neambigue din plan. Se creează rezultate MP4 recodate; originalele rămân intacte.'):
                return
            self.submit('Aplicare intro',lambda ctx:apply_intro_plan(plan,self.state_dir,directory,ctx))
        ttk.Button(self.body,text='Aplică plan aprobat…',command=apply).pack(anchor='w',pady=4)
        ttk.Label(self.body,text='Eșantionare 2 cadre/secundă, limită 3–60 s. Limita comună este conservatoare, poate lăsa o fracțiune de intro; modelul trebuie confirmat manual. Nu detectează toate intro-urile.',wraplength=630).pack(anchor='w')

    def enhance_screen(self):
        self.clear();token=self.sort_token
        ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        ttk.Label(self.body,text='Video Enhance',style='Title.TLabel').pack(anchor='w')
        source=tk.StringVar();dest=tk.StringVar(value=str(Path.home()/'Desktop'/'Media Toolkit Results'))
        self.path_field('Fișier sursă',source);self.path_field('Destinație',dest,True)
        split=ttk.Frame(self.body);split.pack(fill='both',expand=True)
        sidebar=tk.Canvas(split,width=280,height=200,highlightthickness=0);sidebar.pack(side='left',fill='y')
        scroll=ttk.Scrollbar(split,orient='vertical',command=sidebar.yview);scroll.pack(side='left',fill='y')
        sidebar.configure(yscrollcommand=scroll.set)
        controls=ttk.Frame(sidebar,padding=3);item=sidebar.create_window(0,0,window=controls,anchor='nw')
        controls.bind('<Configure>',lambda e:sidebar.configure(scrollregion=sidebar.bbox('all')))
        sidebar.bind('<Configure>',lambda e:sidebar.itemconfigure(item,width=e.width))
        right=ttk.Frame(split);right.pack(side='right',fill='both',expand=True)
        pics=ttk.Frame(right);pics.pack(fill='both',expand=True)
        before_label=ttk.Label(pics,text='Înainte');before_label.pack(side='left',fill='both',expand=True)
        after_label=ttk.Label(pics,text='După');after_label.pack(side='right',fill='both',expand=True)
        status=tk.StringVar(value='Preview comparativ, maximum 5 secunde')
        ttk.Label(right,textvariable=status,wraplength=430).pack(fill='x')
        opts={}
        for key,label,default,levels in (
            ('denoise','Reducere zgomot','0',True),('deblock','Artefacte compresie','0',True),('sharpen','Claritate','1',True),
            ('brightness','Luminozitate','0',False),('contrast','Contrast','1',False),('saturation','Saturație','1',False),
            ('gamma','Gamma','1',False),('height','Înălțime țintă px','',False),('fps','FPS țintă','',False),
            ('start','Poziție preview s','0',False)):
            var=tk.StringVar(value=default);opts[key]=var;row=ttk.Frame(controls);row.pack(fill='x',pady=1)
            ttk.Label(row,text=label).pack(side='left')
            if levels:ttk.Combobox(row,textvariable=var,values=('0','1','2','3'),state='readonly',width=6).pack(side='right')
            else:ttk.Entry(row,textvariable=var,width=9).pack(side='right')
        stabilization=tk.BooleanVar(value=False);motion=tk.BooleanVar(value=False)
        ttk.Checkbutton(controls,text='Stabilizare CPU',variable=stabilization).pack(anchor='w')
        ttk.Checkbutton(controls,text='Interpolare mișcare (grea, ≤720p)',variable=motion).pack(anchor='w')
        ttk.Label(controls,text='AI/GPU: nevalidate pe hardware; CPU disponibil. FPS fără interpolare repetă cadre. La export, defectele structurale confirmate merg în Corupte cu Undo.',wraplength=250).pack(anchor='w',pady=2)
        replies=Queue(maxsize=1);current={'busy':False,'images':None,'comparison':None,'revision':0}
        def refresh():
            if token!=self.sort_token:return
            try:
                revision,ok,value=replies.get_nowait();current['busy']=False
                if revision!=current['revision']:status.set('Selecție schimbată. Rezultatul anterior rămâne în destinația inițială dacă a fost creat.')
                elif not ok:status.set(str(value))
                elif value.comparison:
                    # Keep just two bounded Tk stills. Motion comparison is
                    # the exported 640x180 before/after video.
                    before=tk.PhotoImage(data=value.before,format='PPM',master=self)
                    after=tk.PhotoImage(data=value.after,format='PPM',master=self)
                    if self.winfo_width()<1000:before=before.subsample(2);after=after.subsample(2)
                    current['images']=(before,after);current['comparison']=(value.comparison,value.comparison_identity)
                    before_label.configure(image=before,text='Înainte',compound='top')
                    after_label.configure(image=after,text='După',compound='top')
                    status.set(f'Preview {value.elapsed:.1f}s; estimare clip complet {value.estimate:.0f}s (aproximativ). {value.comparison.name}')
                else:status.set(f'Rezultat {value.output}; {value.elapsed:.1f}s')
            except Empty:pass
            self.after(100,refresh)
        def run(preview):
            if current['busy']:return
            try:
                src=source.get().strip();out=dest.get().strip()
                if not src or not out:raise ValueError('Alege sursa și destinația')
                def num(key,typ=float):return typ(opts[key].get()) if opts[key].get().strip() else None
                settings=EnhanceOptions(num('denoise',int),num('deblock',int),num('sharpen',int),num('brightness'),num('contrast'),num('saturation'),num('gamma'),stabilization.get(),num('height',int),num('fps'),motion.get())
                start=num('start') or 0
                revision=current['revision']
                current['busy']=True;status.set('În procesare…')
                def action(ctx):
                    try:
                        result=enhance_video(src,out,settings,ctx,preview=preview,start=start if preview else 0,state=self.state_dir)
                        latest(replies,(revision,True,result));return str(result.output)
                    except Exception as e:latest(replies,(revision,False,str(e)));raise
                if not self.submit('Video Enhance',action):current['busy']=False
            except (ValueError,TypeError) as e:status.set(str(e))
        buttons=ttk.Frame(right);buttons.pack(fill='x')
        ttk.Button(buttons,text='Preview',command=lambda:run(True)).pack(side='left')
        ttk.Button(buttons,text='Procesează clip complet',command=lambda:run(False)).pack(side='left')
        def invalidate_preview(*_):
            current['revision']+=1
            if self.play_stop is not None:self.play_stop.set()
            current['comparison']=None
            current['images']=None
            before_label.configure(image='')
            after_label.configure(image='')
            status.set('Generează un preview pentru selecția curentă.')
        for var in (source,dest,*opts.values(),stabilization,motion):
            var.trace_add('write',invalidate_preview)

        def open_preview():
            if current['busy'] or not current['comparison']:return
            path,expected=current['comparison']
            if self.play_stop is not None:self.play_stop.set()
            stop=Event()
            self.play_stop=stop
            def play(ctx):
                play_audio_video(path,list(expected),0,ctx,stop,duration=5)
                return 'Comparație locală încheiată'
            self.submit('Comparație înainte / după',play)
        ttk.Button(right,text='Redă comparația local cu FFplay',command=open_preview).pack(anchor='w')
        self.after(100,refresh)

    def transform_screen(self,name):
        self.clear();ttk.Button(self.body,text='← Meniu',command=self.home).pack(anchor='w')
        scroll=ttk.Scrollbar(self.body,orient='vertical')
        scroll.pack(side='right',fill='y')
        canvas=tk.Canvas(self.body,highlightthickness=0,yscrollcommand=scroll.set)
        canvas.pack(fill='both',expand=True)
        scroll.configure(command=canvas.yview)
        form=ttk.Frame(canvas)
        item=canvas.create_window(0,0,window=form,anchor='nw')
        form.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(item,width=e.width))
        ttk.Label(form,text=name,style='Title.TLabel').pack(anchor='w')
        source=tk.StringVar(); dest=tk.StringVar(value=str(Path.home()/'Desktop'/'Media Toolkit Results'))
        self.path_field('Sursă',source,parent=form,allow_folder=name in ('Video Converter','Frame Extractor','Thumbnail Fixer','Video Repair'))
        if name!='Thumbnail Fixer':self.path_field('Destinație',dest,True,parent=form)
        fields={};upscale=tk.BooleanVar(value=False);allow_estimate=tk.BooleanVar(value=False);recover_frames=tk.BooleanVar(value=True)
        compact=ttk.Frame(form) if name=='Video Converter' else None
        if compact:compact.pack(fill='x')
        def option(key,label,values=None,default=''):
            var=tk.StringVar(value=default);fields[key]=var
            row=ttk.Frame(compact if compact else form)
            if compact:
                i=len(fields)-1;row.grid(row=i//2,column=i%2,sticky='ew',padx=3,pady=2)
                compact.columnconfigure(i%2,weight=1)
            else:row.pack(fill='x',pady=3)
            ttk.Label(row,text=label,width=19 if compact else 25).pack(side='left')
            if values:widget=ttk.Combobox(row,textvariable=var,values=values,state='readonly',width=14 if compact else 20)
            else:widget=ttk.Entry(row,textvariable=var,width=14 if compact else 20)
            widget.pack(side='left',fill='x',expand=True)
            return widget
        if name=='Video Converter':
            ttk.Button(form,text='Coada de conversii salvată',command=self.conversion_queue_screen).pack(anchor='w')
            fmt=option('format','Format',tuple(FORMATS),'mp4')
            option('quality','Calitate',QUALITY,'Maximă')
            video=option('video','Codec video',('Auto','Copy',*FORMATS['mp4'][0]),'Auto')
            audio=option('audio','Codec audio',('Auto','Copy','Fără audio',*FORMATS['mp4'][1]),'Auto')
            option('scale','Înălțime (px)');option('fps','FPS opțional')
            option('size','Țintă MiB (aprox.)')
            option('subtitles','Subtitrări',('Omite','Copiere strictă'),'Omite')
            def refresh_codecs(*_):
                v,a,_,_=FORMATS[fields['format'].get()]
                vv=('Auto','Copy',*v);aa=('Auto','Copy','Fără audio',*a)
                video.configure(values=vv);audio.configure(values=aa)
                if fields['video'].get() not in vv:fields['video'].set('Auto')
                if fields['audio'].get() not in aa:fields['audio'].set('Auto')
            fields['format'].trace_add('write',refresh_codecs)
            ttk.Checkbutton(form,text='Permite upscale numai dacă ai ales înălțimea',variable=upscale).pack(anchor='w')
        elif name=='Frame Extractor':
            option('format','Format cadre',('png','jpg','webp'),'png');option('interval','Interval secunde (gol=toate)');option('start','Început opțional');option('end','Sfârșit opțional')
            option('recovery','Decodare',('Strictă','Recuperare tolerantă'),'Strictă')
            ttk.Checkbutton(form,text='Permite depășirea estimării, păstrează rezerva de disc',variable=allow_estimate).pack(anchor='w')
        elif name=='Thumbnail Fixer':
            from .mp4_shell import configure_all
            ttk.Label(form,text='Miniaturi direct în Explorer. Dacă reîmprospătarea nu ajunge, încerc refacerea containerului fără recodarea fluxurilor. Pentru MP4 și M4V încerc și copertă internă.',wraplength=680).pack(anchor='w')
            def setup_video(undo=False):
                self.submit('Explorer video',lambda ctx:configure_all(ctx,undo))
            ttk.Label(form,text='Verifică 25 de extensii video. Completează numai asocierile lipsă și reîncearcă extragerea miniaturilor lipsă. Playerul implicit rămâne același.',wraplength=680).pack(anchor='w',pady=6)
            ttk.Button(form,text='Activează miniaturi F4V, MXF, RM și RMVB',style='Primary.TButton',
                       command=lambda:self.submit('Explorer video',lambda ctx:configure_all(ctx,special_only=True))).pack(anchor='w',pady=6)
            ttk.Label(form,text='Pentru aceste patru extensii, MediaToolkit folosește un furnizor Explorer cu FFmpeg. Păstrează aplicația în acest folder cât timp asocierea este activă.',wraplength=680).pack(anchor='w',pady=5)
            buttons=ttk.Frame(form)
            buttons.pack(anchor='w')
            ttk.Button(buttons,text='Verifică și repară toate asocierile video',command=setup_video).pack(side='left')
            ttk.Button(buttons,text='Retrage toate asocierile MediaToolkit',command=lambda:setup_video(True)).pack(side='left',padx=8)
        elif name=='Video Repair':
            reference=tk.StringVar();self.path_field('Clip de referință Untrunc · model sau folder (aceeași cameră/setări)',reference,allow_folder=True,parent=form)
            ttk.Checkbutton(form,text='Extrage cadre recuperabile dacă nu se obține video',variable=recover_frames).pack(anchor='w')
        limitations={'Video Converter':'Auto păstrează fluxurile compatibile; Copy nu recodează. Rezultatul este decodat integral pentru verificare înainte de mutarea originalului. Video principal și audio. Copierea strictă oprește fișierul dacă subtitrările sunt incompatibile. Alte fluxuri auxiliare rămân în original, ținta MiB este aproximativă.', 'Frame Extractor':'Extragere incrementală, rezoluție originală, estimare aproximativă și rezervă disc 128 MiB. Mod tolerant pentru corupte; rapoarte CSV/JSON, defectele structurale confirmate merg în Corupte cu Undo.', 'Thumbnail Fixer':'Pornește verifică automat asocierile, apoi solicită reafișarea miniaturilor pentru sursa aleasă. Înlocuiesc doar după verificarea integrală a fluxurilor și a miniaturii. La eșecul verificării finale restaurez originalul. Rezultatele sunt salvate într-un raport CSV.', 'Video Repair':'Diagnostic strict, remux/recodare tolerantă, apoi Untrunc dacă este inclus în pachet sau instalat local și există un clip de referință compatibil. Audio/cadre recuperabile. Originalele corupte confirmate sunt mutate recuperabil în Corupte; niciun rezultat nu garantează recuperarea integrală.'}
        ttk.Label(form,text=limitations.get(name,''),wraplength=620).pack(anchor='w',pady=8)
        def begin():
            a,b=source.get().strip(),dest.get().strip();opts={k:v.get().strip() for k,v in fields.items()}
            if not a or not b:messagebox.showwarning('Media Toolkit','Alege sursa și destinația.');return
            src,out=Path(a),Path(b)
            try:
                def num(key,typ=float):return typ(opts[key]) if opts.get(key) else None
                if name=='Video Converter':
                    if not messagebox.askyesno('Conversie','După conversie, originalul se mută în destinație. Fișierele goale sau cu defect structural confirmat pot ajunge în Corupte. Continui?'):return
                    settings=Options(num('scale',int),num('fps'),opts['video'],opts['audio'],opts['quality'],num('size'),upscale.get(),opts['subtitles']=='Copiere strictă')
                    profile=self.profile.get()
                    with ConversionQueue(self.state_dir) as queue:
                        job_id=queue.create(src,out,opts['format'],settings,profile)
                    self.schedule_conversion(job_id,profile)
                    return
                elif name=='Frame Extractor':
                    interval,start,end=num('interval'),num('start'),num('end');recover=opts['recovery']=='Recuperare tolerantă';allow=allow_estimate.get()
                    action=lambda ctx:frames(src,out,opts['format'],interval,ctx,start,end,recovery=recover,allow_estimate=allow,state=self.state_dir)
                elif name=='Thumbnail Fixer':
                    action=lambda ctx:fix_thumbnails(src,out,self.state_dir,ctx)
                elif name=='Video Repair':
                    fallback=recover_frames.get();model=reference.get().strip()
                    action=lambda ctx:repair(src,out,self.state_dir,ctx,fallback,model or None)
                self.submit(name,action)
            except (ValueError,TypeError,OSError,RuntimeError,sqlite3.Error) as e:messagebox.showerror('Media Toolkit',str(e))
        ttk.Button(form,text='Pornește',command=begin).pack(anchor='w',pady=8)

    def schedule_conversion(self,job_id,profile):
        with self.conversion_lock:
            if job_id in self.conversion_jobs:return False
            pause=Event();self.conversion_jobs[job_id]=pause
        def action(ctx):
            try:
                with ConversionQueue(self.state_dir) as queue:return queue.run(job_id,ctx,pause)
            finally:
                with self.conversion_lock:self.conversion_jobs.pop(job_id,None)
        try:
            if self.blocked():raise RuntimeError('Analiză activă')
            self.worker=self.main_worker
            self.main_worker.submit(f'Video Converter #{job_id}',action,profile);return True
        except RuntimeError as e:
            with self.conversion_lock:self.conversion_jobs.pop(job_id,None)
            messagebox.showwarning('Coada salvată',f'Lucrarea #{job_id} este salvată. Pornește-o din coadă: {e}')
            return False

    def conversion_queue_screen(self):
        self.clear()
        ttk.Button(self.body,text='← Video Converter',command=lambda:self.transform_screen('Video Converter')).pack(anchor='w')
        ttk.Label(self.body,text='Coada de conversii salvată',style='Title.TLabel').pack(anchor='w')
        ttk.Label(self.body,text='O singură conversie activă. Pauză la limita de fișier; Anulează din bara de progres oprește imediat. După repornire selectează lucrarea și Reia; publicările neclare nu se repetă.',wraplength=620).pack(anchor='w')
        holder=ttk.Frame(self.body);holder.pack(fill='both',expand=True,pady=4)
        tree=ttk.Treeview(holder,columns=('source','format','state'),show='headings',selectmode='browse',height=6)
        for key,title,width in (('source','ID · sursă',340),('format','Format',55),('state','Stare',155)):
            tree.heading(key,text=title);tree.column(key,width=width,stretch=key=='source')
        bar=ttk.Scrollbar(holder,orient='vertical',command=tree.yview)
        tree.configure(yscrollcommand=bar.set);bar.pack(side='right',fill='y');tree.pack(side='left',fill='both',expand=True)
        detail=tk.StringVar();ttk.Label(self.body,textvariable=detail,wraplength=620).pack(anchor='w')
        page={'before':None,'rows':{}}
        def refresh(older=False):
            try:
                before=min(page['rows']) if older and page['rows'] else None
                with ConversionQueue(self.state_dir) as queue:rows=queue.recent(before)
                if older and not rows:return
                page['before']=before;page['rows']={r['id']:r for r in rows}
                for child in tree.get_children():tree.delete(child)
                for r in rows:
                    tree.insert('', 'end',iid=str(r['id']),values=(f"#{r['id']} · {r['source']}",r['ext'],r['status']))
                detail.set('Selectează o lucrare; actualizează lista pentru ultima stare.')
            except Exception as e:detail.set(str(e))
        def selected():
            sel=tree.selection();return page['rows'].get(int(sel[0])) if sel else None
        def selection(_):
            row=selected()
            if row:detail.set(f"{row['profile']} · {row['detail']} · {row['report'] or ''}")
        tree.bind('<<TreeviewSelect>>',selection)
        def resume():
            row=selected()
            if not row:return
            if row['status'] in ('completed','completed-with-issues','cancelled'):
                detail.set('Lucrare închisă; consultă raportul.');return
            if self.schedule_conversion(row['id'],row['profile']):detail.set(f"Lucrare #{row['id']} programată.")
            else:detail.set('Lucrare deja programată sau coadă plină.')
        def pause():
            row=selected()
            if not row:return
            with self.conversion_lock:event=self.conversion_jobs.get(row['id'])
            if event:event.set();detail.set('Pauză cerută; fișierul activ se finalizează în siguranță.')
            else:detail.set('Lucrarea nu este programată în această instanță.')
        def cancel():
            row=selected()
            if not row:return
            try:
                with ConversionQueue(self.state_dir) as queue:ok=queue.cancel_waiting(row['id'])
                detail.set('Lucrare anulată.' if ok else 'Lucrarea activă se oprește cu Anulează din bara de progres.')
            except Exception as e:detail.set(str(e))
        def report():
            row=selected()
            if not row:return
            job_id=row['id']
            def work(ctx):
                with ConversionQueue(self.state_dir) as queue:return 'Raport: '+queue.export_report(job_id,ctx)
            self.submit('Export raport conversie',work)
        buttons=ttk.Frame(self.body);buttons.pack(fill='x')
        for label,command in (('Actualizează',refresh),('Mai vechi',lambda:refresh(True)),('Reia',resume),
            ('Pauză',pause),('Anulează în așteptare',cancel),('Raport CSV',report)):
            ttk.Button(buttons,text=label,command=command).pack(side='left')
        refresh()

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

    def select_worker(self,w):
        self.worker=w
        if w.requested:self.profile.set(w.requested)

    def toggle_pause(self):
        w=self.worker
        if w.snapshot().state=='running':
            if w.paused.is_set():w.paused.clear()
            else:w.paused.set()

    def scan_job(self,name,src,action):
        root=Path(src).resolve()
        main=self.main_worker.snapshot()
        if (main.pending or main.state in ('running','cancelling')) and main.title not in ('Diagnostic PC','Test sarcină PC'):
            return messagebox.showwarning(name,'Așteaptă finalizarea operației principale.')
        for key,(other,w,btn) in self.scans.items():
            status=w.snapshot()
            if status.pending or status.state in ('running','cancelling'):
                if key==name or root.is_relative_to(other) or other.is_relative_to(root):
                    return messagebox.showwarning(name,'Modul ocupat sau foldere suprapuse.')
        if name in self.scans:
            _,w,btn=self.scans[name]
        else:
            w=Worker(self.results)
            btn=ttk.Button(self.tabs,text=name,command=lambda:self.select_worker(w))
            btn.pack(side='left')
        self.scans[name]=(root,w,btn)
        def run(ctx):
            ctx.collect_possible=True
            return action(ctx)
        w.submit(name,run,self.profile.get())
        self.worker=w

    def blocked(self):
        return any(w.snapshot().pending or w.snapshot().state in ('running','cancelling')
                   for _,w,_ in self.scans.values())

    def submit(self,name,action):
        if self.blocked() and name not in ('Diagnostic PC','Test sarcină PC'):
            messagebox.showinfo(name,'Analiză activă. Poți analiza în paralel fotografii și video din foldere separate.')
            return False
        try:
            self.worker=self.main_worker
            self.main_worker.submit(name,action,self.profile.get())
            return True
        except RuntimeError as e: messagebox.showerror('Media Toolkit',str(e));return False

    def undo(self):
        if self.sort_undo is not None:
            self.sort_undo();return
        def action(ctx):
            from .reclassify import undo_latest
            return undo_latest(self.state_dir,ctx)
        self.submit('Undo',action)

    def history(self):
        window=tk.Toplevel(self)
        window.title('Istoric Undo și recuperare')
        window.geometry('800x500')
        bar=ttk.Frame(window,padding=6)
        bar.pack(fill='x')
        pending=tk.BooleanVar(master=window)
        pages=[None]
        rows={}
        tree=ttk.Treeview(window,columns=('id','time','state','kind','name'),show='headings',selectmode='browse')
        for col,label,width in zip(tree['columns'],('ID','Data UTC','Stare','Operație','Fișier'),(50,150,95,160,230)):
            tree.heading(col,text=label)
            tree.column(col,width=width)
        details=tk.Text(window,height=6,wrap='word',state='disabled')
        details.pack(side='bottom',fill='x')
        scroll=ttk.Scrollbar(window,command=tree.yview)
        scroll.pack(side='right',fill='y')
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(fill='both',expand=True)

        def show(message):
            details.configure(state='normal')
            details.delete('1.0','end')
            details.insert('end',message)
            details.configure(state='disabled')

        def select(event):
            row=rows.get(tree.focus())
            if row:
                show(f'Sursă  {row[4]}\nDestinație  {row[5]}\n{row[6] or ""}')

        def load(direction=0):
            if direction==0:pages[:]=[None]
            elif direction<0 and len(pages)>1:pages.pop()
            elif direction>0 and rows:pages.append(min(row[0] for row in rows.values()))
            rows.clear()
            tree.delete(*tree.get_children())
            older.configure(state='disabled')
            newer.configure(state='normal' if len(pages)>1 else 'disabled')
            try:
                data=history_page(self.state_dir/'journal.sqlite3',pages[-1],pending.get())
            except (OSError,ValueError,sqlite3.Error) as e:
                show(f'Jurnal indisponibil. Reîncearcă actualizarea. {e}')
                return
            for row in data[:50]:
                key=tree.insert('','end',values=(*row[:4],Path(row[4]).name))
                rows[key]=row
            if len(data)>50:older.configure(state='normal')
            show('Selectează o operație pentru detalii. Verificarea reconciliază jurnalul fără mutări. Actualizează lista după terminare.' if data else 'Nicio operație în această selecție.')

        tree.bind('<<TreeviewSelect>>',select)
        ttk.Checkbutton(bar,text='Doar neconfirmate',variable=pending,command=load).pack(side='left')
        ttk.Button(bar,text='Verifică jurnalul',command=self.reconcile).pack(side='left')
        ttk.Button(bar,text='Actualizează',command=load).pack(side='left')
        older=ttk.Button(bar,text='Mai vechi',command=lambda:load(1))
        older.pack(side='right')
        newer=ttk.Button(bar,text='Mai noi',command=lambda:load(-1))
        newer.pack(side='right')
        load()

    def reconcile(self):
        def action(ctx):
            with Journal(self.state_dir/'journal.sqlite3') as journal:
                counts=journal.reconcile(ctx)
            return (f"Jurnal verificat (fără mutări): confirmate {counts['confirmed']}; "
                    f"nepornite {counts['aborted']}; Undo confirmat {counts['undone']}; "
                    f"verificare manuală {counts['uncertain']}")
        self.submit('Verificare jurnal',action)

    def show_result(self):
        if self.closing or self.result_window is not None:return
        try:result=self.results.get_nowait()
        except Empty:return
        # Internal repaint and preview requests can run many times during one action.
        if result.state=='completed' and result.title in (
                'Previzualizare cadru','Duplicate · pagină','Duplicate · preview pereche','Media Sorter · cadru'):
            return
        p=PALETTE
        detail=str(result.message)
        title,color={
            'completed':('Operațiune finalizată','#47DFB0'),
            'failed':('Operațiune eșuată','#FF8989'),
            'cancelled':('Operațiune anulată','#FFC569'),
        }[result.state]
        if result.state=='completed':
            if 'în pauză' in detail.lower() or ': paused;' in detail:title,color='Operațiune în pauză','#FFC569'
            elif detail.startswith('Lucrare anulată'):title,color='Operațiune anulată','#FFC569'
            elif any(x in detail for x in ('completed-with-issues','Neconfirmate','Acces refuzat','Fără miniatură','Erori:')):
                title,color='Finalizată cu avertismente','#FFC569'
        win=tk.Toplevel(self)
        self.result_window=win
        win.withdraw()
        win.title('Media Toolkit · '+title)
        win.transient(self)
        win.configure(bg=p['surface'])
        win.columnconfigure(0,weight=1)
        win.rowconfigure(3,weight=1)
        def label(text,size,fg,row,pady):
            tk.Label(win,text=text,font=('Segoe UI',size,'bold'),fg=fg,bg=p['surface'],
                     anchor='w').grid(row=row,column=0,sticky='ew',padx=22,pady=pady)
        label(title,17,color,0,(18,3))
        label(result.title,12,p['text'],1,0)
        minutes,seconds=divmod(int(result.elapsed),60)
        duration=f'Durată {minutes//60:02}:{minutes%60:02}:{seconds:02}'
        if result.total:duration+=f'    ·    Ultima etapă {result.done}/{result.total}'
        label(duration,10,p['muted'],2,(4,14))
        body=ttk.Frame(win)
        body.grid(row=3,column=0,padx=22,sticky='nsew')
        info=tk.Text(body,width=62,height=7,font=('Segoe UI',10),wrap='word',padx=12,pady=10,
                     bg=p['field'],fg=p['text'],relief='flat',highlightthickness=0)
        scroll=ttk.Scrollbar(body,command=info.yview)
        scroll.pack(side='right',fill='y')
        info.configure(yscrollcommand=scroll.set)
        info.insert('1.0',detail.replace(' · ','\n') if result.title=='Explorer video' else detail)
        info.configure(state='disabled')
        info.pack(fill='both',expand=True)
        def dismiss(event=None):
            if self.result_window is win:
                self.result_window=None
                win.destroy()
            return 'break'
        win.protocol('WM_DELETE_WINDOW',dismiss)
        win.bind('<Escape>',dismiss)
        win.bind('<Return>',dismiss)
        ttk.Button(win,text='OK',style='Primary.TButton',command=dismiss).grid(
            row=4,column=0,sticky='e',padx=22,pady=16)
        win.update_idletasks()
        x=self.winfo_rootx()+(self.winfo_width()-win.winfo_reqwidth())//2
        y=self.winfo_rooty()+(self.winfo_height()-win.winfo_reqheight())//2
        win.geometry(f'+{max(0,x)}+{max(0,y)}')
        win.deiconify()
        win.lift()

    def poll(self):
        s=self.worker.snapshot()
        from time import monotonic
        w=self.worker
        now=monotonic()
        active=s.state in ('running','cancelling')
        paused=w.paused.is_set()
        self.pause_btn.configure(text='Reia' if paused else 'Pauză',state='normal' if active else 'disabled')
        for name,(_,other,btn) in self.scans.items():
            r=other.snapshot()
            btn.configure(text=('● ' if other is w else '')+name+(' Ⅱ' if other.paused.is_set() else ' ▶' if r.state=='running' else ''))
        state={'running':'Pauză solicitată' if paused else 'Lucrează','cancelling':'Se anulează…','cancelled':'Anulat','completed':'Finalizat','failed':'Eroare','idle':'Pregătit'}[s.state]
        def clock(seconds):
            n=int(max(0,seconds))
            return f'{n//3600:02}:{n//60%60:02}:{n%60:02}'
        elapsed=now-w.started if active else s.elapsed
        rate=s.done/max(.1,now-w.phase_start)
        eta='…'
        count=str(s.done)
        if s.total:
            count+=f'/{s.total} · {min(100,100*s.done/s.total):.1f}%'
            if rate and not paused:
                eta=clock((s.total-s.done)/rate)
                if s.title=='Duplicate Video' and s.done<min(100,s.total):eta+=' (provizoriu)'
        timing=f' · {rate:.2f}/s · rămas etapă ≈ {eta}' if active and not paused else ''
        self.working.set(f'{s.title} · {state} · {count} · scurs {clock(elapsed)}{timing} · Coada {s.pending}')
        self.detail.set(s.message)
        self.progress.configure(maximum=max(s.total or 1,1),value=s.done if s.total else int(s.state=='completed'))
        for i,(line,label,bar) in enumerate(self.tracks):
            if active and i<len(s.file_rows):
                pct,title=s.file_rows[i]
                if not line.winfo_manager():line.pack(fill='x',before=self.progress,pady=1)
                label.configure(text=f'{pct}% · '+(title if len(title)<47 else title[:19]+'…'+title[-26:]))
                bar.configure(value=pct)
            else:line.pack_forget()
        if active and not s.file_rows and s.file_percent is None:
            if not self.file_row.winfo_manager():self.file_row.pack(fill='x',before=self.progress,pady=3)
            self.file_text.configure(text='Fișier · în lucru')
            if str(self.file_bar['mode'])!='indeterminate':
                self.file_bar.configure(mode='indeterminate')
                self.file_bar.start(180)
        elif not s.file_rows and s.file_percent is not None and (active or s.state=='completed'):
            self.file_bar.stop()
            self.file_bar.configure(mode='determinate')
            if not self.file_row.winfo_manager():self.file_row.pack(fill='x',before=self.progress,pady=3)
            self.file_text.configure(text=f'Fișier · etape {s.file_percent}%    /    Lot ↓')
            self.file_bar.configure(value=s.file_percent)
        else:
            self.file_bar.stop()
            self.file_bar.configure(mode='determinate')
            self.file_row.pack_forget()
        self.metrics.configure(text=self.meter.text)
        self.after(150,self.poll)
        self.show_result()

    def on_close(self):
        self.closing=True
        if self.play_stop is not None:self.play_stop.set()
        if self.prefetch_stop is not None:self.prefetch_stop.set()
        if self.sort_exact is not None:self.sort_exact.retire();self.sort_exact=None
        if self.cut_session is not None:self.cut_session.retire();self.cut_session=None
        self.meter.stop.set()
        workers=[self.main_worker]+[w for _,w,_ in self.scans.values()]
        for w in workers:w.close()
        def wait():
            if all(w.stopped for w in workers): self.destroy()
            else: self.after(100,wait)
        wait()


def main(): App().mainloop()
