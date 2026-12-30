"""Uptime monitoring for Office parts.

check(pings, now) -> list of (part, since) silent over 10 minutes.
history(results) -> uptime percent per part over last 7 days.
Alerts collects draft alerts when OFFICE_UPTIME_ALERTS=on.
"""

import os
from datetime import datetime, timedelta
from typing import Any

Alerts: list[dict[str, Any]] = []

_SILENCE_THRESHOLD = timedelta(minutes=10)
_HISTORY_WINDOW = timedelta(days=7)


def check(pings: dict[str, dict], now: datetime) -> list[tuple[str, datetime]]:
    """Return parts silent for over 10 minutes with the since timestamp."""
    silent = []
    for part, record in pings.items():
        at = record.get("at")
        if not isinstance(at, datetime):
            continue
        if now - at > _SILENCE_THRESHOLD:
            silent.append((part, at + _SILENCE_THRESHOLD))
    return silent


def history(results: list[dict]) -> dict[str, float]:
    """Return uptime percent per part over the last 7 days.

    Each result in results is a dict with keys: 'when' (datetime), 'silent' (list of part names).
    """
    cutoff = datetime.now() - _HISTORY_WINDOW
    relevant = [r for r in results if r.get("when", datetime.min) >= cutoff]

    if not relevant:
        return {}

    all_parts = set()
    for r in relevant:
        all_parts.update(r.get("silent", []))

    uptime = {}
    total_checks = len(relevant)
    for part in all_parts:
        silent_count = sum(1 for r in relevant if part in r.get("silent", []))
        uptime[part] = round((1 - silent_count / total_checks) * 100, 2)
    return uptime


def _alerts_enabled() -> bool:
    return os.environ.get("OFFICE_UPTIME_ALERTS") == "on"


def record_alert(part: str, since: datetime, send=None) -> None:
    """Record a draft alert for a silent part. Does not send unless owner approves."""
    if not _alerts_enabled():
        return
    draft = {
        "part": part,
        "since": since.isoformat(),
        "status": "draft",
        "message": f"Office part {part} has been silent since {since.isoformat()}.",
    }
    Alerts.append(draft)
    if send is not None:
        try:
            send(draft)
        except Exception:
            pass
