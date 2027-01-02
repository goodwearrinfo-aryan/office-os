from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class BuildCacheError(RuntimeError):
    """Raised when build cache operations fail."""


def key(path: str, goal: str, base_commit: str) -> str:
    """Return a stable 16-char hash for path, goal, base_commit."""
    data = f"{path}|{goal}|{base_commit}".encode()
    return hashlib.sha256(data).hexdigest()[:16]


def put(settings: Any, key: str, text: str, passed: bool, root: Path) -> None:
    """Store text and passed status under key in root."""
    cache_file = _cache_path(root, key)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    data = {"text": text, "passed": passed}
    cache_file.write_text(json.dumps(data))


def get(settings: Any, key: str, root: Path) -> str | None:
    """Return stored text for key, or None if missing."""
    cache_file = _cache_path(root, key)
    if not cache_file.exists():
        return None
    try:
        data = json.loads(cache_file.read_text())
        return data.get("text")
    except (json.JSONDecodeError, KeyError):
        return None


def keep(files: list[str], results: dict[str, bool]) -> list[str]:
    """Return files whose own tests passed."""
    return [f for f in files if results.get(f, False)]


def _cache_path(root: Path, key: str) -> Path:
    """Return the file path for a cache key."""
    return root / f"{key}.json"
