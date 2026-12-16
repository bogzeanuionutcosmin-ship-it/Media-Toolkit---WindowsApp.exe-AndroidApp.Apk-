"""Measure paired input seeks on synthetic clips, without changing production sampling."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from media_toolkit import duplicate_plan
from media_toolkit.engine import ffmpeg, probe, run_tool
from media_toolkit.visual_transforms import RGB_BYTES
from tools.benchmark_video_duplicates import context


def paired(path, times, ctx):
    if not 1 <= len(times) <= 2:
        raise ValueError('At most two concurrent inputs')
    args=[]
    graph=[]
    for i, t in enumerate(times):
        args.extend(['-protocol_whitelist','file,pipe','-threads','1','-ss',f'{t:.5f}','-i',path])
        graph.append(f'[{i}:V:0]trim=end_frame=1,setpts=PTS-STARTPTS,scale=27:27:flags=area,format=rgb24[v{i}]')
    graph.append(''.join(f'[v{i}]' for i in range(len(times)))+f'concat=n={len(times)}:v=1:a=0[out]')
    raw=ffmpeg([*args,'-filter_complex',';'.join(graph),'-map','[out]',
                '-fps_mode','passthrough','-frames:v',str(len(times)),'-threads','1',
                '-f','rawvideo','-pix_fmt','rgb24','-'],ctx,timeout=60)
    if len(raw)!=len(times)*RGB_BYTES:
        raise ValueError('Incomplete paired output')
    return [raw[i:i+RGB_BYTES] for i in range(0,len(raw),RGB_BYTES)]


def compare(path, level, ctx):
    duration=probe(path,ctx)['duration']
    times=duplicate_plan.sample_times('video',duration,level)
    reference=[]
    def capture(*args,**kwargs):
        raw=ffmpeg(*args,**kwargs)
        reference.append(raw)
        return raw
    start=perf_counter()
    with patch.object(duplicate_plan,'ffmpeg',side_effect=capture):
        duplicate_plan.rich_samples(path,'video',duration,level,ctx)
    separate=perf_counter()-start
    start=perf_counter()
    candidate=[]
    for i in range(0,len(times),2):
        candidate.extend(paired(path,times[i:i+2],ctx))
    elapsed=perf_counter()-start
    if len(reference)!=len(times):
        raise ValueError('Incomplete baseline')
    mismatch=[t for t,a,b in zip(times,reference,candidate,strict=True) if len(a)!=RGB_BYTES or a!=b]
    return dict(level=level,anchors=len(times),mismatches=mismatch,
                independent_seconds=round(separate,3),paired_seconds=round(elapsed,3))


def run():
    ctx=context('Echilibrat')
    cases=[]
    with tempfile.TemporaryDirectory(prefix='mt-seeks-') as tmp:
        for name,size,seconds,extra in [
                ('long-gop','1920x1080',120,[]),
                ('vfr','1280x720',45,['-vf',r'select=not(mod(n\,2))+not(mod(n\,5))','-fps_mode','vfr']),
                ('uhd','3840x2160',12,[])]:
            path=Path(tmp)/(name+'.mp4')
            ffmpeg(['-f','lavfi','-i',f'testsrc2=size={size}:rate=12:duration={seconds}',*extra,
                    '-c:v','libx264','-preset','ultrafast','-crf','23','-g','120','-bf','3',
                    '-threads','2',path],ctx,timeout=600)
            cases.append(dict(case=name,size=size,seconds=seconds,bytes=path.stat().st_size,
                         measurements=[compare(path,level,ctx) for level in ('Rapid','Medie','Strict')]))
    return dict(scope='synthetic only, one timing per variant, no target PC measurements',
                production_enabled=False,ffmpeg=run_tool('ffmpeg',['-version'],ctx).decode().splitlines()[0],
                cases=cases)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    with args.report.open('x',encoding='utf-8') as stream:
        json.dump(run(),stream,indent=2,allow_nan=False)
        stream.write('\n')
