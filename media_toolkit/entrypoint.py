"""Shared source/frozen command dispatcher."""
import sys


def main(args=None):
    import sys
    if (sys.argv[1:] if args is None else args)==['--verify-video-session']:
        from .decode_session import Session
        import av
        return 0 if av.filter.Graph() and Session else 1
    args=list(sys.argv[1:] if args is None else args)
    if args==['--check-photo-models']:
        from .photo_search import Faces,np
        models=Faces()
        models.detector.detect(np.zeros((480,480,3),np.uint8))
        vector=models.encoder.feature(np.zeros((112,112,3),np.uint8))
        return 0 if vector.size==128 else 2
    if not args:
        if getattr(sys,'frozen',False):
            import os
            # Resolve bundled Tk data relative to the application on restricted Windows profiles.
            base=os.path.dirname(sys.executable)
            if os.path.samefile(base,os.getcwd()):
                for key,folder in [('TCL_LIBRARY','_tcl_data'),('TK_LIBRARY','_tk_data')]:
                    os.environ[key]=os.path.relpath(os.path.join(sys._MEIPASS,folder),base)
        from .ui import main as gui
        gui();return 0
    if len(args)==4 and args[0]=='--assemble-private' and getattr(sys,'frozen',False):
        from pathlib import Path
        from .private_bundle import assemble
        try:
            assemble(Path(sys.executable).parent,*args[1:])
            return 0
        except Exception as e:
            if sys.stderr is not None:print(str(e),file=sys.stderr)
            return 2
    if len(args)==2 and args[0] in ('--verify-package','--verify-package-strict'):
        from .package_verify import verify_package
        try:
            count=verify_package(args[1],strict=args[0]=='--verify-package-strict')
            if sys.stdout is not None:print(f'Package integrity PASS: {count} declared files'+(' (strict inventory)' if args[0]=='--verify-package-strict' else ''))
            return 0
        except Exception as e:
            if sys.stderr is not None:print(str(e),file=sys.stderr)
            return 2
    if len(args)==2 and args[0]=='--thumbnail-worker':
        from .shell_session import serve
        return serve(args[1])
    if len(args)==3 and args[0]=='--thumbnail-probe':
        from .thumbnail import child_probe
        child_probe(args[1],args[2]);return 0
    if len(args) in (2,3) and args[0]=='--compare-profiles':
        from threading import Event
        from .jobs import Context,PROFILES
        from .profile_comparison import run_profile_comparison
        try:
            try:
                duration=int(args[2]) if len(args)==3 else None
            except ValueError:
                raise ValueError('Durata trebuie exprimată în secunde întregi, între 1 și 60.') from None
            def progress(done,total,message):
                if sys.stdout is not None:
                    print(f'[{done}/{total}] {message}',flush=True)
            ctx=Context(Event(),progress,PROFILES['Echilibrat'])
            if duration is None:
                report=run_profile_comparison(args[1],ctx)
            else:
                report=run_profile_comparison(args[1],ctx,duration=duration)
            if sys.stdout is not None:
                print(f"Comparație {report['status']}; raport: {args[1]}",flush=True)
            return 0 if report['ready'] else 2
        except Exception as e:
            if sys.stderr is not None:print(str(e),file=sys.stderr)
            return 2
    if len(args) in (2,3) and args[0] in ('--doctor','--acceptance','--target-load'):
        from threading import Event
        from .jobs import Context,PROFILES,runtime_profile
        from .diagnostics import run_diagnostics
        profile=args[2] if len(args)==3 else 'Economic'
        if profile not in PROFILES:return 2
        try:
            if args[0]=='--acceptance':
                from .acceptance import run_acceptance
                action=run_acceptance
            elif args[0]=='--target-load':
                from .target_load import run_target_load
                action=run_target_load
            else:action=run_diagnostics
            report=action(args[1],Context(Event(),lambda *_:None,runtime_profile(PROFILES[profile]),adaptive=True))
            return 0 if report['ready'] else 2
        except Exception as e:
            if sys.stderr is not None:print(str(e),file=sys.stderr)
            return 2
    return 2
