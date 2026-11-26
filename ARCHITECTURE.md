# ARCHITECTURE

## The shape in one picture

```mermaid
flowchart TD
    SB["storyboard.json<br/>(the only creative input)"] --> V{"validate<br/>JSON Schema + semantic checks"}
    V -- invalid --> X["stop, list problems, exit 2"]
    V -- valid --> S1["1. script check<br/>Gemini Flash-Lite back-translates each Amharic line"]
    S1 --> S2["2. narration<br/>Gemini TTS, one wav per shot<br/>raw cache, then cut spoken instruction"]
    S2 --> TL["timeline<br/>shot length = max(min duration, voice + padding)"]
    V -- valid --> S3["3. keyframes<br/>reference portraits, then FLUX.2 klein per shot<br/>fallback FLUX.1 schnell"]
    S3 --> S4["4. moving shots<br/>Wan 2.2 clip if present, else Ken Burns"]
    TL --> S5["5. music<br/>chosen ACE-Step candidate (Kaggle T4)<br/>fallback procedural score"]
    TL --> S6
    S4 --> S6["6. assembly (FFmpeg + Pillow)<br/>segments with subtitles, end card<br/>duck music under voice, loudnorm -14 LUFS"]
    S5 --> S6
    S6 --> OUT["outputs/final/<br/>9:16 and 16:9 MP4, SRT, report.json"]

    C[("content-addressed cache<br/>outputs/stage/shot-hash")] -.-> S1 & S2 & S3 & S4 & S5
    LOG[("runs.jsonl<br/>every call, cache hit, retry, fallback")] -.- S1 & S2 & S3 & S5 & S6
```

| stage | writes to |
|---|---|
| 1 script | `outputs/script/<shot>-<key>.json`, `script.md` |
| 2 narration | `outputs/narration/raw/` (model output), `outputs/narration/` (cleaned) |
| 3 keyframes | `outputs/reference/`, `outputs/keyframes/` |
| 4 shots | `outputs/shots/` (+ `jobs.json` queue for Wan 2.2) |
| 5 music | `outputs/music/` |
| 6 assembly | `outputs/final/*.mp4`, `*.srt`, `report.json` |

One command runs all of it: `python -m pipeline run` (or `make film`). `--radio` stops after narration and music and renders on black.

## Contracts

**storyboard.json is the only creative input.** Each stage reads it and nothing else carries creative decisions: prompts, seeds,
voices, model chains, music cues and the end card text all live there, not in code. The schema (`schema/storyboard.schema.json`,
JSON Schema 2020-12) requires, for every shot: `id`, `beat`, `reason` (at least 15 characters, why the shot exists), `shot_size`,
`characters`, `image_prompt`, `motion_prompt` (motion and camera only), `camera` (an enum the Ken Burns renderer understands), `seed`,
`min_duration_s`, and `narration` {`text` (spoken, Amharic), `subtitle_en` (≤ 90 characters)}. `additionalProperties: false` everywhere, so a
typo is an error, not a silently ignored field.

`pipeline/validate.py` adds the checks a schema cannot express: unique shot ids, characters exist, music cues point at real shots,
minimum durations fit in 90 s, and **a character flagged `real_person: true` blocks the run unless ETHICS.md has a `consent:<id>` record.**
Validation runs before every run; a failure exits with code 2 and a list of problems.

**Between stages the contract is files on disk, named by content.** A stage returns `{shot_id: path}`. Downstream stages hash the
*file contents* they receive, so they never need to know how a file was made.

| stage | inputs (what the cache key covers) | output |
|---|---|---|
| script | narration text, subtitle, model chain, stage version | JSON: back-translation, match, issues |
| narration (raw) | text, delivery style, voice, TTS model chain, stage version | 24 kHz mono wav |
| narration (clean) | raw key + post-processing version | wav + JSON (where the instruction was cut) |
| reference | character description, seed, style block, image settings | PNG |
| keyframe | full prompt (shot + characters + style), seed, image settings, **hashes of the reference PNGs used** | 1024² PNG + JSON (model, prompt, seed) |
| shot clip | keyframe hash, motion prompt, seed, video settings | MP4 from Kaggle (or none: Ken Burns) |
| music | seed, bpm, key, cues, shot start times, total length | 48 kHz stereo wav |
| segment | aspect, source hash (clip or keyframe), camera, frame count, subtitle text and timing | silent H.264 MP4 |

## Caching

