# EXPERIMENTS

Each entry: hypothesis → change → result → evidence → decision. Only real runs. Evidence points to `runs.jsonl`, files in
`outputs/`, or FAILURES.md. Where I could not listen or look myself, I say how the result was measured.

---

## E1. Do the model names in the brief still work?
- **Hypothesis:** the model IDs written in the brief (`gemini-3.8-flash-lite`, Gemini 3.8 Flash TTS) can be called as written.
- **Change:** a smoke test that calls each provider once and lists the models the key can see (`python -m pipeline smoke`).
- **Result:** `gemini-3.8-flash-lite` → 404 (no such model). `gemini-2.5-flash` → 404, retired for new users. `gemini-3.8-flash` → 503 (busy).
  `gemini-3.8-flash-tts` → OK in 3.76 s. `ListModels` shows `gemini-3.5-flash-lite`, `gemini-3.8-flash-lite-tts` and others.
- **Evidence:** `outputs/smoke.json`, runs.jsonl `stage=smoke:*`.
- **Decision:** model chains live in `storyboard.json`, not in code, and every stage falls through the chain. Text: 3.5 Flash-Lite → 3.8 Flash → 3.1 Flash-Lite.

## E2. Does the TTS read the delivery instruction aloud?
- **Hypothesis:** a line 30 to 50 characters long should take 3 to 7 s to say. The first narration pass gave 12 to 20 s per line, so the model is speaking more than the line.
- **Change:** measured speech blocks and pauses in every wav (20 ms RMS windows, pauses merged under 0.35 s).
- **Result:** all 11 files of the first story have the same shape: continuous speech for 7 to 9 s, one long pause (1.2 to 4.2 s), then the line.
  The first block matches the length of the English instruction, so it is the instruction being read.
- **Evidence:** pause table in FAILURES.md F3; raw files in `outputs/narration/raw/`.
- **Decision:** cut in post-processing rather than regenerate (E3).

## E3. Cut the spoken instruction in post vs regenerate
- **Hypothesis:** cutting at the long pause recovers a clean line with zero new calls, and the result is the same speech as regenerating.
- **Change:** `strip_spoken_instruction()`: keep the audio after the longest pause that starts between 4 and 11 s.
- **Result:** 11/11 lines cut; the radio cut went from **185.1 s to 79.5 s**; 0 TTS calls. Cut points 8.3 to 13.3 s.
- **Evidence:** runs.jsonl run `20261126T193854-623afe` (all narration rows are cache hits), `outputs/narration/*.json` (`cut_at_s` per line).
- **Decision:** keep it as a permanent stage step, with raw audio cached apart from the cleaned audio, so tuning the cutter never costs quota.

## E4. Can a fast Gemini model check spoken Amharic?
- **Hypothesis:** transcribing the cleaned clips will show whether any English is left after the cut.
- **Change:** sent three cleaned clips (s05, s04, s01) to `gemini-3.1-flash-lite` with "transcribe exactly in the original script".
- **Result:** no English in either answer (the cut is right). But the model wrote the s05 Amharic phonetically **in Arabic script** and said
  "Language: Arabic", and called s04 "Ainu". The sounds were right ("yemejemeriyaw sini, abol lewere neber"); the language identification was wrong.
- **Evidence:** `outputs/experiments/tts_prompt/verify_strip.json`, runs.jsonl `stage=experiment:verify_strip`.
- **Decision:** model transcription can confirm *where* speech is, but not Amharic correctness. Native speakers (the user tests) are the real check.

