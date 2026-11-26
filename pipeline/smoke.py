"""Smoke test: call each provider once with a tiny request and log latency to runs.jsonl.

Also lists the Gemini models this key can see, so the model ids in storyboard.json can be checked
against what actually exists today (the brief warns that names move).
"""
from __future__ import annotations

import time

from .common import Ctx, ProviderError, secret, write_json
from . import providers


def _try(ctx: Ctx, stage: str, provider: str, model: str, fn) -> tuple[bool, str]:
    t0 = time.time()
    try:
        res = fn()
        dt = time.time() - t0
        ctx.record(stage="smoke:" + stage, shot=None, provider=provider, model=model, status="ok", cache_hit=False,
                   latency_s=round(dt, 3))
        return True, f"ok {dt:.2f}s {res}"
    except Exception as e:  # noqa: BLE001
        dt = time.time() - t0
        ctx.record(stage="smoke:" + stage, shot=None, provider=provider, model=model, status="error", cache_hit=False,
                   latency_s=round(dt, 3), error=str(e)[:400])
        return False, f"FAIL {dt:.2f}s {str(e)[:200]}"


def run(ctx: Ctx) -> int:
    sb = ctx.storyboard
    report = {"gemini_models": [], "results": {}}
    if ctx.offline:
        print("offline: nothing to smoke-test")
        return 0
    if secret("GEMINI_API_KEY"):
        try:
            ms = providers.gemini_list_models()
            names = [m["name"].removeprefix("models/") for m in ms]
            report["gemini_models"] = names
            print("Gemini models visible to this key (tts / flash):")
            for n in names:
                if "tts" in n or "flash" in n:
                    print("   ", n)
        except ProviderError as e:
            print("Gemini list models failed:", e)
        for m in sb["models"]["text"]["models"]:
            ok, msg = _try(ctx, "text", "gemini", m, lambda m=m: providers.gemini_text(m, "Reply with the single word: ready")[:20])
            report["results"][m] = msg
            print(f"text  {m:40s} {msg}")
        for m in sb["models"]["tts"]["models"]:
            ok, msg = _try(ctx, "tts", "gemini", m, lambda m=m: "%d bytes" % len(
                providers.gemini_tts(m, "ሰላም።", voice=sb["models"]["tts"]["voice"], style="Say warmly")[0]))
            report["results"][m] = msg
            print(f"tts   {m:40s} {msg}")
    else:
        print("GEMINI_API_KEY missing: skipped Gemini")
    if secret("CLOUDFLARE_API_TOKEN"):
        for m in sb["models"]["image"]["models"]:
            ok, msg = _try(ctx, "image", "cloudflare", m, lambda m=m: "%d bytes" % len(
                providers.cf_image(m, "a clay coffee pot on a wooden table, gouache illustration", seed=1, steps=4, size=512)))
            report["results"][m] = msg
            print(f"image {m:40s} {msg}")
    else:
        print("CLOUDFLARE_API_TOKEN missing: skipped Cloudflare")
    if secret("KAGGLE_USERNAME") and secret("KAGGLE_KEY"):
        import requests

        ok, msg = _try(ctx, "kaggle", "kaggle", "api", lambda: requests.get(
            "https://www.kaggle.com/api/v1/kernels/list", params={"user": secret("KAGGLE_USERNAME"), "pageSize": 1},
            auth=(secret("KAGGLE_USERNAME"), secret("KAGGLE_KEY")), timeout=30).raise_for_status() or "authenticated")
        report["results"]["kaggle"] = msg
        print(f"kaggle api                                     {msg}")
    else:
        print("KAGGLE_USERNAME/KAGGLE_KEY missing: skipped Kaggle")
    write_json(ctx.out / "smoke.json", report)
    return 0
