"""Build failure alerts for Office.

Prepares WhatsApp drafts for failed builds. Nothing is sent without the owner's
explicit approval. The feature is off unless OFFICE_BUILD_ALERTS=on.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass
class Alert:
    """A prepared alert for a failed build."""
    job_id: str
    text: str
    error_hint: str


def _enabled() -> bool:
    """Check if build alerts are turned on."""
    return os.getenv("OFFICE_BUILD_ALERTS", "off").lower() == "on"


def alert_text(job: Dict[str, Any]) -> str:
    """Two-line message: which build broke and the first failing test."""
    name = job.get("name", "Unknown build")
    test = job.get("test", "unknown test")
    return f"Build failed: {name}\nFirst failing test: {test}"


def due(jobs: List[Dict[str, Any]], sent: Dict[str, float], now: float) -> List[Dict[str, Any]]:
    """Return failed builds not yet alerted, respecting the 3-per-hour limit."""
    if not _enabled():
        return []

    # Count alerts already sent in the last hour
    recent_sent = sum(1 for ts in sent.values() if now - ts < 3600)
    remaining = max(0, 3 - recent_sent)
    if remaining == 0:
        return []

    # Failed jobs that haven't been alerted at all
    candidates = [
        j for j in jobs
        if j.get("status") == "failed" and j.get("id") not in sent
    ]
    # Most recent first
    candidates.sort(key=lambda j: j.get("timestamp", 0), reverse=True)
    return candidates[:remaining]


def build_alerts(
    jobs: List[Dict[str, Any]],
    now: float,
    send: Callable[[str, str], Any],
    sent: Optional[Dict[str, float]] = None,
) -> List[Alert]:
    """Prepare alerts for failed builds. Does not call send; returns drafts."""
    if sent is None:
        sent = {}
    alerts: List[Alert] = []
    for job in due(jobs, sent, now):
        alerts.append(Alert(
            job_id=str(job["id"]),
            text=alert_text(job),
            error_hint=str(job.get("error", "")),
        ))
    return alerts


def on_reply(text: str, jobs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Parse a reply from the owner.

    Returns:
      - {"action": "requeue", "job_id": ..., "hint": ...} for "fix it" or "fix N"
      - {"action": "skip"} for "skip"
      - None for anything else or if alerts are disabled.
    """
    if not _enabled():
        return None

    txt = text.strip().lower()
    if txt == "skip":
        return {"action": "skip"}

    if txt == "fix it":
        idx = 0
    elif txt.startswith("fix "):
        try:
            idx = int(txt.split()[1]) - 1
        except (IndexError, ValueError):
            return None
    else:
        return None

    # Failed jobs, most recent first
    failed = [j for j in jobs if j.get("status") == "failed"]
    failed.sort(key=lambda j: j.get("timestamp", 0), reverse=True)
    if 0 <= idx < len(failed):
        job = failed[idx]
        return {
            "action": "requeue",
            "job_id": str(job["id"]),
            "hint": str(job.get("error", "")),
        }
    return None
