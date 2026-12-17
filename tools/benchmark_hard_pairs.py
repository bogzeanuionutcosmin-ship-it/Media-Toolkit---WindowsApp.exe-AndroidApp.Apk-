"""Generated positive pairs and a shared-intro negative. No user media."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_video_duplicates import generate, context, scan, fingerprint
from media_toolkit.engine import ffmpeg

CASES={'mirror':'hflip', 'rotate':'transpose=clock', 'compression':'scale=192:144',
       'corner':'drawbox=x=0:y=0:w=18:h=14:color=white:t=fill',
       'brightness':'eq=brightness=0.08', 'center':'crop=74:56:10:8',
       'offset':'crop=74:56:4:8', 'trim':'trim=start=1,setpts=PTS-STARTPTS'}


def run():
    ctx=context('Echilibrat')
    with tempfile.TemporaryDirectory(prefix='mt-hard-') as tmp:
        base=Path(tmp)
        media=base/'scan'
        media.mkdir()
        generate(base,base,len(CASES)+3,ctx)
        def original(n):
            return base/f'family-{n:04d}-original.mp4'
        truth={}
        for i,(name,filters) in enumerate(CASES.items()):
            a,b=media/(name+'-a.mp4'),media/(name+'-b.mp4')
            shutil.copyfile(original(i),a)
            ffmpeg(['-i',a,'-vf',filters,'-c:v','libx264','-threads','1',
                    '-crf','30' if name=='compression' else '19',b],ctx)
            truth[a.name]=truth[b.name]=name
        for n in (1,2):
            out=media/f'intro-{n}.mp4'
            ffmpeg(['-i',original(len(CASES)),'-i',original(len(CASES)+n),
                    '-filter_complex','[0:v]trim=end=2,setpts=PTS-STARTPTS[a];[1:v]trim=start=2,setpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=1:a=0[v]',
                    '-map','[v]','-c:v','libx264','-threads','1',out],ctx)
            truth[out.name]=out.stem
        initial={p.name:fingerprint(p) for p in media.iterdir()}
        results={}
        for level in ('Rapid','Medie','Strict'):
            state=base/level
            stats=scan(media,state,truth,level,'Echilibrat')
            with closing(sqlite3.connect(next(state.glob('duplicate-plan-*.sqlite3')))) as db:
                evidence=[dict(left=Path(a).name,right=Path(b).name,strong=bool(strong),method=method)
                          for a,b,strong,method in db.execute('SELECT * FROM candidates')]
            results[level]=dict(stats=stats,evidence=evidence)
        if initial!={p.name:fingerprint(p) for p in media.iterdir()}:
            raise RuntimeError('Source changed')
        return dict(scope='18 synthetic clips, eight altered pairs and two distinct clips sharing a two-second intro',
                    filters=CASES,levels=results,originals_unchanged=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    with args.report.open('x',encoding='utf-8') as stream:
        result=run()
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    if any(v['stats']['false_positive_pairs'] or v['stats']['scan_errors'] for v in result['levels'].values()):
        raise SystemExit(2)
