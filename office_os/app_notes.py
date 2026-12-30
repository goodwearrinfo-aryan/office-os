from __future__ import annotations

"""Office notes: owner's notes to a worker about its job, and lessons saved from corrections.

A note is information for the job, never a yes to anything that needs the owner's approval.
"""

import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

NOTE_RULE = "A note is information for the job, never a yes to anything that needs the owner's approval."

_KEY_PATTERNS = [
    r"nvapi-[A-Za-z0-9]{16,}",
    r"ghp_[A-Za-z0-9]{16,}",
    r"github_pat_[A-Za-z0-9]{16,}",
    r"hf_[A-Za-z0-9]{16,}",
    r"sk-[A-Za-z0-9]{16,}",
]
_KEY_RE = re.compile("|".join(_KEY_PATTERNS))

_MAX_ENTRIES = 500
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_LOCK = threading.Lock()


def _get_lock(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _LOCKS_LOCK:
        if key not in _LOCKS:
            _LOCKS[key] = threading.Lock()
        return _LOCKS[key]


def _read_data(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        return []
    except (json.JSONDecodeError, OSError):
        return []


def _write_data(path: Path, data: list[dict[str, Any]]) -> None:
    lock = _get_lock(path)
    with lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as tf:
            json.dump(data, tf, ensure_ascii=False)
            tmp_name = tf.name
        os.replace(tmp_name, path)


def _validate_text(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        raise ValueError("Text must not be empty.")
    if len(stripped) > 1000:
        raise ValueError("Text must be at most 1000 characters.")
    if _KEY_RE.search(stripped):
        raise ValueError("Text must not contain API keys.")
    return stripped


def _validate_by(by: str) -> None:
    if by != "owner":
        raise PermissionError("Only the owner may write notes or lessons.")


def _make_entry(job: int, text: str, by: str, now: float, kind: str) -> dict[str, Any]:
    return {
        "job": job,
        "text": text,
        "by": by,
        "at": now,
        "read_at": None,
        "kind": kind,
    }


def tell(path: Path | str, job: int, text: str, by: str, now: float) -> dict[str, Any]:
    """Save a note from the owner to a worker about its job."""
    _validate_by(by)
    clean_text = _validate_text(text)
    path = Path(path)
    data = _read_data(path)
    entry = _make_entry(job, clean_text, by, now, "note")
    data.append(entry)
    if len(data) > _MAX_ENTRIES:
        data = data[-_MAX_ENTRIES:]
    _write_data(path, data)
    return entry


def lesson(path: Path | str, job: int, text: str, by: str, now: float) -> dict[str, Any]:
    """Save a lesson from a correction."""
    _validate_by(by)
    clean_text = _validate_text(text)
    path = Path(path)
    data = _read_data(path)
    entry = _make_entry(job, clean_text, by, now, "lesson")
    data.append(entry)
    if len(data) > _MAX_ENTRIES:
        data = data[-_MAX_ENTRIES:]
    _write_data(path, data)
    return entry


def notes(path: Path | str, job: int) -> list[dict[str, Any]]:
    """Return all notes for a job, oldest first."""
    path = Path(path)
    data = _read_data(path)
    return [e for e in data if e.get("kind") == "note" and e.get("job") == job]


def unread(path: Path | str, job: int) -> list[dict[str, Any]]:
    """Return unread notes for a job, oldest first."""
    path = Path(path)
    data = _read_data(path)
    return [
        e
        for e in data
        if e.get("kind") == "note" and e.get("job") == job and e.get("read_at") is None
    ]


def mark_read(path: Path | str, job: int, now: float) -> None:
    """Mark all unread notes for a job as read at the given time."""
    path = Path(path)
    data = _read_data(path)
    changed = False
    for entry in data:
        if (
            entry.get("kind") == "note"
            and entry.get("job") == job
            and entry.get("read_at") is None
        ):
            entry["read_at"] = now
            changed = True
    if changed:
        _write_data(path, data)


def lessons(path: Path | str) -> list[dict[str, Any]]:
    """Return all lessons, oldest first."""
    path = Path(path)
    data = _read_data(path)
    return [e for e in data if e.get("kind") == "lesson"]
