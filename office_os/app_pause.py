"""Pause and resume workers or teams."""
import json
from pathlib import Path
from typing import List


def _validate_name(kind: str, name: str) -> str:
    """Validate a team or worker name after the prefix."""
    if not name or not name.strip():
        raise ValueError(f"{kind} name cannot be blank")
    if "\n" in name or "\r" in name:
        raise ValueError(f"{kind} name must be a single line")
    if len(name) > 80:
        raise ValueError(f"{kind} name cannot exceed 80 characters")
    return name.strip()


def _parse_spec(spec: str) -> tuple[str, str]:
    """Parse a spec like 'team:Quality' or 'worker:Nemotron #1'."""
    if spec.startswith("team:"):
        name = spec[5:]
        return "team", _validate_name("team", name)
    elif spec.startswith("worker:"):
        name = spec[7:]
        return "worker", _validate_name("worker", name)
    else:
        raise ValueError("spec must start with 'team:' or 'worker:'")


def _read_paused(path: Path) -> List[str]:
    """Read the paused list from file. Raises PermissionError if unreadable."""
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [str(x) for x in data]
        return []
    except (json.JSONDecodeError, OSError):
        raise PermissionError("cannot read pause file")


def paused(path: Path) -> List[str]:
    """Return list of paused specs like ['team:Quality', 'worker:Nemotron #1']."""
    try:
        return _read_paused(path)
    except PermissionError:
        return []


def may_work(path: Path, worker: str, team: str) -> bool:
    """Return True if neither the worker nor their team is paused."""
    try:
        paused_list = _read_paused(path)
    except PermissionError:
        return False
    worker_spec = f"worker:{worker}"
    team_spec = f"team:{team}"
    return worker_spec not in paused_list and team_spec not in paused_list


def pause(path: Path, spec: str, by: str) -> None:
    """Pause a team or worker. Only 'owner' can pause."""
    if by != "owner":
        raise PermissionError("only owner can pause")
    kind, name = _parse_spec(spec)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        current = _read_paused(path)
    except PermissionError:
        current = []
    spec_full = f"{kind}:{name}"
    if spec_full not in current:
        current.append(spec_full)
    with path.open("w", encoding="utf-8") as f:
        json.dump(current, f)


def resume(path: Path, spec: str, by: str) -> None:
    """Resume a team or worker. Only 'owner' can resume."""
    if by != "owner":
        raise PermissionError("only owner can resume")
    kind, name = _parse_spec(spec)
    if not path.exists():
        return
    try:
        current = _read_paused(path)
    except PermissionError:
        raise PermissionError("cannot read pause file to resume")
    spec_full = f"{kind}:{name}"
    if spec_full in current:
        current.remove(spec_full)
    with path.open("w", encoding="utf-8") as f:
        json.dump(current, f)
