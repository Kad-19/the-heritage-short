"""Shared plumbing for every stage: paths, secrets, hashing, the run log, retries, ffmpeg."""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent

# Bump a stage's version when its code changes in a way that should invalidate its cache.
STAGE_VERSIONS = {
    "script": 1,
    "narration": 1,
    "reference": 1,
    "keyframes": 1,
    "shots": 1,
    "music": 1,
    "segment": 2,
    "mix": 1,
}


class ProviderError(Exception):
    """A provider call failed. `retryable` decides whether backoff is worth it."""

    def __init__(self, message: str, retryable: bool = False, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status
        self.retry_after = retry_after


def load_env(root: Path) -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    env = root / ".env"
    if env.exists():
        load_dotenv(env, override=False)


def secret(name: str) -> str | None:
    """Read a secret from the environment. Placeholders from .env.example count as missing."""
    v = os.environ.get(name, "").strip()
    if not v or v.startswith("your-") or v.startswith("your_"):
        return None
    return v


def sha(*parts: Any) -> str:
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, (bytes, bytearray)):
            h.update(p)
        else:
            h.update(json.dumps(p, sort_keys=True, ensure_ascii=False).encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Ctx:
    """Everything a stage needs: where to read and write, whether we are offline, and the run log."""

    root: Path
    storyboard: dict
    offline: bool
    run_id: str = field(default_factory=lambda: time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6])
    force: set = field(default_factory=set)  # stage names whose cache is ignored
    only: set = field(default_factory=set)   # restrict model calls to these shot ids (empty = all)
    verbose: bool = True

    @property
    def out(self) -> Path:
        # offline placeholders never mix with real outputs or the real run log
        return self.root / ("outputs-offline" if self.offline else "outputs")

    def stage_dir(self, name: str) -> Path:
        d = self.out / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def mode(self) -> str:
        return "offline" if self.offline else "live"

    def log(self, msg: str) -> None:
        if self.verbose:
            print(msg, flush=True)

    def record(self, **entry: Any) -> None:
        """Append one line to runs.jsonl. Called for every model call, cache hit and fallback."""
        base = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "run_id": self.run_id,
            "mode": self.mode,
        }
        base.update(entry)
        log = self.out / "runs.jsonl" if self.offline else self.root / "runs.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps(base, ensure_ascii=False) + "\n")

    def shot_selected(self, shot_id: str) -> bool:
        return not self.only or shot_id in self.only


def with_retries(fn: Callable[[], Any], *, attempts: int = 4, base_delay: float = 2.0, max_delay: float = 60.0,
                 on_retry: Callable[[int, Exception, float], None] | None = None) -> tuple[Any, int]:
    """Call fn with exponential backoff and jitter on retryable errors. Returns (result, attempts_used)."""
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn(), attempt
        except ProviderError as e:
            last = e
            if not e.retryable or attempt == attempts:
                raise
            delay = e.retry_after if e.retry_after else min(max_delay, base_delay * (2 ** (attempt - 1)))
            delay = delay * (0.8 + 0.4 * random.random())
            if on_retry:
                on_retry(attempt, e, delay)
            time.sleep(delay)
    raise last  # pragma: no cover


def timed_call(ctx: Ctx, *, stage: str, shot: str | None, provider: str, model: str, params: dict,
               fn: Callable[[], Any], cache_key: str, attempts: int = 4) -> Any:
    """Run a provider call with retries and write exactly one runs.jsonl line for its outcome."""
    t0 = time.time()

    def _on_retry(n: int, e: Exception, delay: float) -> None:
        ctx.log(f"    retry {n} for {stage}/{shot or '-'} on {model}: {e} (sleep {delay:.1f}s)")
        ctx.record(stage=stage, shot=shot, provider=provider, model=model, params=params, seed=params.get("seed"),
                   status="retry", attempt=n, error=str(e)[:300], cache_hit=False, cache_key=cache_key[:16],
                   latency_s=round(time.time() - t0, 3))

    try:
        result, used = with_retries(fn, attempts=attempts, on_retry=_on_retry)
    except Exception as e:  # noqa: BLE001
        ctx.record(stage=stage, shot=shot, provider=provider, model=model, params=params, seed=params.get("seed"),
                   status="error", error=str(e)[:500], cache_hit=False, cache_key=cache_key[:16],
                   latency_s=round(time.time() - t0, 3))
        raise
    ctx.record(stage=stage, shot=shot, provider=provider, model=model, params=params, seed=params.get("seed"),
               status="ok", attempt=used, cache_hit=False, cache_key=cache_key[:16],
               latency_s=round(time.time() - t0, 3))
    return result


def record_cache_hit(ctx: Ctx, *, stage: str, shot: str | None, model: str, cache_key: str, output: Path) -> None:
    ctx.record(stage=stage, shot=shot, model=model, status="cache_hit", cache_hit=True, latency_s=0.0,
               cache_key=cache_key[:16], output=rel(ctx, output))


def rel(ctx: Ctx, p: Path) -> str:
    try:
        return p.resolve().relative_to(ctx.root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def ffmpeg_exe() -> str:
    env = os.environ.get("FFMPEG_BINARY")
    if env:
        return env
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return "ffmpeg"


def ffmpeg(args: list[str], *, capture: bool = False) -> subprocess.CompletedProcess:
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error" if not capture else "info", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        tail = (proc.stderr or "")[-2000:]
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {' '.join(cmd[:12])} ...\n{tail}")
    return proc


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def eprint(*a: Any) -> None:
    print(*a, file=sys.stderr, flush=True)
