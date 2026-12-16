"""Small bounded image transforms for probable duplicate analysis.

All operations work on the existing 27x27 RGB thumbnails. No extra decode,
GPU, dependencies or full-resolution image allocations. Geometric evidence
must use one fixed transform for the entire temporal sequence.
"""
from functools import lru_cache
from .similarity import signature, bands, distance

SIDE=27
RGB_BYTES=SIDE*SIDE*3
ORIENTATIONS=('flip-h','flip-v','rotate-90','rotate-180','rotate-270','transpose','transverse')
CROPS={'Rapid':('crop-3',),'Medie':('crop-2','crop-3'),'Strict':('crop-2','crop-3','crop-4','crop-5','crop-offset-left','crop-offset-right','crop-offset-top','crop-offset-bottom')}


# Identical integer luminance calculation, with channel sums in native
# byte iteration instead of repeated Python pixel arithmetic. Keep the
# single floor division after all nine pixels; do not round per pixel.
_TILE_STARTS=tuple((y*3*SIDE+x*3)*3 for y in range(9) for x in range(9))
_ROW_BYTES=SIDE*3


def tile_luminance(rgb):
    gray=[]
    for j in _TILE_STARTS:
        tile=rgb[j:j+9]+rgb[j+_ROW_BYTES:j+_ROW_BYTES+9]+rgb[j+2*_ROW_BYTES:j+2*_ROW_BYTES+9]
        gray.append((77*sum(tile[::3])+150*sum(tile[1::3])+29*sum(tile[2::3]))//(9*256))
    return gray


def sample(t,rgb):
    if len(rgb)!=RGB_BYTES:return None
    s=signature(tile_luminance(rgb))
    return (t,*s,rgb) if s is not None else None


@lru_cache(maxsize=7)
def orientation_map(name):
    n=SIDE-1
    functions={'flip-h':lambda x,y:(n-x,y),'flip-v':lambda x,y:(x,n-y),
               'rotate-90':lambda x,y:(y,n-x),'rotate-180':lambda x,y:(n-x,n-y),
               'rotate-270':lambda x,y:(n-y,x),'transpose':lambda x,y:(y,x),
               'transverse':lambda x,y:(n-y,n-x)}
    transform=functions[name]
    return tuple((sy*SIDE+sx)*3 for y in range(SIDE) for x in range(SIDE)
                 for sx,sy in (transform(x,y),))


@lru_cache(maxsize=8)
def crop_map(margin, dx=0, dy=0):
    # Bilinear center sampling: maps destination pixel centers to the inner
    # square of the existing thumbnail. Fixed-point weights, bounded cache.
    scale=SIDE-2*margin
    coords=[]
    for y in range(SIDE):
        for x in range(SIDE):
            sx=margin+dx+(x+.5)*scale/SIDE-.5
            sy=margin+dy+(y+.5)*scale/SIDE-.5
            x0,y0=int(sx),int(sy)
            fx,fy=round((sx-x0)*256),round((sy-y0)*256)
            p=(y0*SIDE+x0)*3
            coords.append((p,(256-fx)*(256-fy),fx*(256-fy),(256-fx)*fy,fx*fy))
    return tuple(coords)


def transform_rgb(rgb,name):
    if name in ORIENTATIONS:
        return b''.join(rgb[p:p+3] for p in orientation_map(name))
    if name.startswith('crop-'):
        out=bytearray(RGB_BYTES)
        if name.startswith('crop-offset-'):
            offsets={'left':(-2,0),'right':(2,0),'top':(0,-2),'bottom':(0,2)}
            mapping=crop_map(3,*offsets[name[12:]])
        else:
            mapping=crop_map(int(name[5:]))
        for i,(p,a,b,c,d) in enumerate(mapping):
            for channel in range(3):
                j=p+channel
                out[i*3+channel]=(rgb[j]*a+rgb[j+3]*b+rgb[j+SIDE*3]*c+rgb[j+SIDE*3+3]*d+32768)//65536
        return bytes(out)
    raise ValueError('Transformare necunoscută')


def sequence(samples,name,ctx=None):
    out=[]
    for t,_,_,_,rgb in samples:
        if ctx:ctx.check()
        transformed=sample(t,transform_rgb(rgb,name))
        if transformed is not None:out.append(transformed)
    return out


def paired_keys(samples):
    """Two separated 16-bit bands per key limit accidental index collisions."""
    keys=set()
    for _,h,_,_,_ in samples:
        values=[value for _,value in bands(h)]
        for i in range(8):
            keys.add((i,(values[i]<<16)|values[(i+3)%8]))
    return keys


def plain_keys(samples):
    return {key for _,h,_,_,_ in samples for key in bands(h)}


def variants(samples,level,ctx):
    return {name:sequence(samples,name,ctx) for name in (*ORIENTATIONS,*CROPS[level])}


@lru_cache(maxsize=4)
def outside_corner(corner):
    # Only a small 7x7 corner (6.7% of the image) may be ignored.
    left=corner in ('top-left','bottom-left')
    top=corner in ('top-left','top-right')
    return tuple((y*SIDE+x)*3+c for y in range(SIDE) for x in range(SIDE)
                 if not ((x<7 if left else x>=SIDE-7) and (y<7 if top else y>=SIDE-7))
                 for c in range(3))


CORNERS=('top-left','top-right','bottom-left','bottom-right')


def corner_match(a,b,corner):
    # A corner-local change can be a watermark OR a different real object.
    # This gate is evidence for review only, never automatic promotion.
    if distance(a,b)>28:return False
    indices=outside_corner(corner);left,right=a[4],b[4]
    return sum(abs(left[i]-right[i]) for i in indices)<=5*len(indices)


def coarse_rgb_error(a,b):
    # Compare one average RGB value per 3x3 tile, tolerant of interpolation
    # after cropping. Still require the detailed RGB gate independently.
    left,right=a[4],b[4]
    diff=0
    for y in range(0,SIDE,3):
        for x in range(0,SIDE,3):
            for c in range(3):
                delta=0
                for dy in range(3):
                    for dx in range(3):
                        i=((y+dy)*SIDE+x+dx)*3+c
                        delta+=left[i]-right[i]
                diff+=abs(delta)
    return diff/RGB_BYTES


def color_shift_match(a,b):
    # Uniform RGB adjustment (brightness or color cast); review only.
    if (a[1]^b[1]).bit_count()>14:return False
    left,right=a[4],b[4]
    offsets=[sum(left[i]-right[i] for i in range(c,RGB_BYTES,3))//(SIDE*SIDE) for c in range(3)]
    if not any(abs(v)>=3 for v in offsets) or any(abs(v)>40 for v in offsets):return False
    return sum(abs(left[i]-right[i]-offsets[i%3]) for i in range(RGB_BYTES))<=6*RGB_BYTES


@lru_cache(maxsize=4)
def corner_pixels(corner):
    if corner not in CORNERS:
        raise ValueError('Unknown corner')
    left=corner in ('top-left','bottom-left')
    top=corner in ('top-left','top-right')
    xs=range(7) if left else range(SIDE-7,SIDE)
    ys=range(7) if top else range(SIDE-7,SIDE)
    return tuple((y*SIDE+x)*3 for y in ys for x in xs)


def masked_corner_keys(samples, level, ctx):
    """Extra review-only retrieval keys, no new decode or full image buffers.

    The same fixed corner is neutralized on both sides. A hit is not proof
    that the difference is a watermark (it may be real content).
    """
    if level not in ('Medie','Strict'):
        return {}
    result={}
    for corner in CORNERS:
        keys=set()
        offsets=corner_pixels(corner)
        for t,_,_,_,rgb in samples:
            ctx.check()
            masked=bytearray(rgb)
            for i in offsets:
                masked[i:i+3]=b'\x80\x80\x80'
            frame=sample(t,bytes(masked))
            if frame is not None:
                keys.update(paired_keys([frame]))
        result['review-corner-'+corner]=keys
    return result
