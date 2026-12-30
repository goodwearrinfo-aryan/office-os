"""Office live follow module for phone reconnection."""

from __future__ import annotations

import hashlib
import json


def tag(data: dict) -> str:
    """Return quoted 16-char sha256 tag of data JSON, omitting 'seconds' keys recursively."""
    cleaned = _omit_seconds(data)
    json_str = json.dumps(cleaned, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(json_str.encode("utf-8")).hexdigest()[:16]
    return f'"{digest}"'


def _omit_seconds(obj: object) -> object:
    """Recursively remove every key named 'seconds' at any depth."""
    if isinstance(obj, dict):
        return {k: _omit_seconds(v) for k, v in obj.items() if k != "seconds"}
    if isinstance(obj, list):
        return [_omit_seconds(item) for item in obj]
    return obj


def reply(data: dict, if_none_match: str | None) -> tuple[int, object, dict]:
    """Return (status, body, headers): 304/200 with ETag and Cache-Control: no-store."""
    etag = tag(data)
    headers = {"ETag": etag, "Cache-Control": "no-store"}
    if if_none_match is not None and if_none_match == etag:
        return 304, None, headers
    return 200, data, headers


def wait_seconds(visible: bool, busy: bool, errors: int) -> int:
    """How long to wait before asking again: 4/15/60 with exponential backoff on errors, max 120."""
    if not visible:
        return 60
    if busy:
        base = 4
    else:
        base = 15
    return min(base * (2 ** errors), 120)


def news(old: dict, new: dict) -> list[str]:
    """Compare two Work summaries; return plain lines 'Finished/Failed/Started' for new jobs."""
    categories = [
        ("finished", "Finished"),
        ("failed", "Failed"),
        ("working", "Started"),
    ]
    result: list[str] = []
    for key, label in categories:
        old_ids = {job.get("id") for job in old.get("jobs", {}).get(key, []) if job.get("id") is not None}
        new_jobs = new.get("jobs", {}).get(key, [])
        for job in new_jobs:
            jid = job.get("id")
            if jid is not None and jid not in old_ids:
                title = job.get("title", "")
                result.append(f"{label}: {title}")
    return result
