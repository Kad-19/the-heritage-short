"""Stage 2: narration. One Gemini TTS call per shot, one wav per shot.

Two cached layers:
  outputs/narration/raw/<shot>-<key>.wav   what the model returned (key = text + style + voice + models)
  outputs/narration/<shot>-<pkey>.wav      after post-processing (pkey = key + post-processing version)

Post-processing exists because of a real failure (FAILURES.md F3): gemini-3.8-flash-tts sometimes reads the
English delivery instruction aloud before the Amharic line. The stripper finds the long pause that follows
the spoken instruction and keeps only what comes after it. Fixing it in post costs no quota; the free tier
allows only 10 TTS requests per model per day.

Editing one narration line changes one key: one TTS call, one wav.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .common import STAGE_VERSIONS, Ctx, ProviderError, record_cache_hit, sha, timed_call, write_json
from . import providers

POSTPROC_VERSION = 4
SEC_PER_CHAR = 0.13  # measured on the first 11 Amharic lines: 0.12-0.14 s per character after the cut


def key_for(ctx: Ctx, shot: dict) -> str:
    tts = ctx.storyboard["models"]["tts"]
    n = shot["narration"]
    return sha("narration", STAGE_VERSIONS["narration"], n["text"], n.get("style") or tts["style"], tts["voice"],
               tts["models"], ctx.mode)


def raw_path_for(ctx: Ctx, shot: dict) -> Path:
    return ctx.out / "narration" / "raw" / f"{shot['id']}-{key_for(ctx, shot)[:10]}.wav"


def path_for(ctx: Ctx, shot: dict) -> Path:
    return ctx.out / "narration" / f"{shot['id']}-{sha(key_for(ctx, shot), POSTPROC_VERSION)[:10]}.wav"


def speech_pauses(a: np.ndarray, rate: int, thresh: float = 0.015, merge: float = 0.35) -> list[tuple[float, float]]:
    """Return pauses as (start_s, length_s) between speech blocks."""
    win = max(1, int(rate * 0.02))
    e = np.sqrt(np.convolve(a ** 2, np.ones(win) / win, "same"))[::win]
    blocks, on, st = [], False, 0.0
    for i, v in enumerate(e):
        t = i * 0.02
        if v > thresh and not on:
            on, st = True, t
        elif v <= thresh and on:
            on = False
            blocks.append([st, t])
    if on:
        blocks.append([st, len(e) * 0.02])
    merged: list[list[float]] = []
    for b in blocks:
        if merged and b[0] - merged[-1][1] < merge:
            merged[-1][1] = b[1]
        else:
            merged.append(b)
    return [(merged[i][1], merged[i + 1][0] - merged[i][1]) for i in range(len(merged) - 1)]


def strip_spoken_instruction(pcm: bytes, rate: int, text: str = "", *, min_start: float = 3.0,
                             min_gap: float = 0.6) -> tuple[bytes, dict]:
    """If the audio starts with a spoken instruction, cut at the pause that leaves a clip closest to the
    expected length of the line (SEC_PER_CHAR per character).

    v1 picked the longest pause between 4 and 11 s; a longer instruction (test 1 fix, s06) ran past 11 s and
    left the instruction's tail in the clip. Choosing by expected length handles any instruction length.
    Guard: only cut when the clip is clearly longer than the line itself could be."""
    a = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    dur = a.size / rate
    expected = SEC_PER_CHAR * len(text.replace(" ", "")) if text else 4.0
    if text and dur < expected + 3.0:
        return pcm, {"cut": False, "reason": f"duration {dur:.1f}s fits the line (expected ~{expected:.1f}s)"}
    cands = [(s, g) for s, g in speech_pauses(a, rate) if s >= min_start and g >= min_gap and dur - (s + g) >= 1.0]
    if not cands:
        return pcm, {"cut": False}
    s, g = min(cands, key=lambda x: abs((dur - (x[0] + x[1])) - expected))
    cut = int(max(0.0, s + g - 0.08) * rate)
    return (a[cut:] * 32768).clip(-32768, 32767).astype("<i2").tobytes(), {
        "cut": True, "cut_at_s": round(s + g, 2), "pause_s": round(g, 2), "expected_s": round(expected, 1)}


def run(ctx: Ctx) -> dict[str, Path]:
    tts = ctx.storyboard["models"]["tts"]
    ctx.stage_dir("narration")
    out: dict[str, Path] = {}
    for shot in ctx.storyboard["shots"]:
        key = key_for(ctx, shot)
        raw, path = raw_path_for(ctx, shot), path_for(ctx, shot)
        if path.exists() and raw.exists() and "narration" not in ctx.force:
            record_cache_hit(ctx, stage="narration", shot=shot["id"], model=tts["models"][0], cache_key=key, output=path)
            out[shot["id"]] = path
            continue
        n = shot["narration"]
        style = n.get("style") or tts["style"]
        model_used = "cache"
        if raw.exists() and "narration" not in ctx.force:
            record_cache_hit(ctx, stage="narration", shot=shot["id"], model=tts["models"][0], cache_key=key, output=raw)
            pcm, rate = providers.read_wav_pcm(raw)
        elif ctx.offline:
            pcm, rate = providers.placeholder_tts(n["text"])
            ctx.record(stage="narration", shot=shot["id"], provider="offline", model="placeholder", status="ok",
                       cache_hit=False, latency_s=0.0, cache_key=key[:16])
            providers.write_wav(raw, pcm, rate)
            model_used = "placeholder"
        else:
            pcm = rate = None
            for model in tts["models"]:
                try:
                    pcm, rate = timed_call(ctx, stage="narration", shot=shot["id"], provider="gemini", model=model,
                                           params={"voice": tts["voice"], "style": style, "chars": len(n["text"]), "seed": None},
                                           cache_key=key,
                                           fn=lambda m=model: providers.gemini_tts(m, n["text"], voice=tts["voice"], style=style))
                    model_used = model
                    break
                except ProviderError as e:
                    ctx.log(f"  narration {shot['id']}: {model} failed ({str(e)[:140]}), trying next model")
            if pcm is None:
                raise RuntimeError(f"narration {shot['id']}: every TTS model failed; see runs.jsonl")
            pcm = providers.trim_silence(pcm, rate)
            providers.write_wav(raw, pcm, rate)
        info = {"cut": False}
        if not ctx.offline:
            pcm, info = strip_spoken_instruction(pcm, rate, n["text"])
        pcm = providers.trim_silence(pcm, rate)
        providers.write_wav(path, pcm, rate)
        write_json(path.with_suffix(".json"), {"raw": raw.name, "model": model_used, "postproc_version": POSTPROC_VERSION,
                                               "strip_instruction": info, "duration_s": round(providers.wav_duration(path), 2)})
        out[shot["id"]] = path
        ctx.log(f"  narration {shot['id']}: {providers.wav_duration(path):.2f}s (raw {providers.wav_duration(raw):.2f}s,"
                f" {'instruction cut at ' + str(info.get('cut_at_s')) + 's' if info.get('cut') else 'no cut'})")
    return out
