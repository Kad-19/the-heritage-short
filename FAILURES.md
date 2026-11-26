# FAILURES

Real blockers, in the order they happened. Each entry: what broke, the evidence, what I tried, what fixed it or how I worked around it.
Evidence lines refer to `runs.jsonl` (search by `stage` and `model`).

## F1. Model names in the brief did not match the API (26 Nov, ~17:50 EAT)

- **What broke:** the smoke test called `gemini-3.8-flash-lite` and got `HTTP 404 ... is not found for API version v1beta`.
  `gemini-2.5-flash` returned `404 ... no longer available to new users. Please update your code to use models/gemini-3.8-flash`.
- **Evidence:** `runs.jsonl` rows `stage=smoke:text`, status `error`. `outputs/smoke.json` lists every model the key can see.
- **What I tried:** listing the models with `ListModels`. The key sees `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.8-flash`, `gemini-3.8-flash-tts`, `gemini-3.8-flash-lite-tts` and others. There is a Flash-Lite TTS but no Flash-Lite text model at 3.8.
- **Fix:** the storyboard now lists a chain of models per stage (`models.text.models`) and every stage falls through the chain on a non-retryable error. Text is `gemini-3.5-flash-lite` → `gemini-3.8-flash` → `gemini-3.1-flash-lite`.

## F2. "High demand" 503s on the text models

- **What broke:** `gemini-3.8-flash` and `gemini-3.5-flash` returned `503 UNAVAILABLE: This model is currently experiencing high demand` many times this evening, sometimes after 30 to 50 seconds.
- **Evidence:** `runs.jsonl` row `stage=script, status=retry` (s08), and the smoke test.
- **Fix:** 503 and 429 are treated as retryable with exponential backoff and jitter (`pipeline/common.py: with_retries`). After 4 attempts the stage moves to the next model in the chain. The script check finished on `gemini-3.5-flash-lite` with one retry.

## F3. Gemini TTS read my English style instruction out loud (biggest one)

- **What broke:** the first live radio cut was **185 s** instead of about 80 s. Every Amharic line came back 12 to 20 seconds long.
- **How I found it:** I measured the speech blocks in each wav. Every file had about 7 to 9 seconds of continuous speech, a 1.2 to 4.2 s pause, then about 3 to 7 seconds of speech. The first block is the length of my English instruction ("Read this Amharic line in a warm, slow, gentle voice, like a young woman quietly remembering her grandmother"). So the model was speaking the instruction, then the line.
- **Evidence:** pauses per file are listed in EXPERIMENTS.md E3. The raw files are kept in `outputs/narration/raw/`.
- **What I tried:** an A/B/C/D test of four prompt formats (instruction + newline, short "Say warmly:", system instruction, text only), `outputs/experiments/tts_prompt/run_experiment.py`. It could not run, see F4.
- **Fix:** a post-processing step in the narration stage, `strip_spoken_instruction` (`pipeline/narration.py`). It finds the longest pause between 4 s and 11 s and keeps only what follows. Raw and cleaned audio are cached separately, so the fix cost **zero new TTS calls**. After the cut the lines are 3.4 to 6.9 s and the radio cut is 79.5 s.
- **Check:** I sent three cleaned clips to `gemini-3.1-flash-lite` for transcription. They came back as phonetic renderings of exactly the Amharic lines with no English (see F5). The cut is in the right place.

## F4. The TTS free tier is 10 requests per model per day

- **What broke:** after the 11 narration calls and the smoke test, `gemini-3.8-flash-tts` returned
  `429 ... quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier, quotaValue: 10, retryDelay: 55352s`.
  That is about 15 hours, so it is a daily quota, not a per-minute one.
- **Evidence:** `outputs/experiments/tts_prompt/log.txt`. All four variants of the prompt experiment got 429.
- **Impact:** one call per shot means one full narration pass per day per model. Regenerating everything to fix F3 was not possible.
- **Fixes:**
  1. `_raise_for` in `pipeline/providers.py` treats a per-day 429 as **not retryable**, so the stage moves to the next TTS model (`gemini-3.8-flash-lite-tts`, which has its own quota) instead of sleeping for 15 hours.
  2. Caching by content means a re-run spends zero calls. Only an edited line spends one.
  3. The F3 fix happens in post-processing, not by regenerating.
- **Lesson:** on free tiers the cache is not an optimisation. It is the only reason the pipeline can run more than once a day.

## F5. The fast text model cannot recognise spoken Amharic

- **What broke:** asked to transcribe the cleaned Amharic narration, `gemini-3.1-flash-lite` wrote s05 in Arabic script ("يا مجمّروا سيني، أبول لأورينبّر") and said "Language: Arabic". For s04 it wrote a Latin transliteration and said "Language: Ainu".
- **Why it matters:** the sounds are right ("yemejemeriyaw sini, abol lewere neber" is the s05 line), but the model's language identification fails for Amharic. A Flash-Lite model cannot automatically check Amharic narration.
- **Evidence:** `outputs/experiments/tts_prompt/verify_strip.json`, `runs.jsonl` `stage=experiment:verify_strip`.
- **Workaround:** native-speaker listening in the user tests is the real check for pronunciation. The text check (`pipeline/script.py`) back-translates the written Amharic, which the same family of models does well (all 11 lines matched "same" or "close").

