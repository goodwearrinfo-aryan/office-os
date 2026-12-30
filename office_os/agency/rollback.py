"""Rollback advice for agency deployments."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple


def healthy(v: Dict[str, Any], limits: Tuple[int, int] = (5, 10)) -> bool:
    """Return True if version v is healthy."""
    if not v.get("tests_passed", False):
        return False
    max_errors, max_failed_jobs = limits
    if v.get("errors_last_hour", 0) > max_errors:
        return False
    if v.get("jobs_failed_last_hour", 0) > max_failed_jobs:
        return False
    return True


def _unhealthy_reason(v: Dict[str, Any], limits: Tuple[int, int] = (5, 10)) -> str:
    """Return a short reason why v is unhealthy."""
    reasons = []
    if not v.get("tests_passed", False):
        reasons.append("tests failed")
    max_errors, max_failed_jobs = limits
    if v.get("errors_last_hour", 0) > max_errors:
        reasons.append("too many errors")
    if v.get("jobs_failed_last_hour", 0) > max_failed_jobs:
        reasons.append("too many failed jobs")
    return "; ".join(reasons) if reasons else "unhealthy"


def advise(history: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return rollback advice based on deployment history."""
    if not history:
        return {"roll_back": False, "why": "no history"}

    newest = history[-1]
    if healthy(newest):
        return {"roll_back": False}

    for v in reversed(history[:-1]):
        if healthy(v):
            return {
                "roll_back": True,
                "to": v["commit"],
                "why": _unhealthy_reason(newest)
            }

    return {"roll_back": False, "why": "no earlier healthy version"}


def brief(advice: Dict[str, Any]) -> str:
    """Return a one-line summary for the morning brief."""
    if not advice.get("roll_back"):
        why = advice.get("why", "")
        if why == "no earlier healthy version":
            return "newest version unhealthy; no earlier healthy version to roll back to"
        if why == "no history":
            return "no deployment history"
        return "newest version healthy; no rollback needed"
    return f"rollback to {advice['to']} ({advice['why']})"
