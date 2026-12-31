"""Lessons from build jobs that failed and were retried.

Read-only: groups failure causes, makes a short checklist, and computes the
first-try pass rate per day for the scorecard.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Dict, List, Tuple


# Patterns to recognise common failure causes in error text or partial.tail
_IMPORT_MISSING = re.compile(
    r"(ImportError|ModuleNotFoundError|NameError).*cannot import|No module named|undefined name|is not defined",
    re.IGNORECASE,
)
_SETTINGS_DICT = re.compile(
    r"Settings.*expected|expected.*Settings|got.*dict|dict.*where.*Settings",
    re.IGNORECASE,
)
_SYNTAX_ERROR = re.compile(r"SyntaxError|IndentationError|invalid syntax", re.IGNORECASE)
_MISSING_FILE = re.compile(r"FileNotFoundError|No such file|missing file|cannot open", re.IGNORECASE)
_NO_ANSWER = re.compile(r"no usable answer|empty response|model gave nothing|no answer", re.IGNORECASE)
_TIMEOUT = re.compile(r"TIMED_OUT|timeout|timed out|took too long", re.IGNORECASE)
_ASSERTION = re.compile(r"AssertionError|assert.*failed|assertion failed", re.IGNORECASE)


def _classify_cause(error: str, tail: str) -> str:
    """Return the cause label for a failed build job."""
    text = f"{error}\n{tail}"
    if _IMPORT_MISSING.search(text):
        return "a test imports a name the module lacks"
    if _SETTINGS_DICT.search(text):
        return "a test passes a dict where Settings is needed"
    if _SYNTAX_ERROR.search(text):
        return "a syntax error"
    if _MISSING_FILE.search(text):
        return "a missing file"
    if _NO_ANSWER.search(text):
        return "a model gave no usable answer"
    if _TIMEOUT.search(text):
        return "a time-out"
    if _ASSERTION.search(text):
        return "an assertion that failed"
    return "other"


def causes(jobs: List[Dict[str, Any]]) -> List[Tuple[str, int]]:
    """Group failed and retried build jobs by cause, most common first.

    Args:
        jobs: List of job dicts. Each job should have at least:
            - kind: "build"
            - error: str
            - partial: dict with "tail" key (str), or None
            - retried: bool or int (retry count > 0 means retried)

    Returns:
        List of (cause, count) tuples sorted by count descending.
    """
    counts: Counter = Counter()
    for job in jobs:
        if job.get("kind") != "build":
            continue
        if not job.get("error"):
            continue
        retried = job.get("retried", 0)
        if not retried:
            continue
        error = job.get("error", "")
        tail = ""
        partial = job.get("partial")
        if isinstance(partial, dict):
            tail = partial.get("tail", "") or ""
        cause = _classify_cause(error, tail)
        counts[cause] += 1
    return counts.most_common()


def checklist(causes: List[Tuple[str, int]], top: int = 5) -> List[str]:
    """Return at most `top` short lines for the worker prompt, one per common cause."""
    advice = {
        "a test imports a name the module lacks": "Check every name the test imports is defined in the module",
        "a test passes a dict where Settings is needed": "Pass a Settings object, not a dict, to functions that require it",
        "a syntax error": "Run the linter and fix syntax errors before committing",
        "a missing file": "Ensure all referenced files exist and paths are correct",
        "a model gave no usable answer": "Increase the token cap or simplify the prompt for the model",
        "a time-out": "Reduce the work per call or raise the timeout limit",
        "an assertion that failed": "Review the failing assertion and the test's expectations",
        "other": "Inspect the error and tail for an uncommon cause",
    }
    lines = []
    for cause, _ in causes[:top]:
        lines.append(advice.get(cause, f"Investigate: {cause}"))
    return lines


def _job_ts(job: Dict[str, Any]) -> float:
    """Extract a timestamp from a job, trying common keys."""
    for key in ("ts", "created_at", "started_at", "finished_at"):
        val = job.get(key)
        if isinstance(val, (int, float)):
            return float(val)
    return 0.0


def first_try_rate(jobs: List[Dict[str, Any]], days: int = 7) -> Dict[str, float]:
    """Share of build jobs that passed on their first test run, per day.

    Args:
        jobs: List of job dicts. Each job should have at least:
            - kind: "build"
            - ts/created_at/started_at/finished_at: float (unix timestamp)
            - retried: bool or int (0 means first try)
            - error: str (empty means passed)

        days: Look back this many days from the latest job timestamp.

    Returns:
        Dict mapping date string "YYYY-MM-DD" to pass rate (0.0 to 1.0).
    """
    build_jobs = [j for j in jobs if j.get("kind") == "build"]
    if not build_jobs:
        return {}

    latest_ts = max(_job_ts(j) for j in build_jobs)
    cutoff_ts = latest_ts - days * 86400

    day_totals: Dict[str, int] = defaultdict(int)
    day_passes: Dict[str, int] = defaultdict(int)

    for job in build_jobs:
        ts = _job_ts(job)
        if ts < cutoff_ts:
            continue
        date_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
        day_totals[date_str] += 1
        retried = job.get("retried", 0)
        error = job.get("error", "")
        if not retried and not error:
            day_passes[date_str] += 1

    rates: Dict[str, float] = {}
    for date_str in sorted(day_totals.keys()):
        total = day_totals[date_str]
        passes = day_passes.get(date_str, 0)
        rates[date_str] = passes / total if total else 0.0
    return rates
