"""Standing approvals for small, repeatable actions.

State is stored in a JSON file at the given path. Only the owner can switch
kinds on or off. Kinds are limited to SMALL and must not contain any NEVER word.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List

SMALL = ("merge_into_build_branch", "requeue_build", "retry_build", "rerun_tests")
NEVER = (
    "publish", "post", "send", "message", "delete", "pay", "spend", "money",
    "merge_into_main", "go_live", "secret", "account", "approval_rules", "freeze"
)


class StandingApprovalError(RuntimeError):
    """Raised when a standing approval rule is violated."""


def _state_path(path: Path) -> Path:
    return Path(path)


def _log_path(path: Path) -> Path:
    """Log file lives next to the state file with a _log.json suffix."""
    p = Path(path)
    return p.with_name(p.stem + "_log.json")


def _load_state(path: Path) -> Dict[str, Any]:
    p = _state_path(path)
    if p.exists():
        with p.open("r") as f:
            return json.load(f)
    return {"enabled": []}


def _save_state(path: Path, state: Dict[str, Any]) -> None:
    p = _state_path(path)
    with p.open("w") as f:
        json.dump(state, f)


def _load_log(path: Path) -> List[Dict[str, Any]]:
    p = _log_path(path)
    if p.exists():
        with p.open("r") as f:
            return json.load(f)
    return []


def _save_log(path: Path, log: List[Dict[str, Any]]) -> None:
    p = _log_path(path)
    with p.open("w") as f:
        json.dump(log, f)


def _contains_never_word(text: str) -> bool:
    for never_word in NEVER:
        if never_word in text:
            return True
    return False


def switch(path: Path, kind: str, on: bool, by: str) -> None:
    """Turn a standing approval kind on or off.

    Args:
        path: JSON file that holds the enabled kinds.
        kind: One of the SMALL kinds.
        on: True to enable, False to disable.
        by: Must be "owner".

    Raises:
        StandingApprovalError: if by is not owner, kind not in SMALL,
            or kind contains a NEVER word.
    """
    if by != "owner":
        raise StandingApprovalError("only the owner can switch standing approvals")
    if kind not in SMALL:
        raise StandingApprovalError(f"kind '{kind}' is not a small kind")
    if _contains_never_word(kind):
        raise StandingApprovalError(f"kind '{kind}' contains a never word")

    state = _load_state(path)
    enabled = state.get("enabled", [])
    if on:
        if kind not in enabled:
            enabled.append(kind)
    else:
        if kind in enabled:
            enabled.remove(kind)
    state["enabled"] = enabled
    _save_state(path, state)


def kinds(path: Path) -> List[str]:
    """Return the list of currently enabled kinds."""
    state = _load_state(path)
    return state.get("enabled", [])


def may_auto(check: Dict[str, Any], path: Path) -> bool:
    """Return True if the check can be auto-approved via standing approval.

    Conditions:
    - check['action'] is an enabled kind.
    - Neither action nor summary contains a NEVER word.
    - check['source'] is not the worker that would approve it ("office").
    """
    action = check.get("action")
    if not action:
        return False
    if action not in kinds(path):
        return False
    summary = check.get("summary", "")
    if _contains_never_word(action) or _contains_never_word(summary):
        return False
    if check.get("source") == "office":
        return False
    return True


def auto(
    check: Dict[str, Any],
    path: Path,
    decide: Callable[[Any, bool, str, str], None],
    now: float,
) -> None:
    """Approve the check via standing approval if allowed.

    Calls decide(n, True, "standing approval", "office") and appends a log entry
    {id, kind, at, undo: True} to the log file.
    """
    if not may_auto(check, path):
        return
    n = check.get("id")
    if n is None:
        raise StandingApprovalError("check must have an id")
    decide(n, True, "standing approval", "office")
    log_entry = {"id": n, "kind": check["action"], "at": now, "undo": True}
    log = _load_log(path)
    log.append(log_entry)
    _save_log(path, log)


def undo(path: Path, n: Any, undo_fn: Callable[[Any], None]) -> None:
    """Undo a standing approval by calling undo_fn(n) and marking the log entry undone.

    Args:
        path: State file path (log is derived from it).
        n: The log entry id (same as the check id).
        undo_fn: Callable that performs the undo action.

    Raises:
        StandingApprovalError: if no matching log entry with undo=True is found.
    """
    log = _load_log(path)
    for entry in log:
        if entry.get("id") == n and entry.get("undo"):
            undo_fn(n)
            entry["undo"] = False
            _save_log(path, log)
            return
    raise StandingApprovalError(f"no undoable log entry with id {n}")
