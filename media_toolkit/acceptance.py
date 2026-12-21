"""Offline end-to-end checks on generated media in a private temporary directory.

This is a small installed-runtime smoke, not release or real-corpus acceptance.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from time import monotonic

from .converter import direct_directory, convert_one
from .engine import ffmpeg
from .files import Journal, digest, publish_file, verified_presence
from .jobs import Cancelled
from .media_health import verified_video
from .duplicates import exact_duplicates
from .sorter import SortSession
from .modules import analyze
from .video_cut import cut
from .frame_extractor import extract
from .video_repair import repair_one
from .video_enhance import enhance
from .thumbnail import fix_one


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def run_acceptance(output, ctx):
    output = Path(output).absolute()
    parent = direct_directory(output.parent)
    if verified_presence(output):
        raise FileExistsError(output)
    ctx.check()
    report = {'schema': 1, 'scope': 'small generated media smoke, not final hardware acceptance',
              'frozen': bool(getattr(sys, 'frozen', False)), 'profile': ctx.profile.name,
              'ready': False, 'checks': []}
    with tempfile.TemporaryDirectory(prefix='.mt-acceptance-', dir=parent) as tmp:
        root = Path(tmp)
        clip = root / 'fixture.mp4'
        photo = root / 'fixture.png'

        def run(name, action, required=True):
            ctx.check()
            start = monotonic()
            ctx.progress(len(report['checks']), 11, 'Autotest: ' + name, force=True)
            result = {'name': name, 'required': required}
            try:
                status, detail = action()
                result.update(status=status, detail=str(detail)[:800])
            except Cancelled:
                raise
            except Exception as exc:
                result.update(status='failed', detail=str(exc)[:800])
            result['seconds'] = round(monotonic() - start, 3)
            report['checks'].append(result)
            return result['status'] == 'pass'

        def fixture():
            ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=20',
                    '-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                    '-t','1','-c:v','libx264','-threads','1','-pix_fmt','yuv420p',
                    '-c:a','aac',clip],ctx,timeout=60)
            ffmpeg(['-i',clip,'-frames:v','1','-threads','1',photo],ctx,timeout=30)
            meta=verified_video(clip,ctx)
            require(meta['decoded_frames']==20 and len(meta['audio'])==1,'Fixture video invalid')
            require(photo.stat().st_size>0,'Fixture foto invalid')
            return 'pass','20 cadre și o pistă audio'

        def workspace(name):
            area=root/name
            source=area/'source'; destination=area/'destination'; state=area/'state'
            for folder in (source,destination,state):folder.mkdir(parents=True,exist_ok=True)
            return source,destination,state

        def duplicates(kind, model):
            source,_,state=workspace('duplicate-'+kind)
            a=source/('a'+model.suffix); b=source/('b'+model.suffix)
            for path in (a,b):shutil.copyfile(model,path)
            expected=digest(model,ctx)
            exact_duplicates(source,state,kind,False,ctx)
            members=list((source/'Duplicate exacte').iterdir())
            require(len(members)==2 and not a.exists() and not b.exists(),'Grup exact invalid')
            require(all(digest(p,ctx)==expected for p in members),'Conținut schimbat')
            with Journal(state/'journal.sqlite3') as journal:
                journal.undo(ctx);journal.undo(ctx)
            require(a.is_file() and b.is_file() and digest(a,ctx)==digest(b,ctx)==expected,'Undo invalid')
            return 'pass','Grup exact, hash și Undo'

        def sorter():
            source,_,state=workspace('sorter')
            a=source/'a.png';shutil.copyfile(photo,a)
            with SortSession(state,source) as sess:
                sess.load(ctx);item=sess.current()
                preview=sess.preview(ctx)
                require(not preview['error'] and bool(preview['image']),'Preview indisponibil')
                dest=source/'chosen'
                sess.add_destination('a',dest,True);sess.apply(item[0],'a',ctx)
                require((dest/a.name).is_file() and not a.exists(),'Mutare invalidă')
                sess.undo(ctx)
                require(a.is_file() and digest(a,ctx)==digest(photo,ctx),'Undo invalid')
            return 'pass','Preview, destinație, mutare și Undo'

        def converter():
            source,dest,state=workspace('converter')
            a=source/'a.mp4';shutil.copyfile(clip,a)
            out=convert_one(a,dest,'mkv',ctx,state)
            require(verified_video(out,ctx)['decoded_frames']==20,'Conversie invalidă')
            require(not a.exists() and (dest/a.name).is_file(),'Original lipsă')
            with Journal(state/'journal.sqlite3') as journal:journal.undo(ctx)
            require(a.is_file() and digest(a,ctx)==digest(clip,ctx),'Undo original invalid')
            return 'pass','MP4 → MKV și Undo original'

        def analyzer():
            source,_,state=workspace('analyzer')
            a=source/'mislabeled.avi';shutil.copyfile(clip,a)
            analyze(source,state,'Format',False,ctx)
            require((source/'MP4'/a.name).is_file(),'Format real neidentificat')
            with Journal(state/'journal.sqlite3') as journal:journal.undo(ctx)
            require(a.is_file() and digest(a,ctx)==digest(clip,ctx),'Undo invalid')
            return 'pass','Format real și Undo'

        def cutting():
            source,dest,_=workspace('cut')
            a=source/'a.mp4';shutil.copyfile(clip,a)
            result=Path(cut(a,dest,.2,.7,ctx))
            require(verified_video(result,ctx)['decoded_frames']==10,'Număr cadre tăiate diferit')
            require(digest(a,ctx)==digest(clip,ctx),'Original schimbat')
            return 'pass','10 cadre păstrate'

        def extracting():
            source,dest,_=workspace('frames')
            a=source/'a.mp4';shutil.copyfile(clip,a)
            result=extract(a,dest,'png',None,ctx)
            require(result.count==20,'Număr cadre extrase diferit')
            require(digest(a,ctx)==digest(clip,ctx),'Original schimbat')
            return 'pass','20 cadre PNG'

        def repairing():
            source,dest,state=workspace('repair')
            a=source/'healthy.mp4';shutil.copyfile(clip,a)
            require(repair_one(a,dest,state,ctx,recover_frames=False).status=='healthy','Fișier sănătos neidentificat')
            require(digest(a,ctx)==digest(clip,ctx),'Original schimbat')
            empty=source/'empty.mp4';empty.touch()
            result=repair_one(empty,dest,state,ctx,recover_frames=False)
            require(result.original.parent==source/'Corupte' and result.original.is_file(),'Carantină neconfirmată')
            with Journal(state/'journal.sqlite3') as journal:journal.undo(ctx)
            require(empty.is_file() and empty.stat().st_size==0,'Undo carantină invalid')
            return 'pass','Diagnostic sănătos/gol și Undo'

        def enhancing():
            source,dest,_=workspace('enhance')
            a=source/'a.mp4';shutil.copyfile(clip,a)
            result=Path(enhance(a,dest,'Claritate',ctx))
            require(verified_video(result,ctx)['decoded_frames']==20,'Enhance invalid')
            require(digest(a,ctx)==digest(clip,ctx),'Original schimbat')
            return 'pass','Filtru CPU și 20 cadre'

        def thumbnail():
            source,dest,state=workspace('thumbnail')
            a=source/'a.mp4';shutil.copyfile(clip,a)
            result=fix_one(a,dest,state,ctx)
            if result.status=='fixed-remux':
                require(result.output==a and a.is_file(),'Rezultat lipsă')
                return 'pass',result.status
            require(a.is_file() and digest(a,ctx)==digest(clip,ctx),'Original schimbat')
            if result.status=='already-visible':
                return 'pass',result.status
            return 'manual',result.status+': '+result.detail

        if run('fixture',fixture):
            for name,action in (
                ('Duplicate Video',lambda:duplicates('video',clip)),
                ('Duplicate Photo',lambda:duplicates('photo',photo)),
                ('Media Sorter',sorter),('Video Converter',converter),('File Analyzer',analyzer),
                ('Video Cut',cutting),('Frame Extractor',extracting),('Video Repair',repairing),
                ('Video Enhance',enhancing)):
                run(name,action)
            run('Thumbnail Fixer',thumbnail,required=False)
        required=[row for row in report['checks'] if row['required']]
        report['ready']=len(required)==10 and all(row['status']=='pass' for row in required)
    ctx.check()
    fd,temp=tempfile.mkstemp(prefix='.mt-acceptance-report-',suffix='.json',dir=parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:
            json.dump(report,stream,ensure_ascii=False,indent=2)
            stream.flush();os.fsync(stream.fileno())
        ctx.check();publish_file(temp,output)
    finally:
        Path(temp).unlink(missing_ok=True)
    return report
