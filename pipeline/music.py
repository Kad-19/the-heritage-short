"""Stage 5: music.

Provider order (storyboard music.provider = "auto"):
  1. ACE-Step 1.5 candidate chosen in storyboard music.chosen_candidate (generated on Kaggle, see kaggle/),
  2. a procedural score composed in code: tizita-major pentatonic krar-like plucks over a low drone,
     shaped by the storyboard music cues and the real shot timeline. Not AI; deterministic from the seed.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from .common import STAGE_VERSIONS, Ctx, record_cache_hit, sha, write_json

SR = 48000
# Tizita major (a pentatonic Ethiopian qenet): C D E G A
TIZITA = [0, 2, 4, 7, 9]
BASE_MIDI = {"C": 60, "D": 62, "E": 64, "F": 65, "G": 67, "A": 69, "B": 71}


def _freq(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _pluck(freq: float, dur: float, amp: float, rng: np.random.Generator) -> np.ndarray:
    """Krar-like pluck: a few slightly inharmonic partials with fast attack and exponential decay."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    sig = np.zeros(n)
    for k, (rel_amp, decay) in enumerate([(1.0, 2.2), (0.5, 3.0), (0.28, 4.2), (0.15, 5.5), (0.08, 7.0)], start=1):
        f = freq * k * (1 + 0.0007 * k * k)
        sig += rel_amp * np.exp(-decay * t) * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28))
    attack = np.minimum(1, t / 0.004)
    return amp * sig * attack


def _drone(total: float, root_midi: int, env: np.ndarray) -> np.ndarray:
    n = int(total * SR)
    t = np.arange(n) / SR
    f1, f2 = _freq(root_midi - 24), _freq(root_midi - 17)
    lfo = 0.75 + 0.25 * np.sin(2 * np.pi * 0.07 * t)
    sig = (np.sin(2 * np.pi * f1 * t) + 0.6 * np.sin(2 * np.pi * f2 * t) + 0.25 * np.sin(2 * np.pi * 2 * f1 * t + 1.0)
           + 0.12 * np.sin(2 * np.pi * 3 * f2 * t + 2.0))
    return 0.08 * sig * lfo * env


def _section_profile(sb: dict, timeline: list[dict], total: float) -> tuple[np.ndarray, list[tuple[float, float, float]]]:
    """Per-sample pad envelope and (start, end, density) pluck sections from the music cues."""
    starts = {s["id"]: s["start"] for s in timeline}
    cue_density = {
        "s01": (0.35, 0.0), "s04": (0.6, 1.0), "s08": (0.18, 0.25), "s09": (0.55, 0.9), "s11": (0.3, 0.7),
    }
    cues = sorted(((starts.get(c["at_shot"], 0.0), c["at_shot"]) for c in sb["music"].get("cues", [])))
    if not cues:
        cues = [(0.0, "s01")]
    bounds = []
    for i, (st, sid) in enumerate(cues):
        en = cues[i + 1][0] if i + 1 < len(cues) else total
        dens, pad = cue_density.get(sid, (0.4, 0.6))
        bounds.append((st, en, dens, pad))
    n = int(total * SR)
    env = np.zeros(n)
    for st, en, _d, pad in bounds:
        env[int(st * SR):int(en * SR)] = pad
    # smooth the pad envelope over ~2 s so sections breathe instead of switching
    k = int(2.0 * SR) // 64
    small = env[::64]
    small = np.convolve(small, np.ones(k) / k, mode="same")
    env = np.interp(np.arange(n), np.arange(small.size) * 64, small)
    fade = np.minimum(1, np.minimum(np.arange(n) / (2.5 * SR), (n - np.arange(n)) / (4.0 * SR)))
    return env * fade, [(st, en, d) for st, en, d, _ in bounds]


