"""Generate nine input containers and verify all default conversions and Undo."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
from time import monotonic

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from media_toolkit.converter import FORMATS, Options, convert_item
from media_toolkit.engine import ffmpeg, MediaError, run_tool
from media_toolkit.files import digest, Journal
from tools.benchmark_video_duplicates import context


def run():
    ctx=context('Echilibrat')
    results=[]
    with tempfile.TemporaryDirectory(prefix='mt-formats-') as tmp:
        root=Path(tmp)
        state=root/'state'
        seed=root/'synthetic.mp4'
        ffmpeg(['-f','lavfi','-i','testsrc2=size=320x240:rate=25','-f','lavfi','-i',
                'sine=frequency=500:sample_rate=48000','-t','2','-c:v','libx264','-threads','1',
                '-c:a','aac',seed],ctx)
        for src in FORMATS:
            fixture=root/('input.'+src)
            shutil.copyfile(seed,root/'fixture.mp4')
            first=convert_item(root/'fixture.mp4',root/src,src,ctx,state,Options())
            shutil.copyfile(first.output,fixture)
            original=digest(fixture,ctx)
            for dst in FORMATS:
                row=dict(source=src,target=dst)
                start=monotonic()
                try:
                    result=convert_item(fixture,root/src/dst,dst,ctx,state,Options())
                    if result.status!='converted' or digest(result.original,ctx)!=original:
                        raise AssertionError('Missing intact original')
                    with Journal(state/'journal.sqlite3') as journal:
                        journal.undo(ctx)
                    row.update(status='pass',mode=result.mode)
                except (MediaError,ValueError) as e:
                    row.update(status='failed',reason=str(e).replace(str(root),'<fixture>')[:300])
                if digest(fixture,ctx)!=original:
                    raise AssertionError('Source changed')
                row.update(seconds=round(monotonic()-start,3))
                results.append(row)
    return dict(scope='generated 2s video and audio, default options, strict decode and original SHA-256 after Undo',
                ffmpeg=run_tool('ffmpeg',['-version'],ctx).decode().splitlines()[0],
                passed=sum(r['status']=='pass' for r in results),total=len(results),results=results)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    with args.report.open('x',encoding='utf-8') as stream:
        result=run()
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(result['passed'], '/', result['total'])
    if result['passed']!=result['total']:
        raise SystemExit(2)