- **Content-addressed names:** `outputs/<stage>/<shot>-<first 10 hex of sha256(inputs)>.<ext>`. If the file exists, it is a cache hit and
  `runs.jsonl` gets a `status: cache_hit` line; no model is called.
- **What an edit costs:** change one narration line → its narration key changes → one TTS call → that shot's duration may change → that shot's
  segments re-render (local FFmpeg) → the music is re-composed only if shot start times moved (local, no model) → final mix and concat
  (local). Keyframes, references, script checks of other shots and every other segment are cache hits. Change one `image_prompt` → one
  image call and that shot's segments. The test `test_rerun_is_all_cache_hits_and_one_edit_rebuilds_one_shot` checks exactly this.
- **Two-layer cache for narration:** raw model output is cached apart from post-processing, so a better post-processor never costs quota.
- **Offline mode:** `--offline`, `HERITAGE_OFFLINE=1`, or no keys at all → placeholders for TTS and images, written to `outputs-offline/` with
  their own `runs.jsonl`, so they never mix with real outputs. The tests run the full pipeline this way with no network.
- **Stage versions** (`STAGE_VERSIONS` in `pipeline/common.py`) are part of every key, so changing a stage's code invalidates only that stage.
- **Writes are atomic** (temp file then rename), so a crash or a dropped session never leaves a half file that would later count as a cache hit.

## Failure handling

| failure | handling | where |
|---|---|---|
| 429 per-minute, 5xx, network errors | retry with exponential backoff + jitter, honouring `Retry-After` / `retryDelay`, 4 attempts; every retry is logged | `common.with_retries`, `common.timed_call` |
| 429 **per-day** quota | not retried (it would sleep for hours); the stage moves to the next model in the chain | `providers._raise_for` |
| 404 / retired model | next model in the storyboard's chain | every stage |
| TTS returns text instead of audio | retryable error | `providers.gemini_tts` |
| TTS speaks the style instruction | cut at the long pause after it | `narration.strip_spoken_instruction` |
| every image model fails | labelled placeholder under a `-fallback` name that is never a cache hit; film still assembles; next run retries | `keyframes.run` |
| no Wan clip (quota, queue, OOM) | Ken Burns move from the shot's `camera` field; logged as `status: fallback` and queued in `outputs/shots/jobs.json` | `shots.run` |
| ACE-Step candidate missing | procedural score | `music.run` |
| storyboard invalid | refuse to run, list problems, exit 2 | `validate.py` |
| film outside 60 to 90 s | warning in the log and `within_60_90: false` in `report.json` | `assemble.run` |

## runs.jsonl

One JSON object per line, appended by every stage: `ts, run_id, mode, stage, shot, provider, model, params, seed, status
(ok | cache_hit | retry | error | fallback), attempt, cache_hit, cache_key, latency_s, output, error`. Kaggle jobs add `gpu_minutes`.
Assembly adds the measured output loudness. COSTS.md is computed from this file.

## Sound

The narration track is built in NumPy by placing each shot's wav at `shot start + lead-in`. FFmpeg then:
`score → fade in/out → gain (music_gain_db) → sidechaincompress(threshold 0.02, ratio 6, attack 300 ms, release 1500 ms) keyed by the voice →
amix with the voice → loudnorm` in two passes (measure, then apply with the measured values, linear mode) to **−14 LUFS, −1 dBTP**.
The measured values are saved in `outputs/final/report.json`.

## Picture

Keyframes are square (1024²) with the subject centred, so 16:9 (1280×720) and 9:16 (720×1280) are both centre crops of the same image.
Ken Burns is FFmpeg `zoompan` on a 2× upscale (which avoids the jitter zoompan has at native size). Subtitles are rendered with Pillow as
transparent PNGs (≤ 2 lines, wrapped to fit, inside the 9:16 safe area above the bottom 22%) and overlaid only while the voice speaks.
The end card is the closing keyframe blurred and darkened, with the "Made with AI" lines.

## Why this shape

- **One contract file** means the walkthrough edit is one line in one file, and reviewers can read every creative decision without reading code.
- **The voice sets the cut** (professionals cut picture to the voice track), so narration runs before pictures and its lengths drive the timeline.
- **Model chains in data, not code**, because the brief's model names were already out of date on the night (FAILURES.md F1).
- **The GPU stages are optional by design.** Kaggle queues and Python versions failed (F9); the film must still finish from free hosted APIs plus FFmpeg.
