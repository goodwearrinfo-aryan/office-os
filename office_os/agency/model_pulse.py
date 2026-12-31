"""Track model call outcomes and surface outage jobs for the queue.

Private state lives under store.agency_root(settings) / "model-pulse.jsonl".
Each line: {"model": str, "ok": bool, "at": float}.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from .store import agency_root


PULSE_FILE = "model-pulse.jsonl"


def _pulse_path(settings) -> Path:
    return agency_root(settings) / PULSE_FILE


def record(settings, model: str, ok: bool, at: float) -> None:
    """Append one model call result to the private pulse log."""
    path = _pulse_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"model": model, "ok": bool(ok), "at": float(at)}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, separators=(",", ":")) + "\n")


def _load_records(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    out: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def down(records: List[Dict[str, Any]], now: float, window: int = 1800, min_fails: int = 5) -> List[Dict[str, Any]]:
    """Return models that have a streak of at least `min_fails` consecutive failures in the last `window` seconds.

    Also returns a 'model back' note for each model that has a successful call after a streak of at least `min_fails` failures.
    Each result: {"model": str, "kind": "down" | "back", "since": float, "fails": int}
    """
    cutoff = now - window
    recent = [r for r in records if r.get("at", 0) >= cutoff]
    by_model: Dict[str, List[Dict[str, Any]]] = {}
    for r in recent:
        m = r.get("model")
        if m:
            by_model.setdefault(m, []).append(r)

    results: List[Dict[str, Any]] = []
    for model, calls in by_model.items():
        # Sort by time ascending
        calls.sort(key=lambda c: c.get("at", 0))
        # Detect streaks of consecutive failures
        streak_start = None
        streak_len = 0
        for i, call in enumerate(calls):
            if not call.get("ok", True):
                if streak_len == 0:
                    streak_start = call["at"]
                streak_len += 1
            else:
                # Streak broken by a success
                if streak_len >= min_fails:
                    # Emit a "back" note at the time of this success
                    results.append({
                        "model": model,
                        "kind": "back",
                        "since": call["at"],
                        "fails": streak_len,
                    })
                streak_len = 0
                streak_start = None
        # After loop, check if we are in a streak that reaches the end
        if streak_len >= min_fails:
            results.append({
                "model": model,
                "kind": "down",
                "since": streak_start,
                "fails": streak_len,
            })

    return results


def jobs_for(down: List[Dict[str, Any]], open_jobs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return queue jobs for down models and back notes.

    One 'model outage' job per down model, never a second while one is open.
    A 'model back' note when a model answers again.
    Job shape: {"kind": "model_outage" | "model_back", "title": str, "why": str, "model": str}
    """
    open_models = {j.get("model") for j in open_jobs if j.get("kind") == "model_outage"}
    jobs: List[Dict[str, Any]] = []
    for d in down:
        model = d["model"]
        if d["kind"] == "down":
            if model in open_models:
                continue
            jobs.append({
                "kind": "model_outage",
                "title": f"Model outage: {model}",
                "why": f"{d['fails']} failed calls in a row since {d['since']:.0f}",
                "model": model,
            })
        elif d["kind"] == "back":
            jobs.append({
                "kind": "model_back",
                "title": f"Model back: {model}",
                "why": f"Recovered after {d['fails']} failures",
                "model": model,
            })
    return jobs
