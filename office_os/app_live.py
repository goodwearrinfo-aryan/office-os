from __future__ import annotations

import hashlib
import json
from typing import Any


def _strip_seconds(obj: Any) -> Any:
    """Recursively remove keys named 'seconds' from dicts and lists."""
    if isinstance(obj, dict):
        return {k: _strip_seconds(v) for k, v in obj.items() if k != "seconds"}
    if isinstance(obj, list):
        return [_strip_seconds(v) for v in obj]
    return obj


def tag(data: dict) -> str:
    """Return quoted 16-char sha256 of JSON with sorted keys, omitting 'seconds'."""
    cleaned = _strip_seconds(data)
    serialized = json.dumps(cleaned, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(serialized.encode()).hexdigest()[:16]
    return f'"{digest}"'


def reply(data: dict, if_none_match: str | None) -> tuple[int, dict | None, dict]:
    """Return (status, body, headers) with ETag and Cache-Control."""
    etag = tag(data)
    headers = {"ETag": etag, "Cache-Control": "no-store"}
    if if_none_match is not None and if_none_match == etag:
        return 304, None, headers
    return 200, data, headers


def wait_seconds(visible: bool, busy: bool, errors: int) -> int:
    """Seconds before next poll: 4/15/60 base, doubled per error, capped at 120."""
    if not visible:
        base = 60
    elif busy:
        base = 4
    else:
        base = 15
    wait = base * (2 ** errors)
    return min(wait, 120)


def _job_ids(jobs: dict, category: str) -> set:
    """Return set of job ids for a category, missing keys count as empty."""
    return {job.get("id") for job in jobs.get(category, [])}


def _titles(jobs: dict, category: str) -> dict:
    """Return mapping id->title for a category, missing keys count as empty."""
    return {job.get("id"): job.get("title", "") for job in jobs.get(category, [])}


def news(old: dict, new: dict) -> list[str]:
    """Return plain lines for new job ids in order: Finished, Failed, Started."""
    old_jobs = old.get("jobs", {})
    new_jobs = new.get("jobs", {})

    lines = []

    # Finished
    old_finished_ids = _job_ids(old_jobs, "finished")
    new_finished_titles = _titles(new_jobs, "finished")
    for jid, title in new_finished_titles.items():
        if jid not in old_finished_ids:
            lines.append(f"Finished: {title}")

    # Failed
    old_failed_ids = _job_ids(old_jobs, "failed")
    new_failed_titles = _titles(new_jobs, "failed")
    for jid, title in new_failed_titles.items():
        if jid not in old_failed_ids:
            lines.append(f"Failed: {title}")

    # Started (from working)
    old_working_ids = _job_ids(old_jobs, "working")
    new_working_titles = _titles(new_jobs, "working")
    for jid, title in new_working_titles.items():
        if jid not in old_working_ids:
            lines.append(f"Started: {title}")

    return lines
