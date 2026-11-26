"""Stage 4: moving shots.

Primary: Wan 2.2 TI2V-5B image-to-video, run as a batch job on a free Kaggle T4 (see kaggle/ and
pipeline/kaggle_job.py). Clips are content-addressed by keyframe hash + motion prompt + video settings,
so a changed keyframe or motion prompt needs a new clip and nothing else does.

Cheap fallback: a Ken Burns move over the keyframe, rendered in the assembly stage from the `camera` field.
A missing clip is never an error; it is logged as a fallback.
"""
from __future__ import annotations

from pathlib import Path

from .common import STAGE_VERSIONS, Ctx, file_sha, record_cache_hit, rel, sha, write_json


def key_for(ctx: Ctx, shot: dict, keyframe: Path) -> str:
    return sha("shot", STAGE_VERSIONS["shots"], file_sha(keyframe), shot["motion_prompt"], shot["seed"],
               ctx.storyboard["models"].get("video", {}))


def run(ctx: Ctx, keyframes: dict[str, Path]) -> dict[str, Path | None]:
    d = ctx.stage_dir("shots")
    video = ctx.storyboard["models"].get("video", {})
    out: dict[str, Path | None] = {}
    jobs = []
    for shot in ctx.storyboard["shots"]:
        kf = keyframes[shot["id"]]
        if not shot.get("use_video") or kf.name.endswith("-fallback.png") or ctx.offline:
            out[shot["id"]] = None
            continue
        key = key_for(ctx, shot, kf)
        clip = d / f"{shot['id']}-{key[:10]}.mp4"
        if clip.exists():
            record_cache_hit(ctx, stage="shots", shot=shot["id"], model=video.get("model", "wan2.2"), cache_key=key, output=clip)
            out[shot["id"]] = clip
            continue
        jobs.append({"shot": shot["id"], "key": key[:10], "keyframe": rel(ctx, kf), "prompt": shot["motion_prompt"],
                     "seed": shot["seed"], "out": f"{shot['id']}-{key[:10]}.mp4", **video})
        ctx.record(stage="shots", shot=shot["id"], provider="local", model="ken_burns", status="fallback",
                   cache_hit=False, latency_s=0.0, cache_key=key[:16],
                   error="no Wan clip for this keyframe yet; queued in outputs/shots/jobs.json")
        out[shot["id"]] = None
    write_json(d / "jobs.json", {"pending": jobs})
    if jobs:
        ctx.log(f"  shots: {len(jobs)} clip(s) queued for Wan 2.2 in outputs/shots/jobs.json (Ken Burns used meanwhile)")
    return out
