"""Voice commands: map spoken phrases to safe actions.

English or Hinglish phrases like 'ship it', 'merge it', 'fix the build',
'stop everything' and 'what's running' map to {action, target} or None.
Every action that merges, goes live, deletes or spends becomes an
Approvals-tab request through an injected ask(action, target) and is never
done directly. 'stop everything' calls an injected freeze().
'what's running' only reads through an injected status().
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional

RISKY = {"ship", "merge", "delete", "spend", "live"}
_RISKY = RISKY

_PHRASES = [
    (r"\bstop everything\b|\bband karo\b|\bruk jao\b", "freeze", "all"),
    (r"\bwhat'?s running\b|\bkya chal raha hai\b|\bkya chal raha\b", "status", "running"),
    (r"\bgo live\b|\blive\b", "live", ""),
    (r"\bspend\b", "spend", ""),
    (r"\bship\b", "ship", ""),
    (r"\bmerge\b", "merge", ""),
    (r"\bdelete\b", "delete", ""),
    (r"\bfix\b", "fix", ""),
]


def _normalize(text: str) -> str:
    """Lower-case, collapse spaces and drop punctuation except apostrophes."""
    t = " ".join(str(text).lower().split())
    return re.sub(r"[^a-z0-9' ]", "", t)


def _target_for(action: str, text: str) -> str:
    """Pick the target for an action; empty means the target is unclear."""
    if action == "fix":
        return "build" if "build" in _normalize(text) else ""
    return ""


def parse(text: str,
          ask: Optional[Callable[[str, str], object]] = None,
          freeze: Optional[Callable[[], object]] = None,
          status: Optional[Callable[[], object]] = None) -> Optional[Dict]:
    """Map a spoken phrase to an action dict, or None if unclear or unknown.

    Risky actions only go through ask(); they are never executed here.
    """
    t = _normalize(text)
    for pattern, action, target in _PHRASES:
        if not re.search(pattern, t):
            continue
        target = _target_for(action, t) or target
        if action in _RISKY:
            if ask is None:
                return None
            ask(action, target)
            return None
        if action == "freeze":
            if freeze is None:
                return None
            freeze()
            return {"action": "freeze", "target": "all"}
        if action == "status":
            items = status() if status else []
            return {"action": "status", "target": "running", "items": list(items or [])}
        return {"action": action, "target": target}
    return None
