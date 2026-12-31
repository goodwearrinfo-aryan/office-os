"""Pause handling for Office automation.

Functions:
- paused(path) -> list[str]
- may_work(path, worker, team) -> bool
- pause(path, target, by) -> None
- resume(path, target, by) -> None
"""

import json
import os
from typing import List


def _read_paused(path: str) -> List[str]:
    """Read the paused list from file. Returns empty list on any error."""
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
            if not content.strip():
                return []
            data = json.loads(content)
            if isinstance(data, list):
                return [str(item) for item in data]
            return []
    except (json.JSONDecodeError, OSError, PermissionError):
        return []


def _write_paused(path: str, paused_list: List[str]) -> None:
    """Write the paused list to file, creating directories as needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(paused_list, f)


def _validate_target(target: str) -> None:
    """Validate target format: 'team:<name>' or 'worker:<name>'.
    Name must be non-empty, single line, max 80 chars.
    """
    if not target:
        raise ValueError("Target cannot be empty")
    parts = target.split(":", 1)
    if len(parts) != 2:
        raise ValueError("Target must be in format 'team:<name>' or 'worker:<name>'")
    prefix, name = parts
    if prefix not in ("team", "worker"):
        raise ValueError("Target must start with 'team:' or 'worker:'")
    if not name:
        raise ValueError("Name cannot be empty")
    if "\n" in name or "\r" in name:
        raise ValueError("Name must be a single line")
    if len(name) > 80:
        raise ValueError("Name must be at most 80 characters")


def paused(path: str) -> List[str]:
    """Return list of paused targets (e.g., ['team:Quality', 'worker:Nemotron #1'])."""
    return _read_paused(path)


def may_work(path: str, worker: str, team: str) -> bool:
    """Check if a worker can work given pause status.
    Returns False if file exists but cannot be read.
    """
    if not os.path.exists(path):
        return True
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
            if not content.strip():
                return True
            data = json.loads(content)
            if not isinstance(data, list):
                return False
            paused_list = [str(item) for item in data]
    except (json.JSONDecodeError, OSError, PermissionError):
        return False
    # Check if team or worker is paused
    if f"team:{team}" in paused_list:
        return False
    if f"worker:{worker}" in paused_list:
        return False
    return True


def pause(path: str, target: str, by: str) -> None:
    """Pause a team or worker. `by` is not checked for permission here."""
    _validate_target(target)
    paused_list = _read_paused(path)
    if target not in paused_list:
        paused_list.append(target)
        _write_paused(path, paused_list)


def resume(path: str, target: str, by: str) -> None:
    """Resume a team or worker. Only owner can resume."""
    if by != "owner":
        raise PermissionError("Only owner can resume")
    _validate_target(target)
    paused_list = _read_paused(path)
    if target in paused_list:
        paused_list.remove(target)
        _write_paused(path, paused_list)
