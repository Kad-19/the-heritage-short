"""Push a GPU script to Kaggle, wait for it, download its outputs. Logs one runs.jsonl line per job.

    python -m pipeline.kaggle_job acestep     # 3 ACE-Step score candidates -> outputs/music/candidates/
    python -m pipeline.kaggle_job wan         # Wan 2.2 clips for outputs/shots/jobs.json -> outputs/shots/
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .common import REPO_ROOT, load_env, secret

JOBS = {
    "acestep": {"dir": "kaggle/acestep", "code": "acestep_score.py", "slug": "heritage-short-acestep",
                "dest": "outputs/music/candidates"},
    "wan": {"dir": "kaggle/wan", "code": "wan_shots.py", "slug": "heritage-short-wan", "dest": "outputs/shots"},
}


def _kaggle(*args: str) -> subprocess.CompletedProcess:
    exe = shutil.which("kaggle") or str(Path(sys.executable).parent / "kaggle")
    return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def log(entry: dict) -> None:
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "mode": "live", **entry}
    with open(REPO_ROOT / "runs.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run(name: str, wait: bool = True, timeout_min: int = 110, push: bool = True) -> int:
    load_env(REPO_ROOT)
    user = secret("KAGGLE_USERNAME")
    if not user or not secret("KAGGLE_KEY"):
        print("KAGGLE_USERNAME / KAGGLE_KEY missing in .env")
        return 1
    os.environ["KAGGLE_USERNAME"], os.environ["KAGGLE_KEY"] = user, secret("KAGGLE_KEY")
    os.environ.setdefault("KAGGLE_API_TOKEN", secret("KAGGLE_API_TOKEN") or secret("KAGGLE_KEY"))  # CLI 2.x
    job = JOBS[name]
    work = REPO_ROOT / "outputs" / "kaggle" / "work" / name
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(REPO_ROOT / job["dir"], work)
    if name == "acestep":  # Kaggle script kernels upload one file, so the storyboard's music block is baked in
        sb = json.loads((REPO_ROOT / "storyboard.json").read_text(encoding="utf-8"))
        m = sb["music"]
        code = work / job["code"]
        txt = code.read_text(encoding="utf-8")
        txt = txt.replace("__CAPTION__", m["caption"].replace('"', "'")).replace("__BPM__", str(m["bpm"]))
        txt = txt.replace("__KEY__", m["key"]).replace("__SEED__", str(m["seed"]))
        code.write_text(txt, encoding="utf-8")
    kid = f"{user}/{job['slug']}"
    (work / "kernel-metadata.json").write_text(json.dumps({
        "id": kid, "title": job["slug"], "code_file": job["code"], "language": "python", "kernel_type": "script",
        "is_private": True, "enable_gpu": True, "enable_internet": True, "machine_shape": "NvidiaTeslaT4",
        "dataset_sources": [], "competition_sources": [], "kernel_sources": []}, indent=2))
    t0 = time.time()
    p = _kaggle("kernels", "push", "-p", str(work)) if push else subprocess.CompletedProcess([], 0, "fetch only", "")
    print(p.stdout.strip(), p.stderr.strip()[-500:])
    if p.returncode != 0:
        log({"stage": f"kaggle:{name}", "provider": "kaggle", "model": name, "status": "error",
             "error": (p.stdout + p.stderr)[-400:], "latency_s": round(time.time() - t0, 1), "cache_hit": False})
        return 1
    if not wait:
        return 0
    status = "unknown"
    while time.time() - t0 < timeout_min * 60:
        time.sleep(45 if push else 5)
        s = _kaggle("kernels", "status", kid)
        status = (s.stdout + s.stderr).strip()
        print(f"[{(time.time() - t0) / 60:.1f} min] {status[-160:]}", flush=True)
        if any(w in status.lower() for w in ("complete", "error", "cancel")):
            break
    dest = REPO_ROOT / job["dest"]
    dest.mkdir(parents=True, exist_ok=True)
    tmp = work / "_out"
    o = _kaggle("kernels", "output", kid, "-p", str(tmp))
    print(o.stdout[-500:], o.stderr[-300:])
    got = []
    for f in tmp.glob("*"):
        if f.suffix in (".wav", ".mp3", ".flac", ".mp4") or f.name in ("meta.json", "results.json"):
            target = dest / (f"{name}-{f.name}" if f.suffix == ".json" else f.name)
            shutil.copy(f, target)
            got.append(target.name)
    ok = "complete" in status.lower() and any(not g.endswith(".json") for g in got)
    log({"stage": f"kaggle:{name}", "provider": "kaggle", "model": name, "status": "ok" if ok else "error",
         "latency_s": round(time.time() - t0, 1), "gpu_minutes": round((time.time() - t0) / 60, 1),
         "params": {"kernel": job["slug"], "machine": "T4"}, "outputs": got, "cache_hit": False,
         "error": None if ok else status[-300:]})
    print("downloaded:", got)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1], wait="--no-wait" not in sys.argv, push="--fetch" not in sys.argv))
