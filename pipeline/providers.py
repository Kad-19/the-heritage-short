"""Thin clients for each hosted model, plus offline placeholders with the same contract.

Every function either returns bytes/data or raises ProviderError(retryable=...).
Retries, fallbacks and logging live in the stages, not here.
"""
from __future__ import annotations

import base64
import io
import json
import re
import wave

import numpy as np
import requests

from .common import ProviderError, secret

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
CF_BASE = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
TIMEOUT = 120


# ---------------------------------------------------------------- errors

def _raise_for(resp: requests.Response, provider: str) -> None:
    if resp.ok:
        return
    status = resp.status_code
    body = resp.text[:600]
    retry_after = None
    if "Retry-After" in resp.headers:
        try:
            retry_after = float(resp.headers["Retry-After"])
        except ValueError:
            pass
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', resp.text)
    if m:
        retry_after = float(m.group(1))
    retryable = status == 429 or status >= 500
    # A daily quota exhaustion will not clear with backoff; treat it as final so the stage falls back.
    if status == 429 and re.search(r"per ?day|PerDay|daily", resp.text, re.I):
        retryable = False
    raise ProviderError(f"{provider} HTTP {status}: {body}", retryable=retryable, status=status,
                        retry_after=min(retry_after, 90) if retry_after else None)


def _post(url: str, provider: str, **kw) -> requests.Response:
    try:
        resp = requests.post(url, timeout=TIMEOUT, **kw)
    except (requests.ConnectionError, requests.Timeout) as e:
        raise ProviderError(f"{provider} network error: {e}", retryable=True) from e
    _raise_for(resp, provider)
    return resp


# ---------------------------------------------------------------- Gemini

def _gemini_key() -> str:
    k = secret("GEMINI_API_KEY")
    if not k:
        raise ProviderError("GEMINI_API_KEY missing", retryable=False)
    return k


def gemini_list_models() -> list[dict]:
    out, token = [], None
    while True:
        params = {"pageSize": 200}
        if token:
            params["pageToken"] = token
        r = requests.get(f"{GEMINI_BASE}/models", params=params, headers={"x-goog-api-key": _gemini_key()}, timeout=60)
        _raise_for(r, "gemini")
        j = r.json()
        out.extend(j.get("models", []))
        token = j.get("nextPageToken")
        if not token:
            return out


def gemini_text(model: str, prompt: str, *, json_mode: bool = False, seed: int | None = None, temperature: float = 0.2) -> str:
    cfg: dict = {"temperature": temperature}
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    if seed is not None:
        cfg["seed"] = seed
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": cfg}
    r = _post(f"{GEMINI_BASE}/models/{model}:generateContent", "gemini",
              headers={"x-goog-api-key": _gemini_key(), "Content-Type": "application/json"}, data=json.dumps(body))
    j = r.json()
    try:
        parts = j["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    except (KeyError, IndexError) as e:
        raise ProviderError(f"gemini: unexpected response {str(j)[:300]}", retryable=True) from e


def gemini_tts(model: str, text: str, *, voice: str, style: str) -> tuple[bytes, int]:
    """Return (pcm16 mono bytes, sample_rate)."""
    prompt = f"{style}:\n{text}" if style else text
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }
    r = _post(f"{GEMINI_BASE}/models/{model}:generateContent", "gemini-tts",
              headers={"x-goog-api-key": _gemini_key(), "Content-Type": "application/json"}, data=json.dumps(body))
    j = r.json()
    try:
        part = next(p for p in j["candidates"][0]["content"]["parts"] if "inlineData" in p)
    except (KeyError, IndexError, StopIteration) as e:
        # Seen in practice: the model occasionally returns text instead of audio. Retrying usually fixes it.
        raise ProviderError(f"gemini-tts: no audio in response {str(j)[:300]}", retryable=True) from e
    mime = part["inlineData"].get("mimeType", "")
    m = re.search(r"rate=(\d+)", mime)
    rate = int(m.group(1)) if m else 24000
    data = base64.b64decode(part["inlineData"]["data"])
    if data[:4] == b"RIFF":  # already a wav
        with wave.open(io.BytesIO(data)) as w:
            return w.readframes(w.getnframes()), w.getframerate()
    return data, rate


# ---------------------------------------------------------------- Cloudflare Workers AI

