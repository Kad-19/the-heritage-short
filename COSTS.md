# COSTS

All latency numbers are **measured**, computed from `runs.jsonl` (315 lines at the time of writing), and from the Kaggle job
logs in `outputs/music/candidates/*meta.json`. Prices marked **(unverified)** are my assumptions for a list-price equivalent,
not quotes. I paid nothing: every call below ran on a free tier.

## Measured latency per stage (successful calls only)

| stage | model | calls | mean latency | slowest | total time |
|---|---|---|---|---|---|
| script check | gemini-3.5-flash-lite | 31 | 4.5 s | 11.0 s | 140 s |
| narration | gemini-3.8-flash-tts | 21 | 10.3 s | 44.1 s | 217 s |
| narration | gemini-3.8-flash-lite-tts | 12 | 8.7 s | 53.2 s | 105 s |
| narration | gemini-2.5-flash-preview-tts | 6 | 15.1 s | 39.0 s | 91 s |
| reference sheets | FLUX.2 klein 4B (Workers AI) | 2 | 10.2 s | 10.7 s | 20 s |
| keyframes | FLUX.2 klein 4B (Workers AI) | 24 | 9.4 s | 19.2 s | 226 s |
| keyframes (fallback) | FLUX.1 schnell (Workers AI) | 1 | 2.7 s | 2.7 s | 3 s |
| music | ACE-Step 1.5 turbo on Kaggle T4, 3 candidates × 80 s | 2 jobs | see GPU table | | |
| music (fallback) | procedural, local | 4 | 4.8 s | 6.5 s | 19 s |
| assembly | FFmpeg, local, both aspect ratios | 12 | 34.8 s | 74.3 s | 417 s |

"Slowest" includes the time spent in retries and backoff after 429/503 responses (FAILURES.md F2, F4).
Cache hits are logged with latency 0: there were **143 cache hits** against 121 successful generations, which is what made
re-running the whole film after each story change cost a handful of calls instead of all of them.

## GPU minutes (Kaggle, free T4)

| job | setup (`uv sync`) | model load | generation | total GPU session |
|---|---|---|---|---|
| ACE-Step v1 attempt (failed, Python 3.13) | n/a | n/a | n/a | 0.3 min |
| ACE-Step, score for "The Third Cup" (3 × 80 s) | 76.6 s | 62.2 s | 21.0 s | 3.2 min |
| ACE-Step, score for "The Taxi Driver" (3 × 80 s) | 244.4 s | 66.1 s | 21.5 s | 6.1 min |
| **Total** | | | | **9.6 GPU minutes** of the ~30 h weekly quota |

The model generates 240 s of music in about 21 s on a T4. Almost all of the GPU time is setup and model loading.
Batching 3 candidates into one job was the right call: a fourth candidate would cost about 7 s more.
Wan 2.2 was **not run** (see "What I did not spend" below).

## Free-tier limits I actually hit

| provider | limit observed | evidence |
|---|---|---|
| Gemini TTS (each model) | **10 requests per day per project per model** | `quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier, quotaValue: 10` (FAILURES.md F4) |
| Gemini text (3.8 Flash, 3.5 Flash) | frequent 503 "high demand", sometimes after 30 to 50 s | runs.jsonl `status: retry` |
| Gemini image models | effectively zero on free tier | FAILURES.md F10 |
| Cloudflare Workers AI | not reached: 27 image calls today | runs.jsonl |
| Kaggle GPU | 9.6 of ~1800 weekly minutes | above |

## List-price equivalent (what this would cost on paid tiers)

| item | quantity | unit price (assumption) | equivalent |
|---|---|---|---|
| Gemini TTS | 39 calls, about 80 s of audio kept | ~$0.01 per call **(unverified)** | ~$0.40 |
| Gemini text | 34 short calls | < $0.001 per call **(unverified)** | < $0.05 |
| FLUX.2 klein on Workers AI | 27 images at 1024² | ~$0.01 per image **(unverified)** | ~$0.27 |
| T4 GPU | 9.6 min | ~$0.35 per GPU hour on-demand **(unverified)** | ~$0.06 |
| **Whole film, including every failed and repeated attempt** | | | **under $1 (unverified)** |

The real cost was not money: it was the **TTS daily quota**. Three changes of script used up 30 TTS requests and a second API key.

## Cost of one walkthrough edit

Changing one narration line costs: 1 TTS call (~10 s), 1 script-check call (~5 s), re-rendering that shot's 2 segments and the
final mix (~25 s local). Changing one image prompt costs: 1 FLUX call (~10 s) and the same local re-render. Measured on the
test run `test_rerun_is_all_cache_hits_and_one_edit_rebuilds_one_shot`.

## What I did not spend, and why

- **Wan 2.2 image-to-video:** not run. With the evening lost to quota and story changes, I spent the GPU time on music (where the fallback
  was much weaker than ACE-Step) and kept Ken Burns moves for the pictures, which the brief accepts. `pipeline/shots.py` already queues
  the clips in `outputs/shots/jobs.json` for a later run.
- **Frontier comparison:** no frontier access (no organisation key). The only comparison is FLUX.2 klein vs FLUX.1 schnell on the
  same inputs (EXPERIMENTS.md E9).
