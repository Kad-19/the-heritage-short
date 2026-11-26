# The Taxi Driver · የታክሲው ሹፌር

An 80-second short film made by a pipeline in this repository. It's a traditional joke retold in Amharic with English subtitles:
a passenger in an Addis Ababa Lada taxi taps the driver on the shoulder and nearly causes a crash, because until today the driver drove a hearse.

The film is made from one file, [`storyboard.json`](storyboard.json), by six stages: script check, narration, keyframes, moving shots,
music, and assembly. Change one line in the storyboard, run the command again, and only that shot is rebuilt.

**Outputs:** `outputs/final/the-taxi-driver_9x16.mp4` (vertical, main), `outputs/final/the-taxi-driver_16x9.mp4`, `the-taxi-driver.srt`,
and `outputs/final/report.json` (timeline, loudness, which source each shot used).

## Run it

You need Python 3.11+ and git. FFmpeg is installed by pip (`imageio-ffmpeg`); you do not need a system FFmpeg.

```bash
git clone https://github.com/Kad-19/the-heritage-short && cd the-heritage-short
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python -m pipeline run          # the whole film, both aspect ratios  (same as: make film)
```

**With no keys** the command still runs end to end: it switches to offline mode with placeholder voice and pictures and writes to
`outputs-offline/`. That's what the tests use.

**From a clean clone with keys**, every model output already in `outputs/` is reused through the cache. The run makes **no model calls**
and rebuilds the film in about 30 seconds. Delete a file in `outputs/` (or pass `--force <stage>`) to regenerate it.

### Keys (free tiers)

```bash
cp .env.example .env            # then fill in your own values; .env is git-ignored
```

| variable | where to get it | used for |
|---|---|---|
| `GEMINI_API_KEY` | Google AI Studio → API keys | script check, narration (Gemini TTS) |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Cloudflare dashboard → AI → Workers AI → Use REST API | keyframes (FLUX.2 klein) |
| `KAGGLE_USERNAME`, `KAGGLE_KEY` | kaggle.com → Settings → API (phone-verified account for GPU) | ACE-Step music on a free T4 (optional) |

Check them with `python -m pipeline smoke`: one call per provider, with latency logged to `runs.jsonl`. Keys are never printed.

### Other commands

```bash
python -m pipeline validate              # schema + semantic checks only
python -m pipeline run --radio           # radio cut: narration + score on black, with subtitles
python -m pipeline run --offline         # placeholders, no network
python -m pipeline run --only s05        # only shot s05 may make new model calls
python -m pipeline run --force keyframes # ignore the cache for one stage
python -m pipeline.kaggle_job acestep    # 3 ACE-Step score candidates on Kaggle -> outputs/music/candidates/
python -m pytest -q                      # 11 offline tests (schema, retries, full film, caching)
```

## Regenerate one shot (what the walkthrough shows)

1. Edit one `image_prompt` (or one `narration.text`) in `storyboard.json`, e.g. shot `s01`.
2. `python -m pipeline run`
3. The log shows `cache_hit` for every other shot and one new model call for `s01`. `runs.jsonl` has exactly one new
   `"status": "ok"` line for that stage, and only `s01`'s segments are re-rendered.

## What it does

| stage | model | where | output |
|---|---|---|---|
| 0 validate | JSON Schema 2020-12 + checks | local | refuses bad storyboards (exit 2) |
| 1 script check | Gemini 3.5 Flash-Lite → 3.8 Flash → 3.1 Flash-Lite | Gemini API | back-translation of each Amharic line |
| 2 narration | Gemini 3.8 Flash TTS → 3.8 Flash-Lite TTS → 2.5 Flash Preview TTS | Gemini API | one wav per shot; a spoken instruction is cut out |
| 3 keyframes | FLUX.2 klein 4B with character reference portraits → FLUX.1 schnell | Cloudflare Workers AI | 1024² PNG per shot |
| 4 moving shots | Wan 2.2 TI2V-5B if a clip exists, else Ken Burns from the shot's `camera` | Kaggle / FFmpeg | |
| 5 music | ACE-Step 1.5 (chosen candidate) → procedural score | Kaggle T4 / local | 80 s instrumental |
| 6 assembly | FFmpeg + Pillow | local | ducked score, −14 LUFS, burned subtitles, AI end card, 16:9 + 9:16 |

Every model call, cache hit, retry and fallback is a line in [`runs.jsonl`](runs.jsonl).

## What it costs

Nothing in money: everything ran on free tiers. Measured: about 10 s per TTS line, about 9 s per keyframe, 9.6 Kaggle GPU minutes for
6 score candidates, about 35 s for local assembly. List-price equivalent of the whole project, including failed attempts:
under $1 (unverified). The binding limit was the Gemini TTS free tier: **10 requests per model per day**. Details in [COSTS.md](COSTS.md).

## Read more

- [ARCHITECTURE.md](ARCHITECTURE.md): stages, contracts, caching, failure handling
- [DESIGN.md](DESIGN.md): audience, intent, the two user tests and what they changed
- [EXPERIMENTS.md](EXPERIMENTS.md): 14 experiments with evidence
- [FAILURES.md](FAILURES.md): what broke and what I did about it
- [COSTS.md](COSTS.md): latency, GPU minutes, quotas
- [ETHICS.md](ETHICS.md): consent, licences, labelling

Code: MIT ([LICENSE](LICENSE)). The film is labelled as made with AI. The characters are fictional.
