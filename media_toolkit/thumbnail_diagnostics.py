"""Read-only, bounded MP4 hints for the thumbnail CSV. Never a health verdict."""
from pathlib import Path
import os
import stat

_MAX_BOXES = 64
_PREFIX = 16 * 1024
_START = {b'ftyp', b'free', b'wide', b'moov', b'mdat', b'skip', b'styp', b'moof'}


def _inspect(stream, size):
    if size == 0:
        return 'Fișier gol.'
    hints = []
    pos = 0
    seen = set()
    for _ in range(_MAX_BOXES):
        stream.seek(pos)
        raw = stream.read(8)
        if pos == 0 and raw[4:] not in _START:
            if size < _PREFIX + 8:
                return 'Antet MP4 nerecunoscut.'
            stream.seek(_PREFIX)
            raw = stream.read(8)
            if raw[4:] != b'ftyp':
                return 'Antet MP4 nerecunoscut.'
            pos = _PREFIX
            hints.append('Antet MP4 la 16 KiB.')
        if len(raw) != 8:
            hints.append('Antet de bloc incomplet.')
            break
        kind = raw[4:]
        length = int.from_bytes(raw[:4], 'big')
        header = 8
        if length == 1:
            extra = stream.read(8)
            if len(extra) != 8:
                hints.append('Antet extins incomplet.')
                break
            length = int.from_bytes(extra, 'big')
            header = 16
        elif length == 0:
            length = size - pos
        if length < header:
            hints.append('Lungime de bloc nevalidă.')
            break
        if length > size - pos:
            name = 'mdat' if kind == b'mdat' else 'MP4'
            hints.append(f'Bloc {name} trunchiat conform lungimii declarate.')
            break
        seen.add(kind)
        pos += length
        if pos == size:
            # Only infer absence after reading every top-level header. A media
            # segment can legitimately depend on a separate initialization file.
            if b'mdat' in seen and not seen.intersection({b'moov', b'moof', b'styp', b'meta'}):
                hints.append('Index moov negăsit.')
            break
    else:
        hints.append('Verificare parțială a structurii MP4.')
    return ' '.join(hints)


def explain_missing(path):
    """Return a short optional diagnostic without opening links or writing data."""
    path = Path(path)
    if path.suffix.lower() not in ('.mp4', '.m4v'):
        return ''
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return ''
        with path.open('rb', buffering=0) as stream:
            return _inspect(stream, os.fstat(stream.fileno()).st_size)
    except OSError:
        return 'Structura MP4 nu a putut fi verificată.'
