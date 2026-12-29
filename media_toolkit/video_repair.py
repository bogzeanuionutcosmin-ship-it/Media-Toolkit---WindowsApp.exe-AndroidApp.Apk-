"""Free, serial recovery attempts; never claim missing content was restored."""
from dataclasses import dataclass
from pathlib import Path
import csv
import json
import os
import tempfile

from .catalog import Catalog
from .repair_models import Models, ISO, signature
from .files import direct_directory_identity
from contextlib import nullcontext
from .converter import direct_directory,disk_guard
from .engine import ffmpeg,run_tool,find_tool,MediaError
from .files import identity,available,publish_file
from .frame_extractor import extract
from .jobs import Cancelled
from .media_health import diagnose,verified_video,quarantine

TOLERANT=['-fflags','+discardcorrupt+genpts','-err_detect','ignore_err']


@dataclass
class Repair:
    source:Path
    status:str
    diagnosis:str
    output:Path|None
    audio:Path|None
    frames:Path|None
    original:Path
    detail:str


def audio_verify(path,ctx):
    raw=run_tool('ffprobe',['-v','error','-protocol_whitelist','file,pipe','-show_entries','stream=codec_type:format=duration','-of','json','-i',path],ctx,timeout=30)
    info=json.loads(raw)
    if not any(s.get('codec_type')=='audio' for s in info.get('streams',[])):raise MediaError('Niciun audio recuperat')
    try:
        if float(info['format']['duration'])<=0:raise ValueError
    except (ValueError,KeyError,TypeError):raise MediaError('Durată audio neconfirmată')
    ffmpeg(['-xerror','-err_detect','explode','-i',path,'-map','0:a','-f','null','-'],ctx)


def reference_repair(source,reference,folder,ctx,guard,source_meta):
    """Optional local Untrunc CLI adapter; both inputs are isolated copies."""
    source=Path(source);reference=Path(reference).absolute()
    if source.suffix.lower() not in ISO or reference.suffix.lower() not in ISO:
        raise ValueError('Modelul Untrunc este pentru containere ISO BMFF')
    direct_directory_identity(reference.parent)
    if source.samefile(reference):raise ValueError('Modelul trebuie să fie alt fișier')
    find_tool('untrunc') # No download, installation or internet call.
    ref_before=identity(reference);source_before=identity(source)
    model=verified_video(reference,ctx)
    if source_meta and (model['video']['codec_name']!=source_meta['video']['codec_name'] or
                         (model['width'],model['height'])!=(source_meta['width'],source_meta['height'])):
        raise ValueError('Modelul are codec/rezoluție diferită')
    copied_ref=folder/('reference'+reference.suffix.lower())
    copied_bad=folder/('damaged'+source.suffix.lower())
    for original,target,before in ((reference,copied_ref,ref_before),(source,copied_bad,source_before)):
        with original.open('rb') as inp,target.open('xb') as out:
            while block:=inp.read(1024*1024):ctx.check();guard();out.write(block)
        if identity(original)!=before:raise MediaError('Fișier schimbat în timpul copierii')
    run_tool('untrunc',[copied_ref,copied_bad],ctx,guard=guard,timeout=36000,output_limit=8*1024*1024)
    # Different builds use damaged_fixed.mp4 or damaged.mp4_fixed.mp4.
    candidates=[p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and p.name.startswith('damaged') and '_fixed' in p.stem and p.suffix.lower() in ISO]
    if len(candidates)!=1:raise MediaError('Rezultat Untrunc absent sau ambiguu')
    meta=verified_video(candidates[0],ctx)
    if signature(meta)[:3]!=signature(model)[:3]:
        raise MediaError('Rezultat incompatibil cu modelul')
    if identity(source)!=source_before or identity(reference)!=ref_before:raise MediaError('Sursă sau model schimbat')
    return candidates[0],meta