## E5. Full reference sheet vs portrait crop as the FLUX.2 reference image
- **Hypothesis:** passing the whole character sheet (full body + portrait on cream) as the reference keeps identity best.
- **Change:** run 1 used the full sheet; run 2 used only the right half of the sheet (the portrait), plus "one single scene filling the whole frame, not a character sheet".
- **Result:** run 1: identity was excellent, but **4 of 7 shots with characters copied the sheet layout** (s05, s06, s09 drawn as two figures on cream; s10 put the driver on the sheet's stool) and s03 lost the driver. Run 2: **0 of 7 copied the layout**, identity still held (same cap, moustache, cardigan, green jacket). One new problem appeared (E6).
- **Evidence:** `outputs/experiments/ref_mode/contact_sheet_full_sheet_refs.png` vs `contact_sheet_portrait_refs.png`, and the images in `outputs/experiments/ref_mode/full_sheet/`. (Visual comparison by me looking at the contact sheets.)
- **Decision:** `REF_MODE = "portrait_crop"` in `pipeline/keyframes.py`. Lesson: a reference image passes on its composition, not just the face.

## E6. Two character references in one shot
- **Hypothesis:** giving both references for the shoulder-tap shot (s05) keeps both people right.
- **Change:** attempt 1: both references → attempt 2: driver reference only, passenger as "a hand in a green sleeve" → attempt 3: no reference, the hand as the subject of the prompt.
- **Result:** attempt 1: the passenger wore the driver's brown cardigan (the clothes swapped). Attempt 2: the driver facing the camera, no hand at all.
  Attempt 3: exactly the shot, a green sleeve and a hand on the brown cardigan, seen from the back seat.
- **Evidence:** the shot's `notes` field in storyboard.json and the three files `outputs/keyframes/s05-*.png`.
- **Decision:** one reference per image at most. For a gesture, describe the gesture and drop the identity reference. I kept the rule of at most 3 attempts per shot.

## E7. Is "hearse" enough for the image model?
- **Hypothesis:** "a long black hearse with white flowers on its roof" draws a funeral car.
- **Change:** v1 prompt with the word "hearse" plus the driver reference → v2 describing the object ("a 1980s funeral limousine with a glass rear compartment"), no reference.
- **Result:** v1 drew a **wooden cart** with the driver standing in it. v2 drew a black funeral car with flower wreaths and the driver at the wheel.
- **Evidence:** storyboard.json s10 `notes`; `outputs/keyframes/s10-*.png`.
- **Decision:** describe what an object looks like, don't name it. The reference was also pulling the frame into a portrait.

## E8. Choosing a score candidate by measurement
- **Hypothesis:** under narration, the best candidate has the least energy in the voice band (300 to 3000 Hz) and the steadiest level.
- **Change:** generated 3 ACE-Step candidates per story (fixed seeds, one batch) and measured voice-band energy share, spectral centroid,
  loudness range (95th minus 10th percentile, 100 ms windows) and the share of near-silent frames.
- **Result:**
  - "The Third Cup" batch (seeds 4242 to 4244): voice-band 0.43 / 0.66 / **0.40**, loudness range 33.3 / 42.0 / **22.5** dB → cand3.
  - "The Taxi Driver" batch (seeds 5151 to 5153): voice-band **0.18** / 0.22 / 0.18, loudness range **16.7** / 22.4 / 23.1 dB → cand1.
  - The Ethio-jazz caption gave far less voice-band energy than the ambient krar caption (0.18 vs 0.40 for the best of each).
- **Evidence:** `outputs/music/candidates/analysis.json`, `outputs/music/candidates/third-cup/analysis.json`.
- **Decision:** cand1 for the film. **Not verified by ear** by me; the user tests are the ear. If testers say the music fights the voice, the next candidate is cand2.

## E9. FLUX.2 klein vs FLUX.1 schnell on the same inputs (the fallback)
- **Hypothesis:** the fallback model is good enough to keep the film going if the main one fails.
- **Change:** s03 (friend waving through the taxi window) was flagged by FLUX.2's safety filter on one run, so the pipeline fell back to FLUX.1 schnell. The same prompt and seed had already succeeded on FLUX.2 earlier.
- **Result:** schnell: 2.7 s vs 9.4 s mean for klein, but a different style (flat cartoon instead of gouache), a **yellow** taxi instead of blue-and-white, and **garbled text** on the shop signs ("COFFER & APRILAUR", "TAXL"). It also cannot take a seed (FAILURES.md F12) or reference images.
- **Evidence:** `outputs/experiments/fallback_style/s03_flux1-schnell_fallback.png` vs `s03_flux2-klein_same_inputs.png`; runs.jsonl.
- **Decision:** the fallback keeps the film from breaking, but its shots must be replaced. Since the cache is content-addressed, the klein image for identical inputs was reused (the cache now matches by key across shot ids).
  Safety flags on the same prompt are not deterministic: s08 in F11 and s03 here.

## E10. Two-pass loudness normalisation
- **Hypothesis:** two-pass `loudnorm` (measure, then apply in linear mode) lands within 0.5 LU of −14 LUFS with true peak ≤ −1 dBTP after ducking.
- **Change:** pass 1 measures the ducked mix; pass 2 applies the measured values.
- **Result:** "The Taxi Driver" final mix: input −19.59 LUFS → **output −14.06 LUFS, −1.00 dBTP**. The first story: −24.15 → −13.95 LUFS, −1.41 dBTP. Offline test runs also land within 1 LU (asserted in `test_full_offline_film`).
- **Evidence:** `outputs/final/report.json` → `loudness`; runs.jsonl `stage=assemble` rows carry `output_I` and `output_TP`.
- **Decision:** keep the two-pass setting; no single-pass fallback needed.

## E11. Pause threshold for the instruction cut on a faster TTS model
- **Hypothesis:** the 0.9 s minimum pause found in E3 works for every TTS model.
- **Change:** when the main TTS quota ran out, `gemini-3.8-flash-lite-tts` voiced the taxi story. s01 came out at 11.3 s with no cut.
- **Result:** the lite model reads the instruction faster (about 5.3 s) and leaves a shorter pause: **0.88 s**, just under the threshold. Lowering it to 0.6 s fixed s01 and changed no other cut. A duration guard was added at the same time: cut only if the clip is longer than 0.13 s per character + 3 s, so a model that does not read the instruction never loses speech at an internal pause.
- **Evidence:** pauses printed in the session (s01: (5.3 s, 0.88 s), (7.64 s, 0.64 s)); `outputs/narration/*.json`; POSTPROC_VERSION 2 → 3.
- **Decision:** threshold 0.6 s + duration guard. Measured rate for Amharic after the cut: 0.12 to 0.14 s per character (used for the offline placeholder too).

## E12. Is the instruction always read aloud?
- **Hypothesis:** every Gemini TTS model reads the inline instruction.
- **Result:** no. With the same prompt format, `gemini-3.8-flash-tts` read it in 21 of 21 lines and `3.8-flash-lite-tts` in most lines.
  `gemini-2.5-flash-preview-tts` sometimes did not (s01 of the third script: 3.6 s, no pause, no cut) and once returned `finishReason: OTHER` with no audio.
- **Evidence:** `outputs/narration/*.json` (`strip_instruction.cut` per line and model).
- **Decision:** the cutter must be conditional (E11's guard), and the final narration uses one model only, for a consistent voice (FAILURES.md F13).

## E13. Does caching make a re-run free?
- **Hypothesis:** a re-run with an unchanged storyboard makes no model calls, and editing one narration line makes exactly one TTS call.
- **Change:** automated test on the offline pipeline, plus real runs.
- **Result:** test passes (`tests/test_pipeline.py::test_rerun_is_all_cache_hits_and_one_edit_rebuilds_one_shot`). In live runs, the
  rebuild after restoring s03 logged 10/10 keyframe cache hits and 0 calls; the whole session logged 143 cache hits vs 121 generations.
- **Evidence:** runs.jsonl `status: cache_hit`.
- **Decision:** this is the property the walkthrough demonstrates.

## E14. Slower delivery to fix pronunciation (from user test 1)
- **Hypothesis:** the testers' weak words (እንዲያቆምለት, ትከሻውን, በድንጋጤ) improve if the TTS is told to speak slowly and syllable by syllable.
- **Change:** a per-line `narration.style` on s04, s05, s06 (3.8 Flash-Lite TTS, voice Puck); everything else unchanged.
- **Result (measured length):** s04 3.6 → 3.8 s, s05 2.0 → 3.8 s, s06 6.9 → **15.5 s**. On s06 "slowly" stretched the whole line, including the scream.
  A second s06 instruction ("clearly ... second sentence with sudden alarm and fast") gave 5.9 s. Also, the longer instruction moved the
  instruction/line pause to about 11.9 s in the raw clip, past the old cutter window, so the cutter now picks the pause by expected length;
  the 7 unchanged lines kept identical cut points (7.16, 6.70, 7.34, 7.36, 7.20, 6.72, 6.56 s).
- **Evidence:** `outputs/narration/s04-*.json`, `s05-*.json`, `s06-*.json`; runs.jsonl narration rows of the two runs.
- **Decision:** keep the slow style on s04 and s05, the "clear but fast" style on s06. **Whether the words now sound right is for test 2 to say**, not me.

<!-- planned, not run: Wan 2.2 vs Ken Burns on the same keyframe; blind preference test. Not claimed. -->
