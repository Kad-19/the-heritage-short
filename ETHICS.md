# ETHICS

## 1. Consent

**No real person is shown, voiced or named in this film.**

| character | real person? | likeness | voice | consent |
|---|---|---|---|---|
| passenger | no, fictional | generated from a text description only; no photo of anyone used | none of his own (the narrator tells the story) | not needed |
| driver | no, fictional | generated from a text description only | none of his own | not needed |
| narrator | no | n/a | Gemini TTS prebuilt voice "Puck", a stock synthetic voice, **not a clone** of anyone | not needed |
| friend on the pavement, extras | no | generated | none | not needed |

- The story is a **traditional joke with no known author** (the taxi driver who used to drive a hearse), retold in Amharic and set in Addis Ababa. The Amharic wording was written by me (a native speaker), not taken from any comedian's routine. The end card says "A traditional joke, retold. The characters are fictional."
- No real family's private story is told, so no private details were sent to any free endpoint.
- The first story drafted on the night ("The Third Cup", `docs/storyboard-v1-the-third-cup.json`) also had only fictional characters and a stock voice ("Sulafat").
- The schema enforces this. Each character has a `real_person` flag. If it is `true`, `pipeline/validate.py` refuses to run unless this file contains a line `consent:<character id>` with the record. No such line exists, because no character is real.

## 2. Licences of models and outputs

| stage | model / tool | licence / terms | output use |
|---|---|---|---|
| script check | Gemini 3.5 Flash-Lite (fallback 3.8 Flash, 3.1 Flash-Lite), Gemini API free tier | Gemini API Terms; free-tier inputs may be used by Google to improve products | text only, used for checking |
| narration | Gemini 3.8 Flash TTS, voice Puck (drafts also used 3.8 Flash-Lite TTS and 2.5 Flash Preview TTS) | Gemini API Terms; Google does not claim ownership of generated output | narration audio in the film |
| keyframes | FLUX.2 klein 4B on Cloudflare Workers AI (fallback FLUX.1 schnell) | FLUX.2 klein 4B: Apache 2.0. FLUX.1 schnell: Apache 2.0. Cloudflare Workers AI terms | images in the film |
| moving shots | Wan 2.2 TI2V-5B (when a clip exists) | Apache 2.0 | clips in the film |
| music | ACE-Step 1.5 turbo (run on Kaggle) | MIT; outputs may be used commercially | the score (candidate 1) |
| music fallback | procedural score in `pipeline/music.py` | my own code, no model | score |
| assembly | FFmpeg (via imageio-ffmpeg), Pillow | LGPL/GPL build of FFmpeg, used as a tool; Pillow HPND | the edit |
| fonts | Arial / Ebrima (Windows system fonts) | system font licences, used for rendering only | subtitles, end card |

The repository code is mine and released under the MIT licence (see `LICENSE`).

## 3. Labelling plan

- **In the film:** the last 3.5 s are an end card that says **"Made with AI"**, names the models (voice, pictures, score) and says **"A traditional joke, retold. The characters are fictional."** It is in both aspect ratios.
- **On the platform:** when posting on TikTok / Instagram / YouTube, switch on the platform's AI-generated content label. The post text also says it was made with AI.
- **Provenance:** no watermark or metadata is removed. Images and audio are passed through as generated, apart from cropping, scaling and loudness changes.
- **Style:** prompts describe qualities (warm gouache, soft grain, golden light) and never name a living artist.
- **Painterly, not photo-real:** a deliberate choice, so nobody mistakes the film for footage of real people or a real accident (it shows a taxi swerving).

## 4. Data sent to free endpoints

Only the storyboard text (fictional story, generic descriptions) and generated audio went to Google and Cloudflare. No photos of family, no names of real people, no private details.
