"""Capture actual bundled FFmpeg build evidence for private development.

Not an authenticity, legal-compliance or CPU-compatibility certification.
Only execute binaries from a trusted local build already staged by the builder.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

if __package__:
    from .stage_ffmpeg import TOOLS,plain,checksum
else:
    from stage_ffmpeg import TOOLS,plain,checksum

MAX_OUTPUT=128*1024
MAX_DLLS=256


def command(path,option):
    with tempfile.TemporaryFile() as output:
        p=subprocess.run([str(path),option],stdin=subprocess.DEVNULL,
            stdout=output,stderr=subprocess.STDOUT,timeout=15,check=False)
        output.seek(0)
        data=output.read(MAX_OUTPUT+1)
    if p.returncode or len(data)>MAX_OUTPUT:
        raise ValueError(f'Cannot inspect {path.name} {option}: exit {p.returncode}')
    return data.decode('utf-8','replace')


def parse_version(tool,text):
    lines=text.splitlines()
    first=next((x for x in lines if x.startswith(tool+' version ')), '')
    config=[x.split('configuration:',1)[1].strip()
            for x in lines if x.strip().startswith('configuration:')]
    libraries={}
    for line in lines:
        match=re.fullmatch(r'\s*(lib\w+)\s+([\d. ]+)\s*/\s*([\d. ]+)\s*',line)
        if match:
            name,compiled,runtime=match.groups()
            if name in libraries:raise ValueError('Duplicate library version')
            libraries[name]=[compiled.replace(' ',''),runtime.replace(' ','')]
    if not first or len(config)!=1 or not config[0] or not {'libavutil','libavcodec','libavformat'}<=libraries.keys():
        raise ValueError(f'Incomplete version/configuration evidence: {tool}')
    flags=config[0].split()
    if any(flag=='--enable-nonfree' or flag.startswith('--enable-nonfree=') for flag in flags):
        raise ValueError('Nonfree FFmpeg configuration is not accepted')
    if any(a!=b for a,b in libraries.values()):
        raise ValueError('Compiled and runtime library versions differ')
    return {'version':first.split()[2],'version_line':first,'configuration':config[0],
            'libraries':libraries,
            'enabled_options':sorted(set(flag for flag in flags if flag.startswith('--enable-')))}


def collect(root):
    root=Path(root).absolute()
    for path in (root,*root.parents):plain(path,True)
    paths=[root/name for name in TOOLS]
    paths.extend(sorted(p for p in root.iterdir() if p.suffix.lower()=='.dll'))
    if len(paths)>len(TOOLS)+MAX_DLLS:
        raise ValueError('Too many DLLs')
    seen=set();files=[]
    for p in paths:
        s=plain(p)
        if not s.st_size or p.name.casefold() in seen:
            raise ValueError(f'Empty or duplicate binary: {p.name}')
        seen.add(p.name.casefold())
        files.append({'path':p.name,'bytes':s.st_size,'sha256':checksum(p)})
    evidence={}
    for p in paths[:len(TOOLS)]:
        version=parse_version(p.stem,command(p,'-version'))
        license_text=command(p,'-L')
        if not license_text.strip() or 'license' not in license_text.lower():
            raise ValueError(f'Missing license output: {p.name}')
        version['reported_license']=license_text
        evidence[p.stem]=version
    baseline=evidence['ffmpeg']
    for name,value in evidence.items():
        for key in ('version','configuration','libraries'):
            if value[key]!=baseline[key]:
                raise ValueError(f'Mixed FFmpeg runtime: {name} differs in {key}')
    for row,p in zip(files,paths):
        if plain(p).st_size!=row['bytes'] or checksum(p)!=row['sha256']:
            raise ValueError(f'Binary changed during inspection: {p.name}')
    return {'schema':1,'scope':'private development runtime evidence only',
            'redistribution_approved':False,'corresponding_source_verified':False,
            'third_party_license_review_complete':False,'target_cpu_tested':False,
            'files':files,'tools':evidence,
            'reference_urls':['https://ffmpeg.org/legal.html',
                              'https://ffmpeg.org/doxygen/trunk/md_LICENSE.html'],
            'remaining_requirements':['Identify exact source revision and build recipe for every binary.',
                'Obtain and verify complete corresponding source and dependency notices.',
                'Review applicable licenses, distribution obligations and codec patent considerations.',
                'Test the actual target Windows version and CPU.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path);args=parser.parse_args()
    report=collect(args.root)
    with (args.root/'runtime-provenance.json').open('x',encoding='utf-8') as stream:
        json.dump(report,stream,indent=2,ensure_ascii=False);stream.write('\n')
    print('Private runtime provenance captured; redistribution not approved.')


if __name__=='__main__':main()
