"""Developer-only bounded short-clip sampling experiment. No external media."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter

RGB_BYTES=27*27*3
TIMES=(0.,.6667,1.,2.,3.3333)


def ffmpeg(args):
    return subprocess.check_output(['ffmpeg','-hide_banner','-nostdin','-v','error',
        '-protocol_whitelist','file,pipe','-threads','1','-filter_threads','1',
        '-filter_complex_threads','1',*map(str,args)],timeout=30)


def separate(path,times):
    return [ffmpeg(['-ss',f'{t:.5f}','-i',path,'-frames:v','1','-vf',
                    'scale=27:27:flags=area,format=rgb24','-f','rawvideo',
                    '-pix_fmt','rgb24','-threads','1','-']) for t in times]


def batched(path,times):
    # Each trim branch emits at most one frame; concat outputs in anchor order.
    # This is not assumed equivalent for arbitrary media/timebases.
    if not 2<=len(times)<=30 or any(not 0<=t<=8 for t in times):
        raise ValueError('Experimental short-clip bounds exceeded')
    n=len(times)
    graph=['[0:v:0]split='+str(n)+''.join(f'[s{i}]' for i in range(n))]
    for i,t in enumerate(times):
        graph.append(f'[s{i}]trim=start={t:.5f},trim=end_frame=1,setpts=PTS-STARTPTS,'
                     f'scale=27:27:flags=area,format=rgb24[v{i}]')
    graph.append(''.join(f'[v{i}]' for i in range(n))+f'concat=n={n}:v=1:a=0[out]')
    raw=ffmpeg(['-i',path,'-filter_complex',';'.join(graph),'-map','[out]',
                '-fps_mode','passthrough','-frames:v',str(n),'-f','rawvideo',
                '-pix_fmt','rgb24','-threads','1','-'])
    return [raw[i:i+RGB_BYTES] for i in range(0,len(raw),RGB_BYTES)]


def run():
    cases=[('cfr-12','mp4',12,[]),('cfr-25','mp4',25,[]),
           ('vfr','mkv',25,['-vf',r'select=not(mod(n\,3))+not(mod(n\,7))','-fps_mode','vfr']),
           ('offset','mkv',12,['-output_ts_offset','2']),
           ('bframes','mp4',24,['-bf','3','-g','24']),
           ('low-fps','mp4',2,[])]
    results=[]
    with tempfile.TemporaryDirectory(prefix='mt-batch-experiment-') as tmp:
        for name,ext,rate,opts in cases:
            path=Path(tmp)/f'{name}.{ext}'
            ffmpeg(['-f','lavfi','-i',f'testsrc2=size=128x96:rate={rate}',
                    '-t','4','-c:v','libx264',*opts,'-threads','1',path])
            start=perf_counter();old=separate(path,TIMES);old_time=perf_counter()-start
            start=perf_counter();new=batched(path,TIMES);new_time=perf_counter()-start
            matches=[i<len(new) and len(a)==RGB_BYTES and a==new[i] for i,a in enumerate(old)]
            results.append({'case':name,'requested':len(TIMES),'returned':len(new),
                            'identical':sum(matches),'matches':matches,
                            'separate_seconds':round(old_time,6),'batched_seconds':round(new_time,6),
                            'equivalent':len(new)==len(old) and all(matches)})
    return {'scope':'generated short clips; developer experiment only',
            'ffmpeg_version':subprocess.check_output(['ffmpeg','-version'],text=True,timeout=10).splitlines()[0],
            'production_enabled':False,'cases':results,
            'separate_processes':len(cases)*len(TIMES),'batched_processes':len(cases),
            'all_equivalent':all(r['equivalent'] for r in results)}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    with args.report.open('x',encoding='utf-8') as stream:
        result=run();json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(result,indent=2,allow_nan=False))


if __name__=='__main__':main()
