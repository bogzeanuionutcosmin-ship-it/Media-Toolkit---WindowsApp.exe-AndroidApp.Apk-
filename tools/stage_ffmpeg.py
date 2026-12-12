"""Copy a trusted local FFmpeg runtime for a private build, not redistribution."""
import argparse
import hashlib
from pathlib import Path
import shutil
import stat

TOOLS = ('ffmpeg.exe', 'ffprobe.exe', 'ffplay.exe')


def plain(path, directory=False):
    s = path.lstat()
    if (stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 0x400 or
            not (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))):
        raise ValueError(f'Unsupported redirected path: {path}')
    return s


def checksum(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def stage_runtime(source, destination):
    source, destination = Path(source).absolute(), Path(destination).absolute()
    for path in (source, *source.parents, destination.parent, *destination.parent.parents):
        plain(path, True)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    entries = [source / name for name in TOOLS]
    entries.extend(sorted(p for p in source.iterdir() if p.suffix.lower() == '.dll'))
    seen = set()
    for path in entries:
        info = plain(path)
        if not info.st_size or path.name.casefold() in seen:
            raise ValueError(f'Empty or duplicate runtime file: {path}')
        seen.add(path.name.casefold())
    destination.mkdir()
    try:
        for path in entries:
            before = checksum(path)
            target = destination / path.name
            shutil.copyfile(path, target)
            if checksum(target) != before or checksum(path) != before:
                raise ValueError(f'Runtime copy verification failed: {path}')
    except BaseException:
        shutil.rmtree(destination)
        raise
    return len(entries)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('destination')
    args = parser.parse_args()
    print(f'Staged {stage_runtime(args.source, args.destination)} runtime files')
