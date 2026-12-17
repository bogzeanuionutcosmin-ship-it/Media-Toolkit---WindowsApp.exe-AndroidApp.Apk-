"""Sequential, same-workload measurements for the three resource profiles."""
import json
import os
from pathlib import Path
import sys
import tempfile
from time import monotonic

from .converter import direct_directory
from .files import publish_file, verified_presence
from .jobs import Cancelled, Context, PROFILES, runtime_profile
from .target_load import DEFAULT_DURATION, run_target_load


PROFILE_ORDER = tuple(PROFILES)
PROFILE_COUNT = len(PROFILE_ORDER)


def _validate_duration(duration):
    if type(duration) is not int or not 1 <= duration <= 60:
        raise ValueError('Durata fixture trebuie să fie între 1 și 60 secunde')


def _relative_speed(seconds, baseline):
    if not isinstance(seconds, (int, float)) or not isinstance(baseline, (int, float)):
        return None
    if seconds <= 0 or baseline <= 0:
        return None
    return round(baseline / seconds, 3)


def run_profile_comparison(output, ctx, *, duration=DEFAULT_DURATION):
    """Run the same generated Full HD workload sequentially under every profile.

    No user media, browser state, or network is accessed. Temporary per-profile
    reports and media are kept beside the requested output and removed after
    the aggregate report has been written.
    """
    _validate_duration(duration)
    ctx.check()
    output = Path(output).absolute()
    parent = direct_directory(output.parent)
    output = parent / output.name
    if verified_presence(output):
        raise FileExistsError(output)

    report = {
        'schema': 1,
        'ready': False,
        'status': 'not-run',
        'scope': 'sequential synthetic 1920x1080/30 H.264/AAC workload; no personal media',
        'duration': duration,
        'expected_frames_per_profile': 30 * duration,
        'profile_order': list(PROFILE_ORDER),
        'frozen': bool(getattr(sys, 'frozen', False)),
        'results': [],
        'summary': {},
        'foreground_playback_measured': False,
        'personal_media_read': False,
        'network_used': False,
    }

    with tempfile.TemporaryDirectory(prefix='.mt-profile-comparison-', dir=parent) as temp:
        temp = Path(temp)
        for index, name in enumerate(PROFILE_ORDER):
            ctx.check()
            ctx.progress(index * 2, PROFILE_COUNT * 2,
                         f'Comparație profiluri · {name}', force=True)
            profile_context = Context(
                ctx.cancel,
                lambda done, total, message, offset=index * 2: ctx.progress(
                    offset + done, PROFILE_COUNT * 2,
                    f'{name} · {message}', force=True
                ),
                runtime_profile(PROFILES[name]),
                adaptive=True,
            )
            started = monotonic()
            try:
                result = run_target_load(
                    temp / f'{name}.json', profile_context, duration=duration
                )
            except Cancelled:
                raise
            except Exception as error:
                result = {
                    'schema': 1,
                    'profile': name,
                    'ready': False,
                    'status': 'failed',
                    'error': f'{type(error).__name__}: {error}'[:1200],
                    'foreground_playback_measured': False,
                }
            result = dict(result)
            result.setdefault('profile', name)
            result['elapsed_seconds'] = round(monotonic() - started, 3)
            report['results'].append(result)
            ctx.progress((index + 1) * 2, PROFILE_COUNT * 2,
                         f'Comparație profiluri · {name}: {result.get("status", "unknown")}',
                         force=True)

    ctx.check()
    successful = [item for item in report['results'] if item.get('ready')]
    baseline = next((item for item in successful if item.get('profile') == 'Economic'), None)
    if baseline is not None:
        for item in report['results']:
            item['encode_speed_vs_economic'] = _relative_speed(
                item.get('encode_seconds'), baseline.get('encode_seconds')
            )

    timed = [item for item in successful
             if isinstance(item.get('elapsed_seconds'), (int, float))]
    encoded = [item for item in successful
               if isinstance(item.get('encode_seconds'), (int, float))
               and item['encode_seconds'] > 0]
    if timed:
        report['summary']['elapsed_seconds'] = {
            item['profile']: item['elapsed_seconds'] for item in timed
        }
    if encoded:
        fastest = min(encoded, key=lambda item: item['encode_seconds'])
        report['summary']['fastest_profile_by_encode_seconds'] = fastest['profile']
        report['summary']['encode_seconds'] = {
            item['profile']: item['encode_seconds'] for item in encoded
        }
    report['ready'] = len(successful) == PROFILE_COUNT
    report['status'] = 'pass' if report['ready'] else ('partial' if successful else 'failed')

    fd, temp_report = tempfile.mkstemp(
        prefix='.mt-profile-comparison-report-', suffix='.json', dir=parent
    )
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        ctx.check()
        publish_file(temp_report, output)
    finally:
        Path(temp_report).unlink(missing_ok=True)
    return report
