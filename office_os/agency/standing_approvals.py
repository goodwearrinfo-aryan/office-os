"""Standing approvals: small, safe kinds a person can leave switched on.

Only the kinds in SMALL (build-branch work) may ever be standing. Anything
in NEVER is refused everywhere, always. State lives in one JSON file whose
path the caller passes in. Past approvals never switch anything on by
themselves: nothing here reads them.
"""
from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, List

SMALL = ("merge_into_build_branch", "requeue_build", "retry_build", "rerun_tests")
NEVER = ("publish", "post", "send", "message", "delete", "pay", "spend", "money",
         "merge_into_main", "go_live", "secret", "account", "approval_rules", "freeze")


class StandingApprovalError(RuntimeError):
    pass


def _load(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {"on": {}, "log": []}
    if not isinstance(data, dict):
        raise StandingApprovalError("standing approvals file is not a JSON object")
    data.setdefault("on", {})
    data.setdefault("log", [])
    return data


def _save(path: str, data: Dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _has_never(text: str) -> bool:
    low = str(text or "").lower()
    return any(word in low for word in NEVER)


def switch(path: str, kind: str, on: bool, by: str) -> None:
    """Turn a small kind on or off; only the owner may, and NEVER kinds never."""
    if by != "owner":
        raise StandingApprovalError("only the owner can switch a standing approval")
    if kind not in SMALL:
        raise StandingApprovalError(f"'{kind}' is not a kind that can be standing")
    if _has_never(kind):
        raise StandingApprovalError(f"'{kind}' contains a word Office never auto-approves")
    data = _load(path)
    if on:
        data["on"][kind] = True
    else:
        if not data["on"].pop(kind, None):
            raise StandingApprovalError(f"'{kind}' is not switched on, so it cannot be switched off")
    _save(path, data)


def kinds(path: str) -> List[str]:
    """List the kinds currently switched on."""
    return sorted(_load(path)["on"])


def may_auto(check: Dict[str, Any], path: str) -> bool:
    """True only for a switched-on kind, with no NEVER word and a different source."""
    action = str(check.get("action", ""))
    if action not in kinds(path):
        return False
    if _has_never(action) or _has_never(check.get("summary", "")):
        return False
    return check.get("source") != "office"


def auto(check: Dict[str, Any], path: str, decide: Callable[..., Any],
         now: Callable[[], float] = time.time) -> Any:
    """Approve a check through the injected decide and log it for undo."""
    n = check.get("id")
    if not may_auto(check, path):
        raise StandingApprovalError("this check is not allowed a standing approval")
    result = decide(n, True, "standing approval", "office")
    data = _load(path)
    data["log"].append({"id": n, "kind": check.get("action"), "at": now(), "undo": False})
    _save(path, data)
    return result


def undo(path: str, n: Any, undo_fn: Callable[[Any], Any]) -> Any:
    """Undo an auto approval through the injected undo_fn and mark it undone."""
    data = _load(path)
    for entry in data["log"]:
        if entry["id"] == n and not entry["undo"]:
            entry["undo"] = True
            _save(path, data)
            return undo_fn(n)
    raise StandingApprovalError(f"no standing approval for check #{n} to undo")
