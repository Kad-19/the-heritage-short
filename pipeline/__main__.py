"""One command for the whole film:

    python -m pipeline run            # full film, both aspect ratios
    python -m pipeline run --radio    # radio cut: narration + score on black, with subtitles
    python -m pipeline run --offline  # no keys, no network: placeholders (used by the tests)
    python -m pipeline validate       # schema + semantic checks only
    python -m pipeline smoke          # call each provider once, log latency to runs.jsonl
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from .common import REPO_ROOT, Ctx, load_env, secret
from .validate import StoryboardError, load_storyboard


def _ctx(args) -> Ctx:
    root = Path(args.root).resolve() if args.root else REPO_ROOT
    load_env(root)
    sb = load_storyboard(root)  # validated before every run
    offline = args.offline or os.environ.get("HERITAGE_OFFLINE", "0") == "1"
    if not offline and not (secret("GEMINI_API_KEY") or secret("CLOUDFLARE_API_TOKEN")):
        print("No API keys found in .env: running in OFFLINE mode with placeholders (outputs-offline/).", flush=True)
        offline = True
    ctx = Ctx(root=root, storyboard=sb, offline=offline)
    ctx.force = set(filter(None, (args.force or "").split(",")))
    ctx.only = set(filter(None, (args.only or "").split(",")))
    return ctx


def cmd_run(args) -> int:
    from . import assemble, keyframes, music, narration, script, shots

    ctx = _ctx(args)
    t0 = time.time()
    print(f"run {ctx.run_id}  mode={ctx.mode}  shots={len(ctx.storyboard['shots'])}", flush=True)
    print("[1/6] script check", flush=True)
    if not args.skip_script:
        script.run(ctx)
    print("[2/6] narration", flush=True)
    narr = narration.run(ctx)
    tl, total = assemble.build_timeline(ctx, narr)
    kf = clips = None
    if not args.radio:
        print("[3/6] keyframes", flush=True)
        kf = keyframes.run(ctx)
        print("[4/6] moving shots", flush=True)
        clips = shots.run(ctx, kf)
    print("[5/6] music", flush=True)
    mpath, mmodel = music.run(ctx, tl, total)
    print("[6/6] assembly", flush=True)
    rep = assemble.run(ctx, narr=narr, keyframes=kf, clips=clips, music_path=mpath, music_model=mmodel, tl=tl,
                       total=total, radio=args.radio)
    print(f"done in {time.time() - t0:.1f}s -> {', '.join(rep['outputs'].values())}", flush=True)
    return 0


def cmd_validate(args) -> int:
    root = Path(args.root).resolve() if args.root else REPO_ROOT
    sb = load_storyboard(root)
    print(f"storyboard.json OK: {len(sb['shots'])} shots, {len(sb['characters'])} characters")
    return 0


def cmd_smoke(args) -> int:
    from .smoke import run as smoke

    ctx = _ctx(args)
    return smoke(ctx)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m pipeline")
    p.add_argument("--root", help="project root (default: this repository)")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the pipeline end to end")
    r.add_argument("--radio", action="store_true", help="radio cut only (no pictures)")
    r.add_argument("--offline", action="store_true", help="placeholders, no network")
    r.add_argument("--only", help="comma-separated shot ids allowed to make new model calls")
    r.add_argument("--force", help="comma-separated stages whose cache is ignored, e.g. narration,keyframes")
    r.add_argument("--skip-script", action="store_true", help="skip the back-translation check")
    r.set_defaults(fn=cmd_run)
    v = sub.add_parser("validate")
    v.set_defaults(fn=cmd_validate)
    s = sub.add_parser("smoke")
    s.add_argument("--offline", action="store_true")
    s.set_defaults(fn=cmd_smoke, force=None, only=None)
    v.set_defaults(offline=False)
    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except StoryboardError as e:
        print(str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
