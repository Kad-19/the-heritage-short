# Kaggle script (GPU T4, internet on): generate 3 ACE-Step 1.5 candidates for the score.
# Pushed and polled by pipeline/kaggle_job.py; outputs land in outputs/music/candidates/.
#
# Version 2. Version 1 failed: the Kaggle image runs Python 3.13 and ACE-Step 1.5 requires <3.13
# (FAILURES.md F9). Here `uv sync` builds the project's own Python 3.12 environment.
import glob, json, os, subprocess, time, traceback

OUT = "/kaggle/working"
REPO = "/kaggle/ace15"
meta = {"attempts": []}
CAPTION = "__CAPTION__"  # filled from storyboard.json music.caption by pipeline/kaggle_job.py
BPM, KEY, SEED = "__BPM__", "__KEY__", "__SEED__"

GEN = r'''
import json, time, sys
from acestep.handler import AceStepHandler
from acestep.llm_inference import LLMHandler
from acestep.inference import GenerationParams, GenerationConfig, generate_music
m = {}
t0 = time.time()
dit = AceStepHandler()
dit.initialize_service(project_root="/kaggle/ace15", config_path="acestep-v15-turbo", device="cuda")
m["dit_load_s"] = round(time.time() - t0, 1)
llm = LLMHandler()
try:
    t0 = time.time()
    llm.initialize(checkpoint_dir="/kaggle/ace15/checkpoints", lm_model_path="acestep-5Hz-lm-0.6B", backend="pt", device="cuda")
    m["lm_load_s"] = round(time.time() - t0, 1); thinking = True
except Exception as e:
    m["lm_error"] = str(e)[:500]; thinking = False
params = GenerationParams(caption=sys.argv[1], lyrics="[Instrumental]", instrumental=True, bpm=int(sys.argv[2]), keyscale=sys.argv[3],
                          duration=80, inference_steps=8, shift=3.0, thinking=thinking)
config = GenerationConfig(batch_size=3, use_random_seed=False, seeds=[int(sys.argv[4]), int(sys.argv[4]) + 1, int(sys.argv[4]) + 2], audio_format="wav")
t0 = time.time()
res = generate_music(dit, llm, params, config, save_dir="/kaggle/working")
m["gen_s"] = round(time.time() - t0, 1)
m["success"] = bool(res.success)
m["error"] = getattr(res, "error", None)
m["audios"] = [{"path": a.get("path"), "key": a.get("key"), "seed": (a.get("params") or {}).get("seed")} for a in (res.audios or [])]
json.dump(m, open("/kaggle/working/gen_meta.json", "w"), indent=2, default=str)
print(json.dumps(m, default=str))
'''


def sh(cmd, timeout=3000):
    t0 = time.time()
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    meta["attempts"].append({"cmd": cmd[:160], "rc": p.returncode, "s": round(time.time() - t0, 1),
                             "tail": (p.stdout + p.stderr)[-2500:]})
    json.dump(meta, open(f"{OUT}/meta.json", "w"), indent=2)
    return p.returncode == 0


t_all = time.time()
try:
    sh("nvidia-smi --query-gpu=name,memory.total --format=csv")
    ok = sh(f"pip install -q uv && git clone --depth 1 https://github.com/ACE-Step/ACE-Step-1.5 {REPO}")
    ok = ok and sh(f"cd {REPO} && uv sync 2>&1 | tail -20")
    open(f"{REPO}/gen_heritage.py", "w").write(GEN)
    ok = ok and sh(f'cd {REPO} && uv run python gen_heritage.py "{CAPTION}" {BPM} "{KEY}" {SEED} 2>&1 | tail -60')
    # rename outputs so the pipeline can pick one by name
    for i, p in enumerate(sorted(glob.glob(f"{OUT}/*.wav"))):
        os.rename(p, f"{OUT}/acestep_cand{i + 1}.wav")
    meta["ok"] = ok
except Exception:
    meta["ok"] = False
    meta["error"] = traceback.format_exc()[-3000:]
meta["total_seconds"] = round(time.time() - t_all, 1)
meta["files"] = sorted(os.path.basename(p) for p in glob.glob(f"{OUT}/*.wav"))
json.dump(meta, open(f"{OUT}/meta.json", "w"), indent=2)
print(json.dumps({k: meta.get(k) for k in ("ok", "files", "total_seconds")}))
