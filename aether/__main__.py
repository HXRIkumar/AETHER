"""Command line for AETHER's local review and Colab benchmark."""
import argparse
import subprocess
import sys

from .benchmark import CLI, MODES, benchmark, scene_spec
from .media import SCENES, prepare


def scene_key(value):
    if value not in SCENES and value != "all":
        raise argparse.ArgumentTypeError(f"Choose one of {', '.join(SCENES)}, or all")
    return value


def main():
    parser = argparse.ArgumentParser(prog="aether")
    commands = parser.add_subparsers(dest="action",required=True)
    commands.add_parser("doctor")
    commands.add_parser("summarize")
    commands.add_parser("demo")
    audit = commands.add_parser("audit")
    audit.add_argument("run")
    for name in ("prepare","replay"):
        action = commands.add_parser(name)
        action.add_argument("scenes",nargs="*",type=scene_key,metavar="SCENE")
    gpu = commands.add_parser("benchmark")
    gpu.add_argument("--scene",choices=tuple(SCENES),required=True)
    gpu.add_argument("--frames",type=int)
    gpu.add_argument("--budget",type=int,default=2)
    gpu.add_argument("--threshold",type=float,default=.28)
    gpu.add_argument("--modes",nargs="+",choices=MODES,default=MODES)
    gpu.add_argument("--dry-run",action="store_true")
    gpu.add_argument("--repeat",action="store_true")
    server = commands.add_parser("dashboard")
    server.add_argument("--port",type=int,default=8765)
    server.add_argument("--open",action="store_true")
    args = parser.parse_args()
    if args.action == "doctor":
        for key in SCENES:
            spec = scene_spec(key)
            print(f"{key}: {spec['total']} frames, {spec['width']} × {spec['height']} at {spec['fps']} fps")
        if CLI.exists():
            subprocess.run([str(CLI),"usage"],stdin=subprocess.DEVNULL,timeout=30,check=True)
        else:
            print("Open Connect Colab.command to install the CLI")
    elif args.action == "prepare":
        keys = tuple(SCENES) if not args.scenes or "all" in args.scenes else args.scenes
        for key in keys:
            prepare(key)
    elif args.action == "summarize":
        from .dashboard import summarize
        result = summarize()
        if not result:
            sys.exit("No full benchmarks to summarize.")
        for row in result:
            print(f"{row['scene']:9} {row['mode']:9} {row['calls']:>5} calls   "
                  f"{row['fps']:>6.2f} FPS   IDF1 {row['idf1']:.2%}")
    elif args.action == "audit":
        from .audit import verify
        verify(args.run)
    elif args.action == "demo":
        from .demo import record
        record()
    elif args.action == "replay":
        from .replay import replay
        keys = tuple(SCENES) if not args.scenes or "all" in args.scenes else args.scenes
        for key in keys:
            replay(key)
    elif args.action == "benchmark":
        spec = scene_spec(args.scene,args.frames,args.budget,args.threshold)
        benchmark(spec,tuple(dict.fromkeys(args.modes)),dry_run=args.dry_run,repeat=args.repeat)
    elif args.action == "dashboard":
        from .dashboard import serve
        serve(args.port,args.open)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f"AETHER: {exc}")
