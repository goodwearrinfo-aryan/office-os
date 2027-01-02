from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

from .store import agency_root

_THREAD_LOCK = threading.Lock()


class DecisionError(RuntimeError):
    pass


def _decisions_path(settings) -> Path:
    return agency_root(settings) / "decisions.jsonl"


def _lock_path(settings) -> Path:
    return agency_root(settings) / "decisions.lock"


def _is_inside_repo(path: Path) -> bool:
    for parent in path.resolve().parents:
        if (parent / ".git").exists() or (parent / "pyproject.toml").exists():
            return True
    return False


def _check_repo(settings) -> None:
    root = agency_root(settings)
    if _is_inside_repo(root):
        raise DecisionError("state folder is inside a repository")


@contextmanager
def _locked(settings) -> Iterator[None]:
    root = agency_root(settings)
    root.mkdir(parents=True, exist_ok=True)
    lock_file = _lock_path(settings)
    with _THREAD_LOCK:
        with open(lock_file, "a") as fh:
            if fcntl:
                fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl:
                    fcntl.flock(fh, fcntl.LOCK_UN)


def _read_all_unlocked(settings) -> List[Dict[str, Any]]:
    path = _decisions_path(settings)
    if not path.exists():
        return []
    with open(path, "r") as fh:
        return [json.loads(line) for line in fh]


def _write_all_unlocked(settings, items: List[Dict[str, Any]]) -> None:
    path = _decisions_path(settings)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            for item in items:
                fh.write(json.dumps(item) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def record(
    settings, kind: Any, choice: Any, reason: Any = "", job: Any = ""
) -> Dict[str, Any]:
    """Append a decision entry and return it."""
    _check_repo(settings)
    kind = "" if kind is None else str(kind)
    choice = "" if choice is None else str(choice)
    reason = "" if reason is None else str(reason)
    job = "" if job is None else str(job)
    reason = reason[:500]

    with _locked(settings):
        items = _read_all_unlocked(settings)
        new_id = max((item["id"] for item in items), default=0) + 1
        entry = {
            "id": new_id,
            "at": time.time(),
            "kind": kind,
            "choice": choice,
            "reason": reason,
            "job": job,
        }
        items.append(entry)
        _write_all_unlocked(settings, items)
    return entry


def entries(settings, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return all entries, optionally filtered by kind."""
    _check_repo(settings)
    with _locked(settings):
        items = _read_all_unlocked(settings)
    if kind is not None:
        items = [item for item in items if item["kind"] == kind]
    return items


def correct(
    settings, id: Any, choice: Optional[Any] = None, reason: Optional[Any] = None
) -> Dict[str, Any]:
    """Update choice and/or reason for an entry by id."""
    _check_repo(settings)
    with _locked(settings):
        items = _read_all_unlocked(settings)
        for item in items:
            if item["id"] == id:
                if choice is not None:
                    item["choice"] = str(choice)
                if reason is not None:
                    item["reason"] = str(reason)[:500]
                _write_all_unlocked(settings, items)
                return item
        raise DecisionError(f"no decision #{id}")


def delete(settings, id: Any) -> None:
    """Remove an entry by id."""
    _check_repo(settings)
    with _locked(settings):
        items = _read_all_unlocked(settings)
        new_items = [item for item in items if item["id"] != id]
        if len(new_items) == len(items):
            raise DecisionError(f"no decision #{id}")
        _write_all_unlocked(settings, new_items)


def page_rows(settings) -> List[Tuple[float, str, str, str]]:
    """Return rows for a dashboard table: (when, kind, choice, reason)."""
    _check_repo(settings)
    with _locked(settings):
        items = _read_all_unlocked(settings)
    return [(item["at"], item["kind"], item["choice"], item["reason"]) for item in items]
