"""Voice commands: map spoken phrases to safe actions.

Risky words (ship, merge, delete, spend, deploy, go live) are never done
here; they become an Approvals-tab request through the injected
ask(action, target). 'stop everything' calls the injected freeze().
'what's running' only reads.
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional, Tuple

STOP_PHRASES = {"stop everything", "sab band karo", "band karo", "stop", "sab roko"}
STATUS_PHRASES = {"whats running", "what is running", "kya chal raha hai",
                  "kya chal rha hai", "what running"}
FIX_BUILD_PHRASES = {"fix the build", "fix build", "build fix karo", "build fix",
                     "build theek karo"}
GO_LIVE_PHRASES = {"go live", "live karo", "go live now", "live kar do"}

RISKY_ACTIONS = {"ship", "merge", "delete", "spend", "deploy", "publish"}

_FILLER = re.compile(
    r"(?:the|a|an|it|this|that|on|to|for|of|and|or|please|now|is|are|chal|raha|rha|hai|karo|kar|do)",
    re.I)


def _normalize(text) -> str:
    """Lowercase, drop punctuation (apostrophes join words), collapse spaces."""
    if not text:
        return ""
    raw = str(text).lower().replace("'", "").replace("`", "")
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", raw).split())


def _risky(text: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (action, target) when the phrase starts with a risky verb."""
    words = _normalize(text).split()
    if not words or words[0] not in RISKY_ACTIONS:
        return None, None
    rest = [w for w in words[1:] if not _FILLER.fullmatch(w)]
    return words[0], (rest[-1] if rest else None)


def _stop() -> Dict:
    """'stop everything': freeze is injected, nothing else happens."""
    return {"action": "stop", "target": None}


def _status(status: Optional[Callable[[], List]]) -> Dict:
    """'what's running': read only, through the injected status callable."""
    return {"action": "status", "target": None, "running": list(status() if callable(status) else [])}


def _fix_build() -> Dict:
    """'fix the build': a safe, non-approval action."""
    return {"action": "fix", "target": "build"}


def _risky_result(action: str, target: Optional[str],
                  ask: Optional[Callable[[str, Optional[str]], None]]) -> Dict:
    """Risky words only ever become an Approvals-tab request."""
    if callable(ask):
        ask(action, target)
    return {"action": action, "target": target, "pending": True,
            "needs_target": target is None}


def parse(text: str, ask: Optional[Callable[[str, Optional[str]], None]] = None,
          freeze: Optional[Callable[[], None]] = None,
          status: Optional[Callable[[], List]] = None) -> Optional[Dict]:
    """Map a spoken phrase to {action, target}, or None if it is not a command."""
    norm = _normalize(text)
    if not norm:
        return None
    if norm in STOP_PHRASES:
        if callable(freeze):
            freeze()
        return _stop()
    if norm in STATUS_PHRASES:
        return _status(status)
    if norm in FIX_BUILD_PHRASES:
        return _fix_build()
    if norm in GO_LIVE_PHRASES:
        return _risky_result("deploy", None, ask)
    action, target = _risky(text)
    if action:
        return _risky_result(action, target, ask)
    return None
