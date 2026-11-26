"""Stage 2: narration. One Gemini TTS call per shot, one wav per shot.

Cache key = narration text + delivery style + voice + model list. Editing one line rebuilds one wav.
"""
from __future__ import annotations

from pathlib import Path

from .common import STAGE_VERSIONS, Ctx, ProviderError, record_cache_hit, sha, timed_call
from . import providers


def key_for(ctx: Ctx, shot: dict) -> str:
    tts = ctx.storyboard["models"]["tts"]
    n = shot["narration"]
    return sha("narration", STAGE_VERSIONS["narration"], n["text"], n.get("style") or tts["style"], tts["voice"],
               tts["models"], ctx.mode)


def path_for(ctx: Ctx, shot: dict) -> Path:
    return ctx.out / "narration" / f"{shot['id']}-{key_for(ctx, shot)[:10]}.wav"


def run(ctx: Ctx) -> dict[str, Path]:
    tts = ctx.storyboard["models"]["tts"]
    ctx.stage_dir("narration")
    out: dict[str, Path] = {}
    for shot in ctx.storyboard["shots"]:
        key = key_for(ctx, shot)
        path = path_for(ctx, shot)
        if path.exists() and "narration" not in ctx.force:
            record_cache_hit(ctx, stage="narration", shot=shot["id"], model=tts["models"][0], cache_key=key, output=path)
            out[shot["id"]] = path
            continue
        n = shot["narration"]
        style = n.get("style") or tts["style"]
        if ctx.offline:
            pcm, rate = providers.placeholder_tts(n["text"])
            ctx.record(stage="narration", shot=shot["id"], provider="offline", model="placeholder", status="ok",
                       cache_hit=False, latency_s=0.0, cache_key=key[:16])
        else:
            pcm = rate = None
            for model in tts["models"]:
                try:
                    pcm, rate = timed_call(ctx, stage="narration", shot=shot["id"], provider="gemini", model=model,
                                           params={"voice": tts["voice"], "style": style, "chars": len(n["text"]), "seed": None},
                                           cache_key=key,
                                           fn=lambda m=model: providers.gemini_tts(m, n["text"], voice=tts["voice"], style=style))
                    break
                except ProviderError as e:
                    ctx.log(f"  narration {shot['id']}: {model} failed ({str(e)[:140]}), trying next model")
            if pcm is None:
                raise RuntimeError(f"narration {shot['id']}: every TTS model failed; see runs.jsonl")
        pcm = providers.trim_silence(pcm, rate)
        providers.write_wav(path, pcm, rate)
        out[shot["id"]] = path
        ctx.log(f"  narration {shot['id']}: {providers.wav_duration(path):.2f}s -> {path.name}")
    return out
