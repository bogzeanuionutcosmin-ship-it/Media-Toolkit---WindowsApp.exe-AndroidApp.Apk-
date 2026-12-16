"""Read-only duplicate benchmark with generated real video, never personal media.

Each known family has a distinct animated pattern, optional re-encode and
byte-identical copy. Reports grouping accuracy rather than only scan speed.
"""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import sqlite3
import sys
import tempfile
from threading import Event
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from media_toolkit import duplicate_plan,batch_sampling
from media_toolkit.engine import ffmpeg
from media_toolkit.jobs import Context, PROFILES, runtime_profile
from media_toolkit.converter import disk_guard

WIDTH, HEIGHT, FPS, SECONDS = 96, 72, 12, 4


def context(profile):
    return Context(Event(), lambda *_:None, runtime_profile(PROFILES[profile]))


def fingerprint(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk:=f.read(1024*1024):h.update(chunk)
    return h.hexdigest()


def generate(root, scratch, families, ctx):
    """Use bounded raw buffers; deterministic source labels, no external inputs."""
    truth={}
    guard=disk_guard(root)
    for family in range(families):
        ctx.check();guard()
        rng=random.Random(92173+family)
        name=f'family-{family:04d}'
        original=root/(name+'-original.mp4')
        raw=scratch/'frame-source.rgb'
        with raw.open('wb') as stream:
            # A different palette per second, plus moving edges inside tiles.
            # Deliberately varied scenes are not a substitute for real footage.
            for second in range(SECONDS):
                colors=[tuple(rng.randrange(24,232) for _ in range(3)) for _ in range(24)]
                for frame in range(FPS):
                    ctx.check()
                    shift=(frame+family)%8
                    for y in range(HEIGHT):
                        row=bytearray()
                        for x in range(WIDTH):
                            color=colors[(y//18)*6+x//16]
                            delta=18 if (x+y+shift)%13<3 else 0
                            row.extend(min(255,v+delta) for v in color)
                        stream.write(row)
        try:
            ffmpeg(['-f','rawvideo','-pix_fmt','rgb24','-s',f'{WIDTH}x{HEIGHT}',
                    '-r',str(FPS),'-i',raw,'-an','-c:v','libx264','-preset','veryfast',
                    '-crf','18','-pix_fmt','yuv420p','-threads','1',original],ctx,guard=guard)
        finally:raw.unlink(missing_ok=True)
        truth[original.name]=family
        if family%2==0:
            variant=root/(name+'-reencoded.mp4')
            ffmpeg(['-i',original,'-vf','scale=144:108:flags=bicubic','-an',
                    '-c:v','libx264','-preset','veryfast','-crf','25','-threads','1',variant],ctx,guard=guard)
            truth[variant.name]=family
        if family%4==0:
            copy=root/(name+'-copy.mp4')
            shutil.copyfile(original,copy);truth[copy.name]=family
    return truth


def pair_count(n):
    return n*(n-1)//2


def score_groups(truth, rows):
    """Score proposed groups by known family, no quadratic pair enumeration."""
    known=Counter(truth.values());expected=sum(pair_count(n) for n in known.values())
    members_by_group=Counter();matched_by_family=Counter();unmatched_states=Counter()
    proposed=Counter();intersection=Counter();seen=set();categories=Counter()
    for name,group,category,status in rows:
        if name not in truth or name in seen:raise ValueError('Unexpected or duplicate plan row')
        seen.add(name);categories[(category,status)]+=1
        if category in ('exact','probable') and status=='planned':
            proposed[group]+=1;intersection[(group,truth[name])]+=1
        elif known[truth[name]]>1:
            unmatched_states[(category,status)]+=1
    if seen!=set(truth):raise ValueError('Incomplete plan inventory')
    predicted=sum(pair_count(n) for n in proposed.values())
    true=sum(pair_count(n) for n in intersection.values())
    for (group,family),n in intersection.items():
        members_by_group[group]+=1
        matched_by_family[family]+=pair_count(n)
    misses=[{'family':family,'expected_pairs':pair_count(n),'matched_pairs':matched_by_family[family]}
            for family,n in sorted(known.items()) if matched_by_family[family]<pair_count(n)]
    return {'expected_pairs':expected,'proposed_pairs':predicted,'true_positive_pairs':true,
            'false_positive_pairs':predicted-true,'false_negative_pairs':expected-true,
            'precision':true/predicted if predicted else None,
            'recall':true/expected if expected else None,
            'cross_family_groups':sum(n>1 for n in members_by_group.values()),
            'missed_families':misses,
            'ungrouped_duplicate_members_by_state':{f'{c}:{s}':n for (c,s),n in sorted(unmatched_states.items())},
            'categories':{f'{c}:{s}':n for (c,s),n in sorted(categories.items())}}


def scan(root,state,truth,level,profile):
    before=set(state.glob('duplicate-plan-*.sqlite3')) if state.exists() else set()
    ctx=context(profile)
    started=perf_counter()
    # Count the actual visual decode calls without changing their arguments.
    with patch.object(duplicate_plan,'ffmpeg',wraps=duplicate_plan.ffmpeg) as decode, \
         patch.object(batch_sampling,'ffmpeg',wraps=batch_sampling.ffmpeg) as batch_decode, \
         patch.object(duplicate_plan,'probe',wraps=duplicate_plan.probe) as probe:
        duplicate_plan.full_duplicates(root,state,'video',level,False,ctx,apply=False)
        elapsed=perf_counter()-started
        decode_calls,probe_calls=decode.call_count+batch_decode.call_count,probe.call_count
        batch_calls=batch_decode.call_count
    plans=set(state.glob('duplicate-plan-*.sqlite3'))-before
    if len(plans)!=1:raise RuntimeError('Expected exactly one new plan')
    path=plans.pop()
    with closing(sqlite3.connect(path)) as db:
        info=dict(db.execute('SELECT key,value FROM run'))
        if info.get('status')!='ready':raise RuntimeError('Plan incomplete')
        score=score_groups(truth,((Path(src).name,group,category,status)
                     for src,group,category,status in db.execute('SELECT src,family,category,status FROM moves')))
        edge_counts=dict(db.execute('SELECT strong,COUNT(*) FROM candidates GROUP BY strong'))
        recovered=0;recovered_same_family=0
        for source,candidate in db.execute("SELECT source,candidate FROM candidates WHERE strong=0 AND evidence LIKE 'review:saturated:%'"):
            recovered+=1
            if truth[Path(source).name]==truth[Path(candidate).name]:
                recovered_same_family+=1
        held_reasons=dict(db.execute("SELECT error,COUNT(*) FROM moves WHERE status='held' GROUP BY error"))
        missed_ids={row['family'] for row in score['missed_families']}
        missed_details=[]
        for src,category,status,error in db.execute('SELECT src,category,status,error FROM moves ORDER BY src'):
            name=Path(src).name
            if truth[name] in missed_ids:
                missed_details.append({'name':name,'family':truth[name],'category':category,'status':status,'reason':error})
        errors=db.execute('SELECT COUNT(*) FROM scan_errors').fetchone()[0]
    score.update(seconds=round(elapsed,3),files_per_second=round(len(truth)/max(elapsed,.000001),3),
                 visual_decode_calls=decode_calls,probe_calls=probe_calls,plan_bytes=path.stat().st_size,
                 batch_decode_calls=batch_calls,independent_decode_calls=decode_calls-batch_calls,
                 sampling_batch=int(info.get('sampling_batch','0')),
                 sampling_fallback=int(info.get('sampling_fallback','0')),
                 sampling_independent=int(info.get('sampling_independent','0')),
                 cache_hits=int(info.get('cache_hits','0')),cache_misses=int(info.get('cache_misses','0')),
                 strong_edges=edge_counts.get(1,0),review_edges=edge_counts.get(0,0),scan_errors=errors,
                 saturation_review_edges=recovered,saturation_review_same_family=recovered_same_family,
                 saturation_review_cross_family=recovered-recovered_same_family,held_reasons=held_reasons,
                 missed_family_members=missed_details)
    if (state/'journal.sqlite3').exists():raise RuntimeError('Unexpected mutation journal in read-only benchmark')
    return score


def run(families=128,level='Rapid',profile='Echilibrat',warm=True):
    if type(families) is not int or not 1<=families<=256:raise ValueError('Families must be 1..256')
    if level not in ('Rapid','Medie','Strict') or profile not in PROFILES:raise ValueError('Invalid mode')
    with tempfile.TemporaryDirectory(prefix='mt-generated-video-benchmark-') as tmp:
        base=Path(tmp);root=base/'source';root.mkdir();state=base/'state'
        start=perf_counter();truth=generate(root,base,families,context(profile))
        generation=perf_counter()-start
        hashes={name:fingerprint(root/name) for name in truth}
        total_bytes=sum((root/name).stat().st_size for name in truth)
        cold=scan(root,state,truth,level,profile)
        warm_result=scan(root,state,truth,level,profile) if warm else None
        unchanged=set(p.name for p in root.iterdir())==set(truth) and all(fingerprint(root/name)==h for name,h in hashes.items())
        if not unchanged:raise RuntimeError('Source inventory/content changed')
        return {'scope':'generated real video only; not user hardware or natural video',
                'families':families,'files':len(truth),'input_bytes':total_bytes,
                'fixture_seconds':SECONDS,'fixture_fps':FPS,'level':level,'profile':profile,
                'generation_seconds':round(generation,3),'cold':cold,'warm':warm_result,
                'originals_unchanged':unchanged,'no_mutation_journal':True}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--families',type=int,default=128,choices=range(1,257),metavar='1..256')
    parser.add_argument('--level',choices=('Rapid','Medie','Strict'),default='Rapid')
    parser.add_argument('--profile',choices=tuple(PROFILES),default='Echilibrat')
    parser.add_argument('--cold-only',action='store_true')
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    # Reserve report name before work, never overwrite a previous result.
    with args.report.open('x',encoding='utf-8') as stream:
        result=run(args.families,args.level,args.profile,not args.cold_only)
        json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(result,indent=2,allow_nan=False))
    # Recall is measured, not silently improved by loosening matching gates.
    # Any cross-family grouping or scan error warrants investigation.
    if any(row['false_positive_pairs'] or row['scan_errors'] for row in (result['cold'],result['warm']) if row is not None):
        raise SystemExit(2)


if __name__=='__main__':main()