def compose(sb: dict, timeline: list[dict], total: float) -> np.ndarray:
    m = sb["music"]
    rng = np.random.default_rng(m["seed"])
    root = BASE_MIDI.get(m["key"].split()[0][0].upper(), 60)
    beat = 60.0 / m["bpm"]
    pad_env, sections = _section_profile(sb, timeline, total)
    out = np.zeros(int(total * SR) + SR * 4)
    out[: pad_env.size] += _drone(total, root, pad_env)

    scale = [root + o + 12 * octv for octv in (-1, 0) for o in TIZITA]
    # the theme: a falling tizita phrase that returns at s09
    theme = [4, 3, 2, 0, 1, 2, 4, 6]  # indexes into `scale`
    t = 0.6
    theme_starts = [0.6] + [x["start"] for x in timeline if x["id"] == "s09"]
    while t < total - 3.0:
        sec = next((s for s in sections if s[0] <= t < s[1]), sections[-1])
        dens = sec[2]
        in_theme = next((ts for ts in theme_starts if ts <= t < ts + len(theme) * beat * 2), None)
        if in_theme is not None:
            idx = theme[int((t - in_theme) / (beat * 2)) % len(theme)]
            note = scale[idx]
            amp = 0.20
        elif rng.random() < dens:
            note = scale[rng.integers(0, len(scale))]
            amp = 0.10 + 0.08 * rng.random()
        else:
            t += beat
            continue
        p = _pluck(_freq(note), 3.5, amp, rng)
        i = int(t * SR)
        out[i:i + p.size] += p[: max(0, out.size - i)]
        if rng.random() < 0.25 and in_theme is None:  # occasional fifth below, krar-style double stop
            q = _pluck(_freq(note - 5), 3.0, amp * 0.5, rng)
            out[i:i + q.size] += q[: max(0, out.size - i)]
        t += beat * (2 if in_theme is not None else rng.choice([1, 1, 2]))
    # final resolution on the home note
    end_t = max(0.0, total - 4.5)
    p = _pluck(_freq(root), 4.0, 0.22, rng)
    i = int(end_t * SR)
    out[i:i + p.size] += p[: max(0, out.size - i)]
    out = out[: int(total * SR)]
    # simple stereo: a slightly delayed copy on the right for width
    d = int(0.011 * SR)
    right = np.concatenate([np.zeros(d), out[:-d]]) * 0.9 + out * 0.1
    stereo = np.stack([out, right], axis=1)
    peak = np.max(np.abs(stereo)) or 1.0
    return stereo / peak * 0.7


def _write_stereo(path: Path, a: np.ndarray) -> None:
    pcm = (np.clip(a, -1, 1) * 32767).astype("<i2")
    tmp = path.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    tmp.replace(path)


def run(ctx: Ctx, timeline: list[dict], total: float) -> tuple[Path, str]:
    sb = ctx.storyboard
    m = sb["music"]
    d = ctx.stage_dir("music")
    cand = m.get("chosen_candidate")
    if m.get("provider", "auto") in ("auto", "acestep") and cand:
        p = d / "candidates" / cand
        if p.exists():
            record_cache_hit(ctx, stage="music", shot=None, model="ace-step-1.5", cache_key=sha(cand), output=p)
            ctx.log(f"  music: ACE-Step candidate {cand}")
            return p, "ace-step-1.5"
        ctx.log(f"  music: chosen candidate {cand} not found, falling back to procedural score")
        ctx.record(stage="music", shot=None, provider="local", model="procedural", status="fallback", cache_hit=False,
                   latency_s=0.0, error=f"ACE-Step candidate {cand} missing")
    shape = [(s["id"], round(s["start"], 1)) for s in timeline]
    key = sha("music", STAGE_VERSIONS["music"], m["seed"], m["bpm"], m["key"], m.get("cues", []), shape, round(total, 1))
    path = d / f"score-procedural-{key[:10]}.wav"
    if path.exists() and "music" not in ctx.force:
        record_cache_hit(ctx, stage="music", shot=None, model="procedural", cache_key=key, output=path)
        return path, "procedural"
    import time

    t0 = time.time()
    _write_stereo(path, compose(sb, timeline, total))
    ctx.record(stage="music", shot=None, provider="local", model="procedural", status="ok", cache_hit=False,
               seed=m["seed"], params={"bpm": m["bpm"], "key": m["key"], "duration_s": round(total, 2)},
               latency_s=round(time.time() - t0, 3), cache_key=key[:16])
    write_json(path.with_suffix(".json"), {"seed": m["seed"], "bpm": m["bpm"], "key": m["key"], "timeline": shape})
    ctx.log(f"  music: procedural score {total:.1f}s -> {path.name}")
    return path, "procedural"