def repair_one(source,destination,state,ctx,*,recover_frames=True,reference=None,root=None,expected=None):
    source=Path(source).absolute();root=Path(root or source.parent).absolute();state=direct_directory(state);before=identity(source)
    if expected is not None and before[2:]!=list(expected):raise MediaError('Sursă schimbată după inventar')
    diagnosis=diagnose(source,ctx)
    if identity(source)!=before:raise MediaError('Sursă schimbată în timpul diagnosticului')
    if diagnosis.status=='healthy':
        return Repair(source,'healthy',diagnosis.status,None,None,None,source,diagnosis.detail)
    destination=direct_directory(destination);guard=disk_guard(destination)
    result=audio=frames=None;notes=[diagnosis.detail];status='uncertain'
    # Remux preserves intact packets; tolerant recode may decode/conceal damage.
    # Each candidate must independently pass a full strict decode before publication.
    if before[2]>0:
        with tempfile.TemporaryDirectory(prefix='.mt-repair-',dir=destination) as folder:
            folder=Path(folder)
            for name,ext,codec in (
                ('Remux tolerant','mkv',['-c','copy','-avoid_negative_ts','make_zero']),
                ('Recodare tolerantă','mp4',['-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',
                    '-vf','scale=trunc(iw/2)*2:trunc(ih/2)*2','-c:a','aac','-b:a','160k','-movflags','+faststart',
                    '-threads',str(ctx.profile.threads),'-avoid_negative_ts','make_zero'])):
                if result is not None:break
                ctx.progress(0,None,name,force=True);stage=folder/('candidate.'+ext)
                try:
                    ffmpeg([*TOLERANT,'-i',source,'-map','0:V:0','-map','0:a?',*codec,stage],ctx,guard=guard)
                    meta=verified_video(stage,ctx)
                    if identity(source)!=before:raise MediaError('Sursă schimbată')
                    target=available(destination/(source.stem+'_Recovered.'+ext));ctx.check();publish_file(stage,target)
                    result=target;status='partial-verified'
                    notes.append(f'{name}; rezultat decodabil {meta["duration"]:.3f}s; completitudinea originalului nu poate fi demonstrată')
                    break
                except (OSError,ValueError,MediaError) as e:
                    notes.append(name+': '+str(e)[:300]);stage.unlink(missing_ok=True)
            if result is None and reference and source.suffix.lower() in ISO:
                attempts=0
                last_error='Niciun model eligibil'
                try:
                    find_tool('untrunc')
                    manager=nullcontext(reference) if isinstance(reference,Models) else Models(reference,state)
                    with manager as models:
                        for model,expected_model in models.candidates(source,diagnosis.meta,ctx):
                            ctx.check()
                            if identity(source)!=before:raise MediaError('Sursă schimbată')
                            if expected_model[:2]==before[:2]:continue
                            attempts+=1
                            ctx.progress(attempts,None,'Untrunc · '+model.name,force=True)
                            try:
                                direct_directory_identity(model.parent)
                                if identity(model)!=expected_model:raise MediaError('Model schimbat după indexare')
                                with tempfile.TemporaryDirectory(dir=folder) as work:
                                    stage,meta=reference_repair(source,model,Path(work),ctx,guard,diagnosis.meta)
                                    if identity(source)!=before or identity(model)!=expected_model:
                                        raise MediaError('Sursă sau model schimbat')
                                    target=available(destination/(source.stem+'_Recovered'+stage.suffix.lower()))
                                    ctx.check()
                                    publish_file(stage,target)
                                    result=target
                                    status='partial-verified'
                                    notes.append(f'Untrunc · încercarea {attempts}, model {model}, {meta["decoded_frames"]} cadre decodabile, completitudine neconfirmată')
                                    break
                            except (OSError,ValueError,MediaError) as e:
                                last_error=str(e)[:300]
                    if result is None:notes.append(f'Untrunc · {attempts} încercări · {last_error}')
                except (OSError,ValueError,MediaError) as e:notes.append('Untrunc: '+str(e)[:300])
            if result is None:
                stage=folder/'audio.mka'
                try:
                    ffmpeg([*TOLERANT,'-i',source,'-map','0:a','-vn','-c:a','aac','-b:a','160k',stage],ctx,guard=guard)
                    audio_verify(stage,ctx)
                    if identity(source)!=before:raise MediaError('Sursă schimbată')
                    target=available(destination/(source.stem+'_Audio.mka'));ctx.check();publish_file(stage,target)
                    audio=target;status='partial-verified';notes.append('Audio decodabil recuperat separat')
                except (OSError,ValueError,MediaError) as e:notes.append('Audio: '+str(e)[:300])
        if result is None and recover_frames:
            try:
                r=extract(source,destination,'png',None,ctx,recovery=True)
                frames=r.folder
                if r.count:status='partial-verified';notes.append(f'{r.count} cadre recuperabile; integritate container imagine verificată')
                else:notes.append('Niciun cadru recuperat')
            except (OSError,ValueError,MediaError) as e:notes.append('Cadre: '+str(e)[:300])
    if identity(source)!=before:raise MediaError('Sursă schimbată; nu mut originalul (verifică rezultatele)')
    if not result and not audio and status!='partial-verified':status='unrecoverable-by-methods' if diagnosis.status=='corrupt' else 'uncertain'
    original=source
    if diagnosis.status=='corrupt':
        try:original=quarantine(source,root,state,before,ctx)
        except (OSError,ValueError,RuntimeError) as e:notes.append('Carantină neconfirmată: '+str(e)[:300])
    return Repair(source,status,diagnosis.status,result,audio,frames,original,' | '.join(notes))


def repair(source,destination,state,ctx,recover_frames=True,reference=None):
    source=Path(source).absolute();state=direct_directory(state)
    if not source.is_file() and not source.is_dir():raise ValueError('Sursă invalidă')
    fd,report=tempfile.mkstemp(prefix='repair-',suffix='.csv',dir=state)
    counts={};last=None
    with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream, (Models(reference,state) if reference else nullcontext()) as models:
        writer=csv.writer(stream);writer.writerow(['sursă','stare','diagnostic','video','audio','cadre','original','detalii'])
        def one(path,root,expected=None):
            nonlocal last
            try:
                last=repair_one(path,destination,state,ctx,recover_frames=recover_frames,reference=models,root=root,expected=expected)
                counts[last.status]=counts.get(last.status,0)+1
                writer.writerow([last.source,last.status,last.diagnosis,last.output or '',last.audio or '',last.frames or '',last.original,last.detail])
            except Cancelled:writer.writerow([path,'anulat','','','','','','Verifică destinația și jurnalul']);stream.flush();raise
            except (OSError,ValueError,RuntimeError,MediaError) as e:
                counts['error']=counts.get('error',0)+1;writer.writerow([path,'error','','','','','',str(e)[:1000]])
            stream.flush()
        if source.is_file():one(source,source.parent)
        else:
            with Catalog(state) as index:
                total=index.scan(source,ctx,False,'video')
                for i,row in enumerate(index.rows('video'),1):
                    ctx.batch_file=(i-1,total,Path(row[1]).name)
                    try:
                        ctx.progress(0,None,'Diagnostic',force=True)
                        one(row[1],source,row[2:4])
                    finally:ctx.batch_file=None
                    ctx.file_percent=100
                    ctx.progress(i,total,str(counts))
    summary='; '.join(f'{k}: {v}' for k,v in sorted(counts.items()))
    return f'{summary}. Raport {report}'+(f' | {last.detail}' if last and sum(counts.values())==1 else '')
