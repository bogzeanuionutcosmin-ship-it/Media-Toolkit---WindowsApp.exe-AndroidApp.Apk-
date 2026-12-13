"""Developer-only synthetic super-resolution benchmark.

No media inputs, downloads, app integration or network-isolation claim.
Run only in an isolated development environment with audited dependencies.
"""
import argparse
import hashlib
import hmac
import json
import math
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from time import perf_counter

MAX_MODEL_BYTES = 32 * 1024 * 1024
SCALES = (2, 3, 4)
ALGORITHMS = ('espcn', 'fsrcnn')


def _plain(path, directory=False):
    st = path.lstat()
    if (stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400 or
            not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))):
        raise ValueError('Redirected or invalid model path')
    return st


def checked_model(path, expected_sha256):
    """Read only explicitly named, hash-pinned local candidate bytes.

    The expected hash must come from independently reviewed provenance, not
    a manifest supplied alongside an untrusted file. Hash is not a safety audit.
    """
    if not isinstance(expected_sha256, str) or not re.fullmatch('[0-9a-f]{64}', expected_sha256):
        raise ValueError('Expected SHA-256 must be 64 lowercase hex characters')
    path = Path(path).absolute()
    if path.suffix.lower() != '.pb':
        raise ValueError('Only frozen TensorFlow graph candidates are supported')
    for parent in path.parents:
        _plain(parent, True)
    before = _plain(path)
    if not 0 < before.st_size <= MAX_MODEL_BYTES:
        raise ValueError('Candidate exceeds the lightweight benchmark size limit')
    with path.open('rb') as stream:
        raw = stream.read(MAX_MODEL_BYTES + 1)
    after = _plain(path)
    fields = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    if (fields(before) != fields(after) or len(raw) != before.st_size or
            not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha256)):
        raise ValueError('Candidate content differs from expected hash')
    return raw


def psnr(reference, result):
    if not reference or len(reference) != len(result):
        raise ValueError('Invalid image dimensions')
    mse = sum((a-b)**2 for a,b in zip(reference,result)) / len(reference)
    # JSON-safe null for identical images (infinite PSNR).
    return None if mse == 0 else 10 * math.log10(255**2 / mse)


def synthetic_images(np, scale):
    """Three deterministic patterns, no filesystem input or random downloads."""
    size = 96 * scale
    y,x = np.indices((size,size), dtype=np.int32)
    return (
        ('edges', np.stack(((x//12%2)*210+20, (y//18%2)*180+35, ((x+y)//24%2)*180+40),axis=-1).astype(np.uint8)),
        ('texture', np.stack(((x*13+y*3)%256,(x*x+y*5)%256,(x*7+y*y)%256),axis=-1).astype(np.uint8)),
        ('gradient', np.stack((x*255//(size-1),y*255//(size-1),((x+y)*255//(2*size-2))),axis=-1).astype(np.uint8)),
    )


def benchmark(cv, np, algorithm, scale, raw, threads):
    if algorithm not in ALGORITHMS or scale not in SCALES or not 1 <= threads <= 8:
        raise ValueError('Invalid benchmark configuration')
    cv.setNumThreads(threads)
    cv.ocl.setUseOpenCL(False)
    rows = []
    with TemporaryDirectory(prefix='media-ai-synthetic-') as tmp:
        sr = None
        if raw is not None:
            if not hasattr(cv,'dnn_superres'):
                raise RuntimeError('OpenCV contrib dnn_superres is unavailable')
            candidate = Path(tmp)/'candidate.pb'
            candidate.write_bytes(raw)
            sr = cv.dnn_superres.DnnSuperResImpl_create()
            sr.readModel(str(candidate))
            sr.setModel(algorithm,scale)
            sr.setPreferableBackend(cv.dnn.DNN_BACKEND_OPENCV)
            sr.setPreferableTarget(cv.dnn.DNN_TARGET_CPU)
        for name,reference in synthetic_images(np,scale):
            height,width = reference.shape[:2]
            reduced = cv.resize(reference,(width//scale,height//scale),interpolation=cv.INTER_AREA)
            start = perf_counter()
            baseline = cv.resize(reduced,(width,height),interpolation=cv.INTER_CUBIC)
            baseline_seconds = perf_counter()-start
            row = {'fixture':name,'width':width,'height':height,
                   'bicubic_psnr_db':psnr(reference.tobytes(),baseline.tobytes()),
                   'bicubic_seconds':round(baseline_seconds,6)}
            if sr is not None:
                start = perf_counter()
                enhanced = sr.upsample(reduced)
                inference = perf_counter()-start
                if enhanced.shape != reference.shape or enhanced.dtype != np.uint8:
                    raise RuntimeError('Unexpected candidate output shape/type')
                row.update(candidate_psnr_db=psnr(reference.tobytes(),enhanced.tobytes()),
                           candidate_seconds=round(inference,6))
            rows.append(row)
    return {'scope':'synthetic-development-only','model_executed':raw is not None,
            'opencv':cv.__version__,'threads_requested':threads,'scale':scale,
            'algorithm':algorithm if raw is not None else 'bicubic-only',
            'network_isolation_verified':False,'production_enabled':False,'results':rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--algorithm',choices=ALGORITHMS,default='espcn')
    parser.add_argument('--scale',type=int,choices=SCALES,default=2)
    parser.add_argument('--threads',type=int,choices=range(1,9),default=1)
    parser.add_argument('--model',type=Path)
    parser.add_argument('--sha256')
    args=parser.parse_args()
    if (args.model is None) != (args.sha256 is None):
        parser.error('Model and independently reviewed SHA-256 must be supplied together')
    raw=checked_model(args.model,args.sha256) if args.model is not None else None
    # Deliberately optional; never install/download dependencies from this script.
    import cv2
    import numpy as np
    report=benchmark(cv2,np,args.algorithm,args.scale,raw,args.threads)
    if raw is not None:
        report['model_sha256']=args.sha256
    print(json.dumps(report,indent=2,allow_nan=False))


if __name__ == '__main__':
    main()
