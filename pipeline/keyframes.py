"""Stage 3: reference sheets, then one keyframe per shot conditioned on them.

Consistency comes from three things the model gets every time:
  1. the same character description text,
  2. the same style block,
  3. the character's reference image (FLUX.2 klein accepts reference images; FLUX.1 schnell does not,
     so on fallback only 1 and 2 apply).
"""
from __future__ import annotations

import io
from pathlib import Path

from .common import STAGE_VERSIONS, Ctx, ProviderError, file_sha, record_cache_hit, sha, timed_call, write_json
from . import providers


def _img_models(ctx: Ctx) -> list[str]:
    return ctx.storyboard["models"]["image"]["models"]


def _generate(ctx: Ctx, *, stage: str, shot_id: str, prompt: str, seed: int, refs: list[bytes], key: str) -> tuple[bytes, str]:
    img = ctx.storyboard["models"]["image"]
    if ctx.offline:
        ctx.record(stage=stage, shot=shot_id, provider="offline", model="placeholder", status="ok", seed=seed,
                   cache_hit=False, latency_s=0.0, cache_key=key[:16])
        return providers.placeholder_image(shot_id, seed, img["size"]), "offline-placeholder"
    for model in img["models"]:
        use_refs = refs if "flux-2" in model else []
        try:
            data = timed_call(ctx, stage=stage, shot=shot_id, provider="cloudflare", model=model,
                              params={"seed": seed, "steps": img["steps"], "size": img["size"], "n_refs": len(use_refs),
                                      "prompt": prompt[:400]},
                              cache_key=key,
                              fn=lambda m=model, r=use_refs: providers.cf_image(m, prompt, seed=seed, steps=img["steps"],
                                                                                size=img["size"], refs=r))
            return data, model
        except ProviderError as e:
            ctx.log(f"  {stage} {shot_id}: {model} failed ({str(e)[:140]}), trying next model")
    raise ProviderError(f"{stage} {shot_id}: every image model failed")


REF_MODE = "portrait_crop"  # E5: the full sheet made FLUX.2 copy the sheet layout; the portrait half does not


def _ref_portrait(path: Path) -> bytes:
    """Right half of the reference sheet = the head-and-shoulders portrait. Identity without the sheet layout."""
    from PIL import Image

    im = Image.open(path).convert("RGB")
    im = im.crop((im.width // 2, 0, im.width, im.height))
    im.thumbnail((512, 512))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _to_png(data: bytes, max_side: int | None = None) -> bytes:
    from PIL import Image

    im = Image.open(io.BytesIO(data)).convert("RGB")
    if max_side and max(im.size) > max_side:
        im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def reference_sheets(ctx: Ctx) -> dict[str, Path]:
    sb = ctx.storyboard
    d = ctx.stage_dir("reference")
    out = {}
    for c in sb["characters"]:
        prompt = (f"character reference sheet: {c['description']}. Full-body front view on the left and a head-and-shoulders "
                  f"portrait on the right, plain warm cream background, even soft light. {sb['style_block']}")
        key = sha("reference", STAGE_VERSIONS["reference"], prompt, c["seed"], sb["models"]["image"], ctx.mode)
        path = d / f"{c['id']}-{key[:10]}.png"
        if path.exists() and "reference" not in ctx.force:
            record_cache_hit(ctx, stage="reference", shot=c["id"], model=_img_models(ctx)[0], cache_key=key, output=path)
        else:
            data, model = _generate(ctx, stage="reference", shot_id=c["id"], prompt=prompt, seed=c["seed"], refs=[], key=key)
            path.write_bytes(_to_png(data))
            write_json(path.with_suffix(".json"), {"model": model, "prompt": prompt, "seed": c["seed"]})
            ctx.log(f"  reference {c['id']}: {model} -> {path.name}")
        out[c["id"]] = path
    return out


def shot_prompt(sb: dict, shot: dict) -> str:
    chars = {c["id"]: c for c in sb["characters"]}
    who = " ".join(
        f"The {cid} (same face and clothes as reference image {i + 1}) is {chars[cid]['description']}."
        for i, cid in enumerate(shot["characters"])
    )
    scene = " One single scene filling the whole frame, not a character sheet." if shot["characters"] else ""
    return f"{shot['image_prompt']}. {who}{scene} {sb['style_block']}".replace("..", ".").strip()


def key_for(ctx: Ctx, shot: dict, refs: dict[str, Path]) -> str:
    sb = ctx.storyboard
    ref_hashes = [file_sha(refs[c]) for c in shot["characters"] if c in refs]
    return sha("keyframe", STAGE_VERSIONS["keyframes"], shot_prompt(sb, shot), shot["seed"], sb["models"]["image"],
               ref_hashes, REF_MODE, ctx.mode)


def run(ctx: Ctx) -> dict[str, Path]:
    sb = ctx.storyboard
    refs = reference_sheets(ctx)
    d = ctx.stage_dir("keyframes")
    out = {}
    for shot in sb["shots"]:
        key = key_for(ctx, shot, refs)
        path = d / f"{shot['id']}-{key[:10]}.png"
        if not path.exists() and "keyframes" not in ctx.force:
            # content-addressed: same inputs under another shot id (e.g. after reordering shots) is the same image
            twin = next((p for p in d.glob(f"*-{key[:10]}.png") if not p.name.endswith("-fallback.png")), None)
            if twin:
                import shutil
                shutil.copy(twin, path)
                if twin.with_suffix(".json").exists():
                    shutil.copy(twin.with_suffix(".json"), path.with_suffix(".json"))
        if path.exists() and "keyframes" not in ctx.force:
            record_cache_hit(ctx, stage="keyframes", shot=shot["id"], model=_img_models(ctx)[0], cache_key=key, output=path)
            out[shot["id"]] = path
            continue
        if not ctx.shot_selected(shot["id"]):
            prev = sorted(d.glob(f"{shot['id']}-*.png"), key=lambda p: p.stat().st_mtime)
            if prev:
                ctx.log(f"  keyframe {shot['id']}: not in --only, using previous {prev[-1].name}")
                out[shot["id"]] = prev[-1]
                continue
        prompt = shot_prompt(sb, shot)
        ref_bytes = [_ref_portrait(refs[c]) for c in shot["characters"] if c in refs]
        try:
            data, model = _generate(ctx, stage="keyframes", shot_id=shot["id"], prompt=prompt, seed=shot["seed"],
                                    refs=ref_bytes, key=key)
        except ProviderError as e:
            # Keep the film moving: a labelled placeholder, written under a name that is never a cache hit.
            ctx.log(f"  keyframe {shot['id']}: {e}; using placeholder so assembly can finish")
            ctx.record(stage="keyframes", shot=shot["id"], provider="offline", model="placeholder", status="fallback",
                       cache_hit=False, latency_s=0.0, cache_key=key[:16], error=str(e)[:300])
            fb = d / f"{shot['id']}-{key[:10]}-fallback.png"
            fb.write_bytes(providers.placeholder_image(shot["id"], shot["seed"], sb["models"]["image"]["size"]))
            out[shot["id"]] = fb
            continue
        path.write_bytes(_to_png(data))
        write_json(path.with_suffix(".json"), {"model": model, "prompt": prompt, "seed": shot["seed"],
                                               "refs": [c for c in shot["characters"] if c in refs]})
        out[shot["id"]] = path
        ctx.log(f"  keyframe {shot['id']}: {model} -> {path.name}")
    return out

