from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, List

from office_os.exceptions import PermissionError, ValueError


def _ensure_folder(path: Path) -> None:
    """Create the folder for *path* if it does not exist."""
    path.parent.mkdir(parents=True, exist_ok=True)


def _read(path: Path) -> List[str]:
    """Read the paused list from *path*.

    Returns an empty list if the file is missing or empty.
    Raises ``ValueError`` for any problem with the content.
    """
    if not path.is_file():
        return []
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        raise ValueError("cannot read paused file") from None

    if not isinstance(data, list):
        raise ValueError("paused file must contain a list")
    for item in data:
        if not isinstance(item, str):
            raise ValueError("paused file items must be strings")
    return data


def _write(path: Path, data: List[str]) -> None:
    """Write *data* to a temporary file in the same folder and replace it atomically."""
    _ensure_folder(path)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def paused(path: Path) -> List[str]:
    """Return the list of paused teams or workers.

    An empty list means nothing is paused.  A missing file is treated as empty.
    """
    return _read(path)


def pause(path: Path, who: str, by: str) -> None:
    """Add *who* to the paused list.

    Only the ``owner`` may change the list; otherwise a ``PermissionError`` is raised.
    The *who* must be either ``team:NAME`` or ``worker:NAME``; any other value raises ``ValueError``.
    """
    if by != "owner":
        raise PermissionError("only owner may pause")
    if not (who.startswith("team:") and who[5:].isidentifier()) and not (who.startswith("worker:") and who[7:].isidentifier()):
        raise ValueError("invalid who")
    current = _read(path)
    if who not in current:
        current.append(who)
        _write(path, current)


def resume(path: Path, who: str, by: str) -> None:
    """Remove *who* from the paused list.

    Only the ``owner`` may change the list; otherwise a ``PermissionError`` is raised.
    The *who* must be either ``team:NAME`` or ``worker:NAME``; any other value raises ``ValueError``.
    """
    if by != "owner":
        raise PermissionError("only owner may resume")
    if not (who.startswith("team:") and who[5:].isidentifier()) and not (who.startswith("worker:") and who[7:].isidentifier()):
        raise ValueError("invalid who")
    current = _read(path)
    if who in current:
        current.remove(who)
        _write(path, current)


def may_work(path: Path, worker: str, team: str) -> bool:
    """Return ``True`` if *worker* may work in *team*.

    ``worker`` must be ``worker:NAME``; ``team`` must be a team name.
    If the paused file cannot be read or does not contain a proper list, ``False`` is returned.
    If the file is missing, ``True`` is returned.
    """
    if not worker.startswith("worker:") or not worker[7:].isidentifier():
        raise ValueError("invalid worker")
    if team == "":
        raise ValueError("invalid team")
    try:
        paused_list = _read(path)
    except ValueError:
        return False
    return f"team:{team}" not in paused_list