## F6. Kaggle CLI changed its authentication

- **What broke:** `kaggle kernels push` failed with `Authentication required ... export KAGGLE_API_TOKEN=...`. Kaggle CLI 2.x no longer reads `KAGGLE_USERNAME`/`KAGGLE_KEY` the old way. Also, `kaggle` failed to start until I installed `six`.
- **Evidence:** `runs.jsonl` row `stage=kaggle:acestep, status=error`.
- **Fix:** `pipeline/kaggle_job.py` sets `KAGGLE_API_TOKEN` from the key in `.env`. The push then worked (`Kernel version 1 successfully pushed`).
- **Note:** the smoke test's first Kaggle check logged `ok` while the server answered 404, because I logged the status code instead of checking it. Fixed: the smoke test now raises on non-2xx.

## F7. The session and the network dropped

- **What broke:** one experiment call failed with `WinError 10051: A socket operation was attempted to an unreachable network`, and the work session was cut off for about 1.5 hours in the evening.
- **Fix:** every stage writes its outputs atomically (temp file, then rename) and caches by content. After the break, the re-run picked up from the cache with no lost work and no repeated model calls.

## F8. Cloudflare keys not available at first

- **What broke:** keyframes need a Cloudflare Workers AI token, which was not in `.env` when the narration was done.
- **Workaround:** the radio cut does not need pictures, so the order of work (radio cut first) meant nothing was blocked. If keyframes fail on the night, `keyframes.py` writes a labelled placeholder under a name that is never a cache hit, so the film still assembles and the next run retries.

## F9. ACE-Step would not install on Kaggle: Python 3.13

- **What broke:** the first Kaggle job (T4 x2 was available) failed in 16 seconds. `pip install -e .` for ACE-Step 1.5 said
  `ERROR: Package 'ace-step' requires a different Python: 3.13.16 not in '<3.13,>=3.11'`. The fallback to the older v1 package failed on
  `No matching distribution found for spacy==3.8.4` (no wheel for 3.13).
- **Evidence:** `outputs/music/candidates/acestep-meta.json` (every command, return code and output tail), `runs.jsonl` `stage=kaggle:acestep`.
- **What I tried next:** I read ACE-Step 1.5's own docs (`docs/en/INFERENCE.md`, `INSTALL.md`). The supported install is `uv sync`, which builds
  the project's pinned Python 3.12 environment no matter what the notebook image runs. Version 2 of `kaggle/acestep/acestep_score.py` uses
  `uv sync` and the documented `generate_music()` API, with three fixed seeds in one batch.
- **Meanwhile:** the film uses the procedural score (`pipeline/music.py`), so nothing waits on the GPU.

## F10. No free image generation on the Gemini key

- **What I tried:** while the Cloudflare token was missing, I tested Gemini image models as a backup keyframe provider:
  `gemini-3.1-flash-lite-image`, `gemini-3.1-flash-image`, `gemini-2.5-flash-image`.
- **Result:** all three returned 429 on the very first call (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`), so the free quota is effectively zero, which matches the brief (Nano Banana is behind billing).
- **Evidence:** `runs.jsonl` rows `run_id=smoke-gemini-image`.
- **Decision:** keyframes stay on Cloudflare Workers AI (FLUX). If Cloudflare is not available in time, the pipeline's labelled-placeholder fallback keeps the film assembling.

## F11. Safety filter flagged an innocent keyframe prompt

- **What broke:** s08 ("the passenger ... both hands raised in apology, eyes wide and guilty, dust settling outside") came back
  `HTTP 400 AiError: Your output has been flagged. Please choose another prompt`.
- **Fix:** rephrased as "leaning forward with an apologetic, embarrassed smile, one hand on his chest". Passed first time. The note is kept in the shot's `notes` field.

## F12. FLUX.1 schnell on Workers AI rejects `seed`

- **What broke:** the fallback model failed on the same shot with `Bad input: Additional or unevaluated properties '/seed' at '/' not allowed`, so the fallback never worked.
- **Fix:** `providers.cf_image` no longer sends `seed` to FLUX.1 schnell. Consequence, written down: fallback images are not reproducible by seed. FLUX.2 klein takes a seed.

## F13. Changing the script on the night burned all three TTS quotas

- **What happened:** the story changed twice (v1 coffee story, then the taxi joke, then the taxi joke rewritten in better Amharic by a native speaker).
  Each new script needs one TTS call per line. With 10 free calls per model per day, the third script ran
  `gemini-3.8-flash-tts` → `gemini-3.8-flash-lite-tts` → `gemini-2.5-flash-preview-tts` all into their daily 429, and failed at s09.
- **Side effect:** s01–s08 came from three different TTS models, so the narrator's voice would change between shots.
- **Also seen:** `gemini-2.5-flash-preview-tts` sometimes returns `finishReason: OTHER` with no audio for Amharic. It is retryable and passed on retry 3.
- **Fix:** a second Gemini key (a new project) and a forced regeneration of all 10 lines on one model, `--force narration`, so the voice is consistent.
- **Lesson:** lock the narration text before spending TTS quota. Text is free to change, audio is not.

<!-- more entries are added as they happen -->
