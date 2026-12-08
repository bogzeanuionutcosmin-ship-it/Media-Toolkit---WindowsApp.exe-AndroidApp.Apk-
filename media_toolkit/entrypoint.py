"""Shared source/frozen command dispatcher."""
import sys


def main(args=None):
    args=list(sys.argv[1:] if args is None else args)
    if not args:
        from .ui import main as gui
        gui();return 0
    if len(args)==3 and args[0]=='--thumbnail-probe':
        from .thumbnail import child_probe
        child_probe(args[1],args[2]);return 0
    if len(args) in (2,3) and args[0]=='--doctor':
        from threading import Event
        from .jobs import Context,PROFILES
        from .diagnostics import run_diagnostics
        profile=args[2] if len(args)==3 else 'Economic'
        if profile not in PROFILES:return 2
        try:
            report=run_diagnostics(args[1],Context(Event(),lambda *_:None,PROFILES[profile]))
            return 0 if report['ready'] else 2
        except Exception as e:
            if sys.stderr is not None:print(str(e),file=sys.stderr)
            return 2
    return 2
