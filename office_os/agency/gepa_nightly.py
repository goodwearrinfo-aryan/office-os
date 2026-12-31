from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

from .store import agency_root


class GepaError(RuntimeError):
    pass


def _state_dir(settings) -> Path:
    return Path(agency_root(settings)) / "state" / "gepa"


def _prompts_path(settings) -> Path:
    return _state_dir(settings) / "prompts.json"


def _due_path(settings) -> Path:
    return _state_dir(settings) / "due.json"


def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text())
    except OSError:
        return default


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def due(settings, now: datetime) -> bool:
    """True once per UTC day after 20:00 UTC."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    if now.hour < 20:
        return False

    day_key = now.date().isoformat()
    data = _load_json(_due_path(settings), {})
    if data.get("last_run") == day_key:
        return False

    data["last_run"] = day_key
    _save_json(_due_path(settings), data)
    return True


def failures(jobs: List[Dict[str, Any]], day: str) -> List[Tuple[str, str]]:
    """Return (goal, tail) for failed build jobs on the given day (YYYY-MM-DD)."""
    out = []
    for job in jobs:
        if job.get("kind") != "build":
            continue
        if job.get("status") != "failed":
            continue
        ts = job.get("ts")
        if not ts:
            continue
        try:
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        except (ValueError, OSError):
            continue
        if dt.date().isoformat() != day:
            continue
        goal = job.get("inputs", {}).get("goal", "")
        tail = job.get("partial", {}).get("tail", "")
        if goal and tail:
            out.append((goal, tail))
    return out


def night(
    settings,
    jobs: List[Dict[str, Any]],
    run: Callable[[str, dict], Any],
    score: Callable[[str, List[Any]], float],
    propose: Callable[[str, List[Tuple[str, str]]], str],
    budget_left: int,
) -> None:
    """Run gepa.tune once for failed build jobs if budget allows."""
    if budget_left < 50:
        return

    gepa_path = Path("gepa.py")
    if not gepa_path.exists():
        print("gepa.py not found; skipping nightly tune")
        return

    day = datetime.now(timezone.utc).date().isoformat()
    failed = failures(jobs, day)
    if not failed:
        return

    budget = min(30, budget_left - 20)
    if budget <= 0:
        return

    current_prompt = _current_prompt(settings)
    if not current_prompt:
        return

    new_prompt = propose(current_prompt, failed)
    if not new_prompt:
        return

    examples = [{"goal": g, "tail": t} for g, t in failed]
    current_score = score(current_prompt, examples)
    new_score = score(new_prompt, examples)

    if new_score > current_score:
        _save_prompt(settings, new_prompt, new_score, day)


def _current_prompt(settings) -> Optional[str]:
    data = _load_json(_prompts_path(settings), {})
    return data.get("current", {}).get("prompt")


def _save_prompt(settings, prompt: str, score: float, day: str) -> None:
    data = _load_json(_prompts_path(settings), {"current": {}, "history": []})
    current = data.get("current", {})
    if current:
        data["history"].append({
            "prompt": current.get("prompt", ""),
            "score": current.get("score", 0.0),
            "date": current.get("date", ""),
        })
    data["current"] = {"prompt": prompt, "score": score, "date": day}
    _save_json(_prompts_path(settings), data)


def rollback(settings, kind: str) -> None:
    """Restore the previous build prompt. Refuses non-build kinds."""
    if kind != "build":
        return

    data = _load_json(_prompts_path(settings), {})
    history = data.get("history", [])
    if not history:
        return

    previous = history.pop()
    data["current"] = previous
    _save_json(_prompts_path(settings), data)
