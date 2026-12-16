"""Paired raw-RGB comparison on the same generated collection; no personal files."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_video_duplicates import generate,context,fingerprint
from media_toolkit import duplicate_plan
from media_toolkit.batch_sampling import batch_frames,eligible
from media_toolkit.engine import MediaError,probe
from media_toolkit.visual_transforms import RGB_BYTES


def compare_clip(path,meta,level,ctx):
    times=duplicate_plan.sample_times('video',meta['duration'],level)
    if not eligible(meta,times):
        return {'status':'ineligible','anchors':len(times)}
    observed=[]
    original=duplicate_plan.ffmpeg
    def capture(*args,**kwargs):
        raw=original(*args,**kwargs);observed.append(raw);return raw
    started=perf_counter()
    # Execute the existing production sampler unchanged, observing its raw
    # bytes before flat-frame rejection and signature computation.
    with patch.object(duplicate_plan,'ffmpeg',side_effect=capture):
        duplicate_plan.rich_samples(path,'video',meta['duration'],level,ctx)
    old_seconds=perf_counter()-started
    started=perf_counter()
    try:
        candidate=batch_frames(path,meta,times,ctx)
    except MediaError as e:
        return {'status':'batch_rejected','anchors':len(times),
                'independent_calls':len(observed),'batch_calls':1,
                'independent_seconds':old_seconds,'batch_seconds':perf_counter()-started,
                'reason':str(e)[:250]}
    new_seconds=perf_counter()-started
    identical=[i<len(observed) and len(observed[i])==RGB_BYTES and observed[i]==raw
               for i,raw in enumerate(candidate)]
    mismatches=[i for i,ok in enumerate(identical) if not ok]
    return {'status':'equivalent' if not mismatches and len(observed)==len(times) else 'different',
            'anchors':len(times),'identical_frames':sum(identical),
            'mismatch_anchors':[times[i] for i in mismatches],
            'independent_calls':len(observed),'batch_calls':1,
            'independent_seconds':old_seconds,'batch_seconds':new_seconds}


def run(families=128,level='Rapid',profile='Echilibrat'):
    if type(families) is not int or not 1<=families<=256:raise ValueError('Families must be 1..256')
    if level not in ('Rapid','Medie','Strict'):raise ValueError('Unknown analysis mode')
    with tempfile.TemporaryDirectory(prefix='mt-batch-collection-') as tmp:
        base=Path(tmp);root=base/'source';root.mkdir();ctx=context(profile)
        truth=generate(root,base,families,ctx)
        hashes={name:fingerprint(root/name) for name in truth}
        seen=set();rows=[];counts=Counter()
        for name,h in sorted(hashes.items()):
            ctx.check()
            if h in seen:continue
            seen.add(h)
            path=root/name
            row=compare_clip(path,probe(path,ctx),level,ctx)
            rows.append(dict(row,file=name,family=truth[name]))
            counts[row['status']]+=1
        unchanged=set(p.name for p in root.iterdir())==set(truth) and all(fingerprint(root/name)==h for name,h in hashes.items())
        if not unchanged:raise RuntimeError('Source inventory/content changed')
        measured=[r for r in rows if 'independent_calls' in r]
        old=sum(r['independent_seconds'] for r in measured)
        new=sum(r['batch_seconds'] for r in measured)
        return {'scope':'generated H264 collection; experimental batch decoder, not production',
                'production_enabled':False,'files':len(truth),'unique_byte_streams':len(seen),
                'level':level,'profile':profile,'status_counts':dict(counts),
                'tested_anchors':sum(r['anchors'] for r in measured),
                'identical_frames':sum(r.get('identical_frames',0) for r in measured),
                'independent_calls':sum(r['independent_calls'] for r in measured),
                'batch_calls':sum(r['batch_calls'] for r in measured),
                'independent_seconds':round(old,6),'batch_seconds':round(new,6),
                'sampling_speed_ratio':old/new if new else None,
                'all_eligible_equivalent':bool(measured) and all(r['status']=='equivalent' for r in measured),
                'originals_unchanged':unchanged,'results':rows}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--families',type=int,default=128)
    parser.add_argument('--level',choices=('Rapid','Medie','Strict'),default='Rapid')
    parser.add_argument('--profile',choices=('Economic','Echilibrat','Maxim'),default='Echilibrat')
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    with args.report.open('x',encoding='utf-8') as stream:
        result=run(args.families,args.level,args.profile)
        json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k!='results'},indent=2,allow_nan=False))
    if not result['all_eligible_equivalent']:
        raise SystemExit(2)


if __name__=='__main__':main()
