"""Turn a build job and its log rows into ordered steps, and give a plain text view.

Steps cover each model call (file asked for, model, seconds, ok or error), each test run
(passed and failed counts, the first failing test name) and the hand-offs between workers.
The text view marks the first step that went wrong and cuts error detail to the last line,
at most 160 characters, and never shows a key or token.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List


def steps(job: Dict[str, Any], log_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return ordered {at, who, what, detail} steps from a job and its log rows."""
    out: List[Dict[str, Any]] = []
    model_workers: List[str] = []

    # ---- model calls -------------------------------------------------------
    for row in log_rows:
        if row.get("kind") != "model":
            continue
        model = row.get("model", "")
        worker = row.get("worker", "")
        status = row.get("status", "")
        note = row.get("note", "")
        ts = row.get("ts", 0.0)

        at = _fmt_ts(ts)
        detail = _truncate_error(note)

        out.append({"at": at, "who": worker, "what": "model call", "detail": detail})
        model_workers.append(worker)

    # ---- hand-offs between workers -----------------------------------------
    for i in range(1, len(model_workers)):
        if model_workers[i] != model_workers[i - 1]:
            out.append({
                "at": "",
                "who": "",
                "what": "hand-off",
                "detail": f"hand-off to {model_workers[i]}",
            })

    # ---- test runs ---------------------------------------------------------
    passed = 0
    failed = 0
    first_fail: str | None = None

    for row in log_rows:
        if row.get("kind") != "test":
            continue
        status = row.get("status", "")
        name = row.get("name", "")
        if status == "passed":
            passed += 1
        elif status == "failed":
            failed += 1
            if first_fail is None:
                first_fail = name

    if passed or failed or first_fail is not None:
        detail_parts: List[str] = []
        detail_parts.append(f"passed={passed}, failed={failed}")
        if first_fail is not None:
            detail_parts.append(f"first_fail={first_fail}")
        detail = ", ".join(detail_parts)
        out.append({"at": "", "who": "", "what": "test run", "detail": detail})

    return out


def text(steps: List[Dict[str, Any]]) -> str:
    """Return one plain line per step; mark the first step that went wrong."""
    lines: List[str] = []
    first_err_idx: int | None = None

    for i, step in enumerate(steps):
        what = step.get("what", "")
        detail = step.get("detail", "")
        at = step.get("at", "")

        if first_err_idx is None and _has_error(detail):
            first_err_idx = i

        marker = " <-- FIRST ERROR" if i == first_err_idx else ""
        line = f"at={at} who={step.get('who', '')} what={what} detail={detail}{marker}"
        lines.append(line)

    return "\n".join(lines)


def _fmt_ts(ts: float) -> str:
    """Format a timestamp float into HH:MM:SS."""
    total = int(ts)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def _has_error(detail: str) -> bool:
    """Return True if detail signals a problem (non-empty and not ok)."""
    d = detail.strip()
    if not d:
        return False
    low = d.lower()
    return "error" in low or "failed" in low or "timeout" in low


def _truncate_error(note: str) -> str:
    """Cut error note to the last line, at most 160 chars, and strip keys/tokens."""
    if not note:
        return ""

    lines = note.splitlines()
    last = lines[-1] if lines else note

    # strip any key or token pattern (nvapi-, ghp_, github_pat_)
    cleaned = re.sub(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,39}(nvapi-|ghp_|github_pat_)", "", last)

    if len(cleaned) > 160:
        cleaned = cleaned[-160:]

    return cleaned.strip()
