"""Stage 0: validate storyboard.json against the JSON Schema plus a few rules a schema cannot express."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema


class StoryboardError(Exception):
    pass


def load_storyboard(root: Path) -> dict:
    path = root / "storyboard.json"
    try:
        sb = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise StoryboardError(f"storyboard.json is not valid JSON: {e}") from e
    validate(sb, root)
    return sb


def validate(sb: dict, root: Path) -> None:
    schema = json.loads((root / "schema" / "storyboard.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(sb), key=lambda e: list(e.path))
    if errors:
        lines = [f"  - {'/'.join(map(str, e.path)) or '(root)'}: {e.message}" for e in errors[:20]]
        raise StoryboardError("storyboard.json failed schema validation:\n" + "\n".join(lines))

    problems = []
    ids = [s["id"] for s in sb["shots"]]
    if len(ids) != len(set(ids)):
        problems.append("shot ids must be unique")
    chars = {c["id"] for c in sb["characters"]}
    for s in sb["shots"]:
        for c in s["characters"]:
            if c not in chars:
                problems.append(f"{s['id']}: unknown character '{c}'")
    for cue in sb["music"].get("cues", []):
        if cue["at_shot"] not in ids:
            problems.append(f"music cue points at unknown shot {cue['at_shot']}")
    bg = sb["end_card"].get("background_shot")
    if bg and bg not in ids:
        problems.append(f"end_card.background_shot points at unknown shot {bg}")
    for c in sb["characters"]:
        if c.get("real_person"):
            ethics = (root / "ETHICS.md")
            if not ethics.exists() or f"consent:{c['id']}" not in ethics.read_text(encoding="utf-8"):
                problems.append(f"character '{c['id']}' is a real person but ETHICS.md has no 'consent:{c['id']}' record")
    total_min = sum(s["min_duration_s"] for s in sb["shots"]) + sb["end_card"]["duration_s"]
    if total_min > 90:
        problems.append(f"minimum durations already add up to {total_min:.1f}s (> 90s)")
    if problems:
        raise StoryboardError("storyboard.json failed semantic checks:\n" + "\n".join(f"  - {p}" for p in problems))