def cf_image(model: str, prompt: str, *, seed: int, steps: int, size: int, refs: list[bytes] | None = None) -> bytes:
    acct, token = secret("CLOUDFLARE_ACCOUNT_ID"), secret("CLOUDFLARE_API_TOKEN")
    if not acct or not token:
        raise ProviderError("CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN missing", retryable=False)
    url = CF_BASE.format(account=acct, model=model)
    headers = {"Authorization": f"Bearer {token}"}
    if "flux-2" in model:
        # FLUX.2 on Workers AI takes multipart form data and up to 4 reference images.
        fields = {"prompt": (None, prompt), "seed": (None, str(seed)), "width": (None, str(size)),
                  "height": (None, str(size)), "steps": (None, str(steps))}
        for i, ref in enumerate((refs or [])[:4]):
            fields[f"input_image_{i}"] = (f"ref{i}.png", ref, "image/png")
        r = _post(url, "cloudflare", headers=headers, files=fields)
    else:
        # FLUX.1 schnell on Workers AI rejects a "seed" field (FAILURES.md F12), so it is not reproducible by seed.
        body = {"prompt": prompt[:2048], "steps": min(steps, 8)}
        r = _post(url, "cloudflare", headers={**headers, "Content-Type": "application/json"}, data=json.dumps(body))
    if r.headers.get("Content-Type", "").startswith("image/"):
        return r.content
    j = r.json()
    img = (j.get("result") or {}).get("image")
    if not img:
        raise ProviderError(f"cloudflare: no image in response {str(j)[:300]}", retryable=False)
    return base64.b64decode(img)


# ---------------------------------------------------------------- offline placeholders

def placeholder_tts(text: str, rate: int = 24000) -> tuple[bytes, int]:
    """A soft murmur whose length follows the text, so timing logic is exercised with no keys."""
    dur = max(1.5, len(text.replace(" ", "")) * 0.13)  # measured Amharic TTS rate
    t = np.arange(int(dur * rate)) / rate
    syll = 0.5 + 0.5 * np.sin(2 * np.pi * 4.0 * t) ** 2
    env = np.minimum(1, np.minimum(t / 0.1, (dur - t) / 0.2))
    sig = 0.15 * np.sin(2 * np.pi * 180 * t) * syll * env
    return (np.clip(sig, -1, 1) * 32767).astype("<i2").tobytes(), rate


def placeholder_image(label: str, seed: int, size: int) -> bytes:
    from PIL import Image, ImageDraw

    rng = np.random.default_rng(seed)
    c1, c2 = rng.integers(40, 200, 3), rng.integers(40, 200, 3)
    grad = np.linspace(0, 1, size)[:, None, None]
    arr = (c1 * (1 - grad) + c2 * grad).astype(np.uint8)
    arr = np.repeat(arr, size, axis=1)
    im = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(im)
    d.rectangle([size * 0.1, size * 0.42, size * 0.9, size * 0.58], fill=(0, 0, 0))
    d.text((size * 0.13, size * 0.47), f"PLACEHOLDER  {label}"[:60], fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- wav helpers

def write_wav(path, pcm: bytes, rate: int, channels: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    tmp.replace(path)


def wav_duration(path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / float(w.getframerate())


def read_wav_mono(path) -> tuple[np.ndarray, int]:
    with wave.open(str(path)) as w:
        n, ch, rate = w.getnframes(), w.getnchannels(), w.getframerate()
        a = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, rate


def trim_silence(pcm: bytes, rate: int, thresh: float = 0.01, pad_s: float = 0.08) -> bytes:
    """Trim leading/trailing near-silence from TTS so shot timing is driven by speech, not padding."""
    a = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    if a.size == 0:
        return pcm
    win = max(1, int(rate * 0.02))
    energy = np.sqrt(np.convolve(a ** 2, np.ones(win) / win, mode="same"))
    idx = np.where(energy > thresh)[0]
    if idx.size == 0:
        return pcm
    pad = int(pad_s * rate)
    s, e = max(0, idx[0] - pad), min(a.size, idx[-1] + pad)
    return (a[s:e] * 32768).clip(-32768, 32767).astype("<i2").tobytes()



def read_wav_pcm(path) -> tuple[bytes, int]:
    with wave.open(str(path)) as w:
        return w.readframes(w.getnframes()), w.getframerate()
