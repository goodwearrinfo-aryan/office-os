"""Standing approvals for small, repeatable actions.

Only the owner can switch kinds on/off. Kinds must be in SMALL and must not
contain any NEVER word. Auto-approval applies only when the check's action is
enabled, contains no NEVER word, and the source is not the approver ('office').
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

SMALL = ("merge_into_build_branch", "requeue_build", "retry_build", "rerun_tests")
NEVER = (
    "publish", "post", "send", "message", "delete", "pay", "spend", "money",
    "merge_into_main", "go_live", "secret", "account", "approval_rules", "freeze"
)
APPROVER = "office"


class StandingError(RuntimeError):
    pass


def _contains_never(text: str) -> bool:
    """Return True if any NEVER word appears in text (case-insensitive)."""
    lowered = text.lower()
    return any(word.lower() in lowered for word in NEVER)


def _load(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {"enabled": [], "log": []}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save(path: str, data: Dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def switch(path: str, kind: str, on: bool, by: str) -> None:
    """Turn a standing approval kind on or off.

    Raises StandingError if:
    - by is not 'owner'
    - kind contains a NEVER word
    - kind is not in SMALL
    """
    if by != "owner":
        raise StandingError("only the owner can switch")
    if _contains_never(kind):
        raise StandingError(f"kind '{kind}' contains a forbidden word")
    if kind not in SMALL:
        raise StandingError(f"kind '{kind}' is not a small standing approval")

    data = _load(path)
    enabled: List[str] = data.setdefault("enabled", [])
    if on:
        if kind not in enabled:
            enabled.append(kind)
    else:
        if kind in enabled:
            enabled.remove(kind)
    _save(path, data)


def kinds(path: str) -> List[str]:
    """Return the list of kinds that are currently switched on."""
    data = _load(path)
    return list(data.get("enabled", []))


def may_auto(check: Dict[str, Any], path: str) -> bool:
    """Return True if the check qualifies for standing approval."""
    action = check.get("action", "")
    summary = check.get("summary", "")
    source = check.get("source", "")

    if source == APPROVER:
        return False
    if _contains_never(action) or _contains_never(summary):
        return False
    enabled = kinds(path)
    return action in enabled


def auto(check: Dict[str, Any], path: str, decide: Any, now: int) -> Dict[str, Any]:
    """Approve the check via standing approval and log it.

    Raises StandingError if the check does not qualify.
    """
    if not may_auto(check, path):
        raise StandingError("check does not qualify for standing approval")

    n = check["id"]
    kind = check["action"]
    decide(n, True, "standing approval", APPROVER)

    entry = {"id": n, "kind": kind, "at": now, "undo": True}
    data = _load(path)
    log: List[Dict[str, Any]] = data.setdefault("log", [])
    log.append(entry)
    _save(path, data)
    return entry


def undo(path: str, n: int, undo_fn: Any) -> None:
    """Call undo_fn(n) and mark the log entry as undone."""
    data = _load(path)
    log: List[Dict[str, Any]] = data.get("log", [])
    for entry in log:
        if entry.get("id") == n:
            undo_fn(n)
            entry["undo"] = False
            break
    _save(path, data)
