"""Stage 6: assembly, all in FFmpeg and Pillow, all driven by storyboard.json.

  timeline  : shot length = max(min_duration_s, lead-in + narration + tail). The voice sets the cut.
  segments  : one silent H.264 segment per shot per aspect ratio (Wan clip or Ken Burns or black for
              the radio cut) with the English subtitle burned in. Cached per shot.
  end card  : the closing keyframe blurred, with the 'Made with AI' lines.
  sound     : narration track + score -> sidechain ducking -> two-pass loudnorm to -14 LUFS / -1 dBTP.
  exports   : outputs/final/the-third-cup_16x9.mp4 and _9x16.mp4 (+ .srt), or radio_cut.mp4.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import numpy as np

from .common import STAGE_VERSIONS, Ctx, ffmpeg, file_sha, rel, sha, write_json
from . import providers

FPS = 24
ASPECTS = {"16x9": (1280, 720), "9x16": (720, 1280)}
LEAD_IN = 0.5
TAIL = 0.9
DUCK = "threshold=0.02:ratio=6:attack=300:release=1500:makeup=1"


# ---------------------------------------------------------------- timeline

def build_timeline(ctx: Ctx, narr: dict[str, Path]) -> tuple[list[dict], float]:
    t = 0.0
    tl = []
    for s in ctx.storyboard["shots"]:
        nd = providers.wav_duration(narr[s["id"]])
        lead = s["narration"].get("lead_in_s", LEAD_IN)
        dur = round(max(s["min_duration_s"], lead + nd + TAIL), 3)
        tl.append({"id": s["id"], "start": round(t, 3), "dur": dur, "lead": lead, "narr_dur": round(nd, 3)})
        t += dur
    total = t + ctx.storyboard["end_card"]["duration_s"]
    return tl, round(total, 3)


# ---------------------------------------------------------------- text rendering

def _font(size: int, ethiopic: bool = False):
    from PIL import ImageFont

    names = (["ebrima.ttf", "Ebrima.ttf", "NotoSansEthiopic-Regular.ttf", "nyala.ttf", "AbyssinicaSIL-Regular.ttf"]
             if ethiopic else ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "arial.ttf"])
    dirs = ["", "C:/Windows/Fonts/", "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/truetype/noto/",
            "/usr/share/fonts/truetype/liberation/", "/Library/Fonts/", "/System/Library/Fonts/Supplemental/"]
    for n in names:
        for d in dirs:
            try:
                return ImageFont.truetype(d + n, size)
            except OSError:
                continue
    if ethiopic:
        return None
    return ImageFont.load_default(size=size)


def wrap(text: str, width: int = 40) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + (1 if cur else 0) <= width:
            cur = f"{cur} {w}".strip()
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) >= 2:  # two balanced lines read better than a long line and an orphan word
        best = min(range(1, len(words)), key=lambda i: max(len(" ".join(words[:i])), len(" ".join(words[i:]))))
        lines = [" ".join(words[:best]), " ".join(words[best:])]
    return lines


def subtitle_png(text: str, aspect: str, path: Path) -> None:
    from PIL import Image, ImageDraw

    W, H = ASPECTS[aspect]
    size = 38 if aspect == "16x9" else 40
    width = 46 if aspect == "16x9" else 30
    font = _font(size)
    lines = wrap(text, width)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    line_h = int(size * 1.3)
    block_h = line_h * len(lines)
    # 9:16 keeps text above the bottom ~22% where platform buttons and captions sit
    bottom = int(H * 0.92) if aspect == "16x9" else int(H * 0.76)
    y = bottom - block_h
    for ln in lines:
        tw = d.textlength(ln, font=font)
        x = (W - tw) / 2
        d.rounded_rectangle([x - 14, y - 4, x + tw + 14, y + line_h - 2], radius=8, fill=(0, 0, 0, 120))
        d.text((x, y), ln, font=font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
        y += line_h
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)


def end_card_png(ctx: Ctx, bg: Path | None, aspect: str, path: Path) -> None:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

    W, H = ASPECTS[aspect]
    if bg and bg.exists():
        im = Image.open(bg).convert("RGB")
        s = max(W / im.width, H / im.height)
        im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1))
        l, t = (im.width - W) // 2, (im.height - H) // 2
        im = im.crop((l, t, l + W, t + H)).filter(ImageFilter.GaussianBlur(14))
        im = ImageEnhance.Brightness(im).enhance(0.38)
    else:
        im = Image.new("RGB", (W, H), (12, 10, 8))
    d = ImageDraw.Draw(im)
    lines = ctx.storyboard["end_card"]["lines"]
    sizes = [52, 64, 26, 26] + [26] * 10
    if aspect == "9x16":
        sizes = [46, 60, 22, 24] + [22] * 10
    rendered = []
    for i, ln in enumerate(lines):
        has_ethiopic = bool(re.search(r"[\u1200-\u137F]", ln))
        f = _font(sizes[i], ethiopic=has_ethiopic) if has_ethiopic else _font(sizes[i])
        if f is None:  # no Ethiopic font on this machine: keep the English part only
            ln = re.sub(r"[\u1200-\u137F]+", "", ln).strip(" ·")
            f = _font(sizes[i])
        for sub in (wrap(ln, 34) if aspect == "9x16" else [ln]):
            rendered.append((sub, f, sizes[i]))
    total_h = sum(int(sz * 1.6) for _, _, sz in rendered)
    y = (H - total_h) // 2
    for txt, f, sz in rendered:
        tw = d.textlength(txt, font=f)
        d.text(((W - tw) / 2, y), txt, font=f, fill=(245, 235, 215))
        y += int(sz * 1.6)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)


# ---------------------------------------------------------------- video segments

def _kb_filter(camera: str, aspect: str, frames: int) -> str:
    W, H = ASPECTS[aspect]
    # keyframes are square and subject-centred, so both aspect ratios are a centre crop
    crop = "crop=iw:iw*9/16" if aspect == "16x9" else "crop=ih*9/16:ih"
    N = max(frames - 1, 1)
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    moves = {
        "push_in": (f"1+0.14*on/{N}", cx, cy),
        "pull_out": (f"1.14-0.14*on/{N}", cx, cy),
        "pan_right": ("1.12", f"(iw-iw/zoom)*on/{N}", cy),
        "pan_left": ("1.12", f"(iw-iw/zoom)*(1-on/{N})", cy),
        "tilt_up": ("1.12", cx, f"(ih-ih/zoom)*(1-on/{N})"),
        "tilt_down": ("1.12", cx, f"(ih-ih/zoom)*on/{N}"),
        "static": (f"1.03+0.03*on/{N}", cx, cy),
    }
    z, x, y = moves.get(camera, moves["static"])
    return (f"{crop},scale={W * 2}:{H * 2}:flags=lanczos,"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS},setsar=1")


def probe_duration(path: Path) -> float:
    proc = ffmpeg(["-i", str(path), "-f", "null", "-"], capture=True)
    m = re.findall(r"time=(\d+):(\d+):(\d+\.\d+)", proc.stderr)
    if not m:
        return 0.0
    h, mi, s = m[-1]
    return int(h) * 3600 + int(mi) * 60 + float(s)


def render_segment(ctx: Ctx, shot: dict, tl: dict, aspect: str, *, keyframe: Path | None, clip: Path | None,
                   radio: bool) -> Path:
    W, H = ASPECTS[aspect]
    dur = tl["dur"]
    frames = int(round(dur * FPS))
    sub_on, sub_off = tl["lead"], min(dur - 0.05, tl["lead"] + tl["narr_dur"] + 0.35)
    src = "black" if radio else (file_sha(clip) if clip else file_sha(keyframe))
    key = sha("segment", STAGE_VERSIONS["segment"], aspect, src, shot["camera"], frames, shot["narration"]["subtitle_en"],
              round(sub_on, 3), round(sub_off, 3), "clip" if clip else "kb")
    seg_dir = ctx.out / "segments"
    out = seg_dir / f"{shot['id']}-{aspect}-{key[:10]}.mp4"
    if out.exists():
        return out
    sub = seg_dir / f"{shot['id']}-{aspect}-{key[:10]}-sub.png"
    subtitle_png(shot["narration"]["subtitle_en"], aspect, sub)
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-video_track_timescale", "12288", "-an"]
    overlay = f"overlay=0:0:enable='between(t,{sub_on:.3f},{sub_off:.3f})'"
    if radio:
        args = ["-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}:d={dur:.3f}", "-i", str(sub),
                "-filter_complex", f"[0:v][1:v]{overlay},format=yuv420p[v]", "-map", "[v]", "-frames:v", str(frames)]
    elif clip:
        cd = probe_duration(clip) or dur
        slow = min(1.6, max(1.0, dur / cd))
        vf = (f"setpts={slow:.3f}*PTS,fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"tpad=stop_mode=clone:stop_duration={dur:.3f},setsar=1")
        args = ["-i", str(clip), "-i", str(sub), "-filter_complex", f"[0:v]{vf}[b];[b][1:v]{overlay},format=yuv420p[v]",
                "-map", "[v]", "-frames:v", str(frames)]
    else:
        vf = _kb_filter(shot["camera"], aspect, frames)
        args = ["-i", str(keyframe), "-i", str(sub), "-filter_complex", f"[0:v]{vf}[b];[b][1:v]{overlay},format=yuv420p[v]",
                "-map", "[v]", "-frames:v", str(frames)]
    tmp = out.with_suffix(".tmp.mp4")
    ffmpeg([*args, *enc, str(tmp)])
    tmp.replace(out)
    return out


def render_end_card(ctx: Ctx, aspect: str, bg: Path | None) -> Path:
    ec = ctx.storyboard["end_card"]
    dur = ec["duration_s"]
    key = sha("endcard", STAGE_VERSIONS["segment"], aspect, ec, file_sha(bg) if bg else None)
    seg_dir = ctx.out / "segments"
    out = seg_dir / f"endcard-{aspect}-{key[:10]}.mp4"
    if out.exists():
        return out
    png = seg_dir / f"endcard-{aspect}-{key[:10]}.png"
    end_card_png(ctx, bg, aspect, png)
    frames = int(round(dur * FPS))
    tmp = out.with_suffix(".tmp.mp4")
    ffmpeg(["-loop", "1", "-i", str(png), "-vf",
            f"fps={FPS},fade=t=in:st=0:d=0.5,fade=t=out:st={dur - 0.9:.2f}:d=0.9,format=yuv420p,setsar=1",
            "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-video_track_timescale", "12288", "-an", str(tmp)])
    tmp.replace(out)
    return out


def concat(paths: list[Path], out: Path) -> None:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in paths), encoding="utf-8")
    ffmpeg(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    lst.unlink(missing_ok=True)


# ---------------------------------------------------------------- sound

def narration_track(ctx: Ctx, tl: list[dict], narr: dict[str, Path], total: float, out: Path) -> None:
    rate = None
    track = None
    for t in tl:
        a, r = providers.read_wav_mono(narr[t["id"]])
        if track is None:
            rate = r
            track = np.zeros(int(total * rate) + rate)
        if r != rate:  # resample (rare: mixed providers)
            a = np.interp(np.linspace(0, a.size, int(a.size * rate / r), endpoint=False), np.arange(a.size), a)
        i = int((t["start"] + t["lead"]) * rate)
        track[i:i + a.size] += a[: max(0, track.size - i)]
    track = track[: int(total * rate)]
    providers.write_wav(out, (np.clip(track, -1, 1) * 32767).astype("<i2").tobytes(), rate)


def _loudnorm_json(stderr: str) -> dict:
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, re.S)
    return json.loads(m[-1]) if m else {}


def mix(ctx: Ctx, voice: Path, music: Path, total: float, out: Path) -> dict:
    gain = ctx.storyboard["music"].get("music_gain_db", -8)
    fade_out_st = max(0.0, total - 3.0)
    pre = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total:.3f},asetpts=PTS-STARTPTS,"
           f"apad=whole_dur={total:.3f},afade=t=in:d=1.5,afade=t=out:st={fade_out_st:.2f}:d=3,volume={gain}dB[m];"
           f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur={total:.3f},asplit=2[v1][v2];"
           f"[m][v1]sidechaincompress={DUCK}[duck];"
           f"[duck][v2]amix=inputs=2:duration=first:normalize=0[mix]")
    # pass 1: measure
    p1 = ffmpeg(["-i", str(voice), "-i", str(music), "-filter_complex",
                 pre + ";[mix]loudnorm=I=-14:TP=-1:LRA=11:print_format=json[o]", "-map", "[o]", "-f", "null", "-"],
                capture=True)
    m1 = _loudnorm_json(p1.stderr)
    ln = "loudnorm=I=-14:TP=-1:LRA=11:print_format=json"
    if m1:
        ln += (f":measured_I={m1['input_i']}:measured_TP={m1['input_tp']}:measured_LRA={m1['input_lra']}"
               f":measured_thresh={m1['input_thresh']}:offset={m1['target_offset']}:linear=true")
    p2 = ffmpeg(["-i", str(voice), "-i", str(music), "-filter_complex", pre + f";[mix]{ln},aresample=48000[o]",
                 "-map", "[o]", "-t", f"{total:.3f}", "-c:a", "pcm_s16le", str(out)], capture=True)
    m2 = _loudnorm_json(p2.stderr)
    return {"pass1_input": m1, "pass2": m2, "music_gain_db": gain, "duck": DUCK}


def write_srt(ctx: Ctx, tl: list[dict], path: Path) -> None:
    def ts(x: float) -> str:
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    shots = {s["id"]: s for s in ctx.storyboard["shots"]}
    blocks = []
    for i, t in enumerate(tl, 1):
        a = t["start"] + t["lead"]
        b = min(t["start"] + t["dur"] - 0.05, a + t["narr_dur"] + 0.35)
        blocks.append(f"{i}\n{ts(a)} --> {ts(b)}\n" + "\n".join(wrap(shots[t["id"]]["narration"]["subtitle_en"])) + "\n")
    path.write_text("\n".join(blocks), encoding="utf-8")


# ---------------------------------------------------------------- stage entry

def slug(ctx: Ctx) -> str:
    return re.sub(r"[^a-z0-9]+", "-", ctx.storyboard["title"].lower()).strip("-") or "film"


def run(ctx: Ctx, *, narr: dict[str, Path], keyframes: dict[str, Path] | None, clips: dict[str, Path | None] | None,
        music_path: Path, music_model: str, tl: list[dict], total: float, radio: bool = False,
        aspects: tuple[str, ...] = ("16x9", "9x16")) -> dict:
    t0 = time.time()
    final = ctx.stage_dir("final")
    shots = {s["id"]: s for s in ctx.storyboard["shots"]}
    if radio:
        aspects = ("16x9",)
    voice = ctx.out / "tmp" / "narration_track.wav"
    narration_track(ctx, tl, narr, total, voice)
    mixed = ctx.out / "tmp" / "mix.wav"
    loud = mix(ctx, voice, music_path, total, mixed)
    outputs = {}
    for aspect in aspects:
        segs = []
        for t in tl:
            shot = shots[t["id"]]
            segs.append(render_segment(ctx, shot, t, aspect, keyframe=(keyframes or {}).get(t["id"]),
                                       clip=(clips or {}).get(t["id"]), radio=radio))
        bg = None if radio else (keyframes or {}).get(ctx.storyboard["end_card"].get("background_shot") or tl[-1]["id"])
        segs.append(render_end_card(ctx, aspect, bg))
        silent = ctx.out / "tmp" / f"video_{aspect}.mp4"
        concat(segs, silent)
        name = "radio_cut.mp4" if radio else f"{slug(ctx)}_{aspect}.mp4"
        dst = final / name
        tmp = dst.with_suffix(".tmp.mp4")
        ffmpeg(["-i", str(silent), "-i", str(mixed), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(tmp)])
        tmp.replace(dst)
        outputs[aspect] = rel(ctx, dst)
        ctx.log(f"  assemble: {dst.name} ({total:.1f}s)")
    write_srt(ctx, tl, final / ("radio_cut.srt" if radio else f"{slug(ctx)}.srt"))
    report = {
        "run_id": ctx.run_id, "mode": ctx.mode, "radio": radio, "total_s": total,
        "within_60_90": 60 <= total <= 90, "music": {"model": music_model, "file": rel(ctx, music_path)},
        "loudness": loud, "outputs": outputs,
        "timeline": [{**t, "source": ("black" if radio else "wan2.2" if (clips or {}).get(t["id"]) else "ken_burns"),
                      "keyframe": rel(ctx, keyframes[t["id"]]) if keyframes and t["id"] in keyframes else None}
                     for t in tl],
        "assembly_latency_s": round(time.time() - t0, 2),
    }
    write_json(final / ("radio_report.json" if radio else "report.json"), report)
    ctx.record(stage="assemble", shot=None, provider="local", model="ffmpeg", status="ok", cache_hit=False,
               latency_s=report["assembly_latency_s"], params={"radio": radio, "aspects": list(aspects),
                                                               "total_s": total,
                                                               "output_I": (loud.get("pass2") or {}).get("output_i"),
                                                               "output_TP": (loud.get("pass2") or {}).get("output_tp")})
    if not report["within_60_90"]:
        ctx.log(f"  WARNING: film is {total:.1f}s, outside 60-90s")
    return report
