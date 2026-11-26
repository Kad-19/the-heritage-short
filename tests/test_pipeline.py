"""Offline tests: no keys, no network. Run with `python -m pytest -q`."""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest

from pipeline import __main__ as cli
from pipeline.common import ProviderError, with_retries
from pipeline.validate import StoryboardError, validate

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    shutil.copy(REPO / "storyboard.json", tmp_path / "storyboard.json")
    shutil.copytree(REPO / "schema", tmp_path / "schema")
    return tmp_path


def _runs(root: Path) -> list[dict]:
    p = root / "outputs-offline" / "runs.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def _sb(root: Path) -> dict:
    return json.loads((root / "storyboard.json").read_text(encoding="utf-8"))


def test_storyboard_is_valid():
    validate(json.loads((REPO / "storyboard.json").read_text(encoding="utf-8")), REPO)


def test_every_shot_has_a_reason():
    sb = json.loads((REPO / "storyboard.json").read_text(encoding="utf-8"))
    assert all(len(s["reason"]) >= 15 for s in sb["shots"])


@pytest.mark.parametrize("mutate, msg", [
    (lambda sb: sb["shots"][0].pop("reason"), "reason"),
    (lambda sb: sb["shots"][1].update(id="s01"), "unique"),
    (lambda sb: sb["shots"][2].update(characters=["ghost"]), "unknown character"),
    (lambda sb: sb.update(shots=sb["shots"][:5]), "should be non-empty"),
    (lambda sb: sb["characters"][0].update(real_person=True), "consent"),
])
def test_invalid_storyboards_are_rejected(mutate, msg):
    sb = copy.deepcopy(json.loads((REPO / "storyboard.json").read_text(encoding="utf-8")))
    mutate(sb)
    with pytest.raises(StoryboardError):
        validate(sb, REPO)


def test_retry_backoff_then_success(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ProviderError("429", retryable=True, status=429)
        return "ok"

    assert with_retries(flaky, attempts=4) == ("ok", 3)


def test_non_retryable_error_is_not_retried(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    calls = {"n": 0}

    def bad():
        calls["n"] += 1
        raise ProviderError("400", retryable=False, status=400)

    with pytest.raises(ProviderError):
        with_retries(bad, attempts=4)
    assert calls["n"] == 1


def test_full_offline_film(project: Path):
    assert cli.main(["--root", str(project), "run", "--offline"]) == 0
    final = project / "outputs-offline" / "final"
    assert (final / "the-third-cup_16x9.mp4").stat().st_size > 10_000
    assert (final / "the-third-cup_9x16.mp4").stat().st_size > 10_000
    rep = json.loads((final / "report.json").read_text(encoding="utf-8"))
    assert rep["within_60_90"], rep["total_s"]
    assert abs(float(rep["loudness"]["pass2"]["output_i"]) + 14) < 1.0
    stages = {r["stage"] for r in _runs(project)}
    assert {"script", "narration", "reference", "keyframes", "music", "assemble"} <= stages


def test_rerun_is_all_cache_hits_and_one_edit_rebuilds_one_shot(project: Path):
    args = ["--root", str(project), "run", "--offline", "--radio"]
    assert cli.main(args) == 0
    first = len(_runs(project))

    # unchanged storyboard: no new generations at all
    assert cli.main(args) == 0
    second = _runs(project)[first:]
    gens = [r for r in second if r["stage"] in ("script", "narration") and r["status"] == "ok"]
    assert gens == []
    assert all(r["cache_hit"] for r in second if r["stage"] in ("script", "narration"))

    # change one narration line: exactly one narration call, for that shot only
    sb = _sb(project)
    sb["shots"][4]["narration"]["text"] = "የመጀመሪያው ሲኒ፣ አቦል፣ ለጨዋታ ነበር።"
    (project / "storyboard.json").write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    n = len(_runs(project))
    assert cli.main(args) == 0
    third = _runs(project)[n:]
    narr_gen = [r for r in third if r["stage"] == "narration" and r["status"] == "ok"]
    assert [r["shot"] for r in narr_gen] == ["s05"]
    hits = {r["shot"] for r in third if r["stage"] == "narration" and r["cache_hit"]}
    assert len(hits) == len(sb["shots"]) - 1
