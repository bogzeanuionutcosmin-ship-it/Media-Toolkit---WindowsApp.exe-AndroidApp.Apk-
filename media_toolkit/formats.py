"""Fast signature detection; malformed/unknown inputs are not called corrupted."""
from pathlib import Path
from .engine import probe


def detect_format(path,ctx):
    p=Path(path);ctx.check()
    with p.open('rb') as f:header=f.read(4096)
    ext=p.suffix.lower().lstrip('.')
    if header.startswith(b'\xff\xd8\xff'):return 'JPG'
    if header.startswith(b'\x89PNG\r\n\x1a\n'):return 'PNG'
    if header.startswith((b'GIF87a',b'GIF89a')):return 'GIF'
    if header.startswith(b'BM'):return 'BMP'
    if header.startswith((b'II*\x00',b'MM\x00*')):return 'TIFF'
    if header.startswith(b'RIFF') and len(header)>=12:
        if header[8:12]==b'WEBP':return 'WEBP'
        if header[8:12]==b'AVI ':return 'AVI'
    if len(header)>=12 and header[4:8]==b'ftyp':
        brand=header[8:12]
        if brand==b'qt  ':return 'MOV'
        if brand in (b'avif',b'avis'):return 'AVIF'
        if brand in (b'heic',b'heix',b'hevc',b'hevx',b'mif1',b'msf1'):return 'HEIC'
        if brand[:3] in (b'3gp',b'3g2'):return '3GP'
        return 'MP4'
    if header.startswith(b'\x1a\x45\xdf\xa3'):
        if b'webm' in header:return 'WEBM'
        if b'matroska' in header:return 'MKV'
    if header.startswith(b'FLV'):return 'FLV'
    if header.startswith(b'OggS'):return 'OGV'
    if header.startswith(b'\x30\x26\xb2\x75\x8e\x66\xcf\x11'):return 'WMV'
    # Ambiguous and rarer containers fall back to actual demuxer detection.
    data=probe(p,ctx);names=(data['format'] or '').split(',');codec=data['codec']
    image={'mjpeg':'JPG','png':'PNG','gif':'GIF','webp':'WEBP','bmp':'BMP','tiff':'TIFF','jpegxl':'JXL'}
    if any(n.endswith('_pipe') or n in ('image2','image2pipe') for n in names):return image.get(codec)
    groups={'avi':'AVI','matroska':'WEBM' if ext=='webm' else 'MKV','mov':'MOV' if ext=='mov' else 'MP4','mpegts':'TS','mpeg':'MPG','asf':'WMV','flv':'FLV','ogg':'OGV','rm':'RM','mxf':'MXF'}
    for name in names:
        if name in groups:return groups[name]
    return None
