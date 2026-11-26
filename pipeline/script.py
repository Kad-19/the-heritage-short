"""Stage 1: script check.

The narration lines are written by hand in storyboard.json (Amharic + English subtitle).
This stage asks a text model to back-translate each Amharic line *without seeing the subtitle*,
then to judge whether the two mean the same thing. It catches mistranslations before we spend
TTS and image quota on them, and gives an estimated speaking time per line.

Output: outputs/script/<shot>-<key>.json per shot and outputs/script/script.md (human readable).
"""
from __future__ import annotations

import json

from .common import STAGE_VERSIONS, Ctx, ProviderError, record_cache_hit, sha, timed_call, write_json
from . import providers

PROMPT = """You are checking narration for a short film. The narration language is Amharic.
1. Translate this Amharic line into natural English, without guessing from any other text:
   "{am}"
2. Then compare your translation with the intended English subtitle:
   "{en}"
Return JSON only: {{"back_translation": str, "meaning_match": "same"|"close"|"different", "issues": str}}
"issues" should name any wrong word, odd grammar or a better Amharic phrasing, or be "" if none."""


def run(ctx: Ctx) -> dict:
    sb = ctx.storyboard
    d = ctx.stage_dir("script")
    models = sb["models"]["text"]["models"]
    results = {}
    for shot in sb["shots"]:
        n = shot["narration"]
        key = sha("script", STAGE_VERSIONS["script"], n["text"], n["subtitle_en"], models, ctx.mode)
        path = d / f"{shot['id']}-{key[:10]}.json"
        if path.exists() and "script" not in ctx.force:
            record_cache_hit(ctx, stage="script", shot=shot["id"], model=models[0], cache_key=key, output=path)
            results[shot["id"]] = json.loads(path.read_text(encoding="utf-8"))
            continue
        if not ctx.shot_selected(shot["id"]) and not ctx.offline:
            ctx.log(f"  script {shot['id']}: skipped (not in --only)")
            continue
        res = None
        if ctx.offline:
            res = {"back_translation": "(offline placeholder)", "meaning_match": "unchecked", "issues": "", "model": "offline"}
            ctx.record(stage="script", shot=shot["id"], provider="offline", model="placeholder", status="ok",
                       cache_hit=False, latency_s=0.0, cache_key=key[:16])
        else:
            last_err = None
            for model in models:
                try:
                    txt = timed_call(ctx, stage="script", shot=shot["id"], provider="gemini", model=model,
                                     params={"task": "back_translate", "seed": 7, "temperature": 0.2},
                                     cache_key=key,
                                     fn=lambda m=model: providers.gemini_text(m, PROMPT.format(am=n["text"], en=n["subtitle_en"]),
                                                                              json_mode=True, seed=7))
                    res = json.loads(txt)
                    res["model"] = model
                    break
                except (ProviderError, json.JSONDecodeError) as e:
                    last_err = e
                    ctx.log(f"  script {shot['id']}: {model} failed ({str(e)[:120]}), trying next model")
            if res is None:
                ctx.log(f"  script {shot['id']}: all text models failed, continuing without a check ({last_err})")
                continue
        words = len(n["subtitle_en"].split())
        res["subtitle_en"] = n["subtitle_en"]
        res["text"] = n["text"]
        res["est_seconds_at_2_3_wps"] = round(words / 2.3, 1)
        write_json(path, res)
        results[shot["id"]] = res
        ctx.log(f"  script {shot['id']}: {res.get('meaning_match')} - {res.get('back_translation', '')[:70]}")

    # human-readable report
    lines = ["# Script check (generated)", "", "| shot | match | back-translation | issues |", "|---|---|---|---|"]
    for shot in sb["shots"]:
        r = results.get(shot["id"], {})
        lines.append(f"| {shot['id']} | {r.get('meaning_match', '-')} | {r.get('back_translation', '-')} | {r.get('issues', '')} |")
    (d / "script.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return results
