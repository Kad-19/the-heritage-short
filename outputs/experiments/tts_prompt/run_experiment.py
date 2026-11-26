"""EXP: does the way the delivery instruction is sent change what Gemini TTS speaks? (shot s05, voice Sulafat)"""
import numpy as np, base64, json, requests, time
from pathlib import Path
import sys; sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from pipeline.common import load_env, secret, REPO_ROOT
from pipeline.providers import write_wav, trim_silence
load_env(REPO_ROOT)
KEY = secret("GEMINI_API_KEY")
OUT = Path(__file__).parent
text = "የመጀመሪያው ሲኒ፣ አቦል፣ ለወሬ ነበር።"
style_long = "Read this Amharic line in a warm, slow, gentle voice, like a young woman quietly remembering her grandmother"
variants = {
    "A_long_instruction_newline": {"contents": [{"parts": [{"text": f"{style_long}:\n{text}"}]}]},
    "B_short_say_colon": {"contents": [{"parts": [{"text": f"Say warmly and slowly: {text}"}]}]},
    "C_system_instruction": {"systemInstruction": {"parts": [{"text": style_long}]}, "contents": [{"parts": [{"text": text}]}]},
    "D_text_only": {"contents": [{"parts": [{"text": text}]}]},
}

def blocks(pcm, r):
    a = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    win = int(r * 0.05); e = np.sqrt(np.convolve(a ** 2, np.ones(win) / win, "same"))[::win]
    out, on = [], False
    for i, v in enumerate(e):
        t = i * 0.05
        if v > 0.02 and not on: on, st = True, t
        if v <= 0.02 and on: on = False; out.append((st, t))
    m = []
    for s in out:
        if m and s[0] - m[-1][1] < 0.6: m[-1] = (m[-1][0], s[1])
        else: m.append(s)
    return [(round(a, 2), round(b, 2)) for a, b in m]

res = {}
for name, body in variants.items():
    body["generationConfig"] = {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Sulafat"}}}}
    for attempt in range(4):
        t0 = time.time()
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash-tts:generateContent",
                          headers={"x-goog-api-key": KEY}, json=body, timeout=120)
        dt = time.time() - t0
        if r.status_code in (429, 503):
            time.sleep(20 * (attempt + 1)); continue
        break
    if not r.ok:
        print(name, "HTTP", r.status_code, r.text[:200]); res[name] = {"status": r.status_code}; continue
    part = next(p for p in r.json()["candidates"][0]["content"]["parts"] if "inlineData" in p)
    pcm = trim_silence(base64.b64decode(part["inlineData"]["data"]), 24000)
    dur = len(pcm) / 2 / 24000
    write_wav(OUT / f"{name}.wav", pcm, 24000)
    res[name] = {"duration_s": round(dur, 2), "speech_blocks": blocks(pcm, 24000), "latency_s": round(dt, 2), "attempts": attempt + 1}
    print(name, res[name], flush=True)
    with open(REPO_ROOT / "runs.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "run_id": "exp-tts-prompt", "mode": "live",
                            "stage": "experiment:tts_prompt", "shot": "s05", "provider": "gemini", "model": "gemini-3.8-flash-tts",
                            "params": {"variant": name, "voice": "Sulafat"}, "seed": None, "status": "ok", "cache_hit": False,
                            "latency_s": round(dt, 3), "duration_s": round(dur, 2)}, ensure_ascii=False) + "\n")
    time.sleep(7)
(OUT / "results.json").write_text(json.dumps(res, indent=2))
