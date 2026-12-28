"""Additional bounded visual checks for candidate pairs only."""
from .engine import ffmpeg,MediaError
from .visual_transforms import sample
from .similarity import distance

SIDE=108
FILTERS={'flip-h':'hflip','flip-v':'vflip','rotate-90':'transpose=clock',
         'rotate-180':'hflip,vflip','rotate-270':'transpose=cclock',
         'transpose':'transpose=clock,hflip','transverse':'transpose=clock,vflip'}


def photo_pixels(path,transform,ctx):
    filters=['scale=108:108:flags=area','format=rgb24']
    if transform.startswith('crop-'):
        margin=int(transform[5:])*4
        size=SIDE-2*margin
        filters.extend([f'crop={size}:{size}:{margin}:{margin}','scale=108:108:flags=bilinear'])
    elif transform!='plain':
        filters.append(FILTERS[transform])
    return ffmpeg(['-i',path,'-map','0:v:0','-frames:v','1','-vf',','.join(filters),
                   '-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'],ctx,timeout=25)


def same_detail(a,b):
    if len(a)!=SIDE*SIDE*3 or len(a)!=len(b):return False
    if a==b:return True
    tiles=[0]*324
    for i,(x,y) in enumerate(zip(a,b)):
        tiles[(i//(SIDE*18))*18+(i//18)%18]+=abs(x-y)
    return sum(tiles)<=len(a)*6 and max(tiles)<=108*22


def check_photo(path,previous,evidence,ctx,decode):
    left=right='plain'
    if evidence!='plain':
        side,name=evidence.split(':',1)
        if side=='left':left=name
        else:right=name
    try:
        return same_detail(decode(path,left),decode(previous,right))
    except (OSError,ValueError,MediaError):
        return False


def windows(duration):
    yield 0,60
    if duration<=60:return
    import math
    last=max(0,math.ceil(duration)-12)
    points=min(60,2*math.ceil(duration/180))
    starts={round(i*duration/points)-6 for i in range(1,points)}
    for t in sorted({last}|{t for t in starts if 48<t<last-5}):
        yield t,12


def temporal_frames(path,start,ctx,length=60):
    rgb=ffmpeg(['-ss',str(start),'-i',path,'-map','0:V:0','-t',str(length),'-vf',
        'fps=2,scale=27:27:flags=area,format=rgb24','-frames:v',str(2*length),'-threads','1',
        '-pix_fmt','rgb24','-f','rawvideo','-'],ctx,timeout=50)
    size=27*27*3
    return [sample(start+i/2,rgb[i*size:(i+1)*size]) for i in range(len(rgb)//size)]


def overlap(a,b,ctx,*,positions=False):
    # Fixed half-second grid. Count only distinct, ordered scenes at one offset.
    votes={};first={}
    for i,x in enumerate(a):
        if not x:continue
        ctx.check()
        for j,y in enumerate(b):
            if not y or distance(x,y)>8:continue
            if sum(abs(u-v) for u,v in zip(x[4],y[4]))>9*len(x[4]):continue
            chosen=votes.setdefault(i-j,[])
            if all(distance(x,old)>=8 for old in chosen):
                first.setdefault(i-j,(x[0],y[0]))
                chosen.append(x)
    valid=[(len(v),v[-1][0]-v[0][0],offset) for offset,v in votes.items()
           if len(v)>=3 and v[-1][0]-v[0][0]>=2]
    if not valid:return None
    offset=max(valid)[2]
    if positions:return first[offset]
    i=max(offset,0)
    while i<len(a) and i-offset<len(b):
        if a[i] and b[i-offset]:
            return round(a[i][0]-b[i-offset][0],2)
        i+=1
    return None
