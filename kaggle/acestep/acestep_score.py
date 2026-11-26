# Kaggle script (GPU T4, internet on): generate 3 ACE-Step candidates for the score.
# Pushed and polled by pipeline/kaggle_job.py; outputs land in outputs/music/candidates/.
# Tries ACE-Step 1.5 first, then the v1 package, and writes everything it tried to meta.json,
# so a failure is still evidence.
import json, os, subprocess, sys, time, traceback, glob, shutil

CAPTION = os.environ.get("CAPTION", "instrumental, gentle Ethiopian tizita-inspired ambient score, solo plucked krar lyre, "
                         "soft bowed masinko string, warm low pad, sparse and intimate, nostalgic, slow, no vocals")
DURATION, BPM, KEY, SEEDS = 80, 72, "C major", [4242, 4243, 4244]
OUT = "/kaggle/working"
meta = {"caption": CAPTION, "duration": DURATION, "bpm": BPM, "key": KEY, "seeds": SEEDS, "attempts": []}


def sh(cmd):
    t0 = time.time()
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    meta["attempts"].append({"cmd": cmd[:200], "rc": p.returncode, "s": round(time.time() - t0, 1),
                             "tail": (p.stdout + p.stderr)[-1500:]})
    return p.returncode == 0


def save():
    json.dump(meta, open(f"{OUT}/meta.json", "w"), indent=2)


t_all = time.time()
try:
    sh("nvidia-smi --query-gpu=name,memory.total --format=csv")
    done = False
    # --- attempt 1: ACE-Step 1.5
    if sh("git clone --depth 1 https://github.com/ACE-Step/ACE-Step-1.5 /kaggle/ace15 && cd /kaggle/ace15 && pip install -q -e ."):
        readme = open("/kaggle/ace15/README.md", encoding="utf-8", errors="ignore").read()
        meta["ace15_readme_head"] = readme[:4000]
        for i, seed in enumerate(SEEDS):
            for cmd in [
                f'cd /kaggle/ace15 && python -m acestep.cli generate --caption "{CAPTION}" --lyrics "[Instrumental]" '
                f'--duration {DURATION} --bpm {BPM} --keyscale "{KEY}" --seed {seed} --output {OUT}/cand{i+1}_seed{seed}.wav',
                f'cd /kaggle/ace15 && python infer.py --caption "{CAPTION}" --lyrics "[Instrumental]" --duration {DURATION} '
                f'--bpm {BPM} --seed {seed} --output {OUT}/cand{i+1}_seed{seed}.wav',
            ]:
                t0 = time.time()
                if sh(cmd) and glob.glob(f"{OUT}/cand{i+1}_*"):
                    meta.setdefault("gen_seconds", []).append(round(time.time() - t0, 1))
                    done = True
                    break
            save()
    # --- attempt 2: ACE-Step v1 python API (known interface)
    if not done and sh("pip install -q git+https://github.com/ace-step/ACE-Step.git"):
        sys.path.insert(0, "")
        from acestep.pipeline_ace_step import ACEStepPipeline
        t0 = time.time()
        pipe = ACEStepPipeline(checkpoint_dir="/kaggle/ckpt", dtype="float16", torch_compile=False, cpu_offload=False)
        meta["v1_load_seconds"] = round(time.time() - t0, 1)
        for i, seed in enumerate(SEEDS):
            t0 = time.time()
            pipe(format="wav", audio_duration=DURATION, prompt=CAPTION, lyrics="[instrumental]", infer_step=60,
                 guidance_scale=15, scheduler_type="euler", cfg_type="apg", omega_scale=10, manual_seeds=[seed],
                 guidance_interval=0.5, guidance_interval_decay=0.0, min_guidance_scale=3, use_erg_tag=True,
                 use_erg_lyric=False, use_erg_diffusion=True, oss_steps=[], guidance_scale_text=0.0,
                 guidance_scale_lyric=0.0, save_path=f"{OUT}/cand{i+1}_seed{seed}.wav")
            meta.setdefault("gen_seconds", []).append(round(time.time() - t0, 1))
            meta["model"] = "ACE-Step v1 (3.5B)"
            save()
        done = True
    meta["ok"] = done
except Exception:
    meta["ok"] = False
    meta["error"] = traceback.format_exc()[-3000:]
meta["total_seconds"] = round(time.time() - t_all, 1)
meta["files"] = sorted(os.path.basename(p) for p in glob.glob(f"{OUT}/cand*"))
save()
for d in ["/kaggle/ace15", "/kaggle/ckpt"]:
    shutil.rmtree(d, ignore_errors=True)
print(json.dumps({k: meta[k] for k in ("ok", "files", "total_seconds")}))
