"""Human checks: an action waits here until a person says yes or no.

A check holds what would happen (`action`, with its arguments), who asked for
it (`source`, such as "whatsapp" or "pipeline:lead-followup"), a plain summary
for the person, and how risky it is. Deciding needs the person's own words
(`owner_said`), which are kept with the decision, the same rule Office OS uses
for Duet approvals.

Only a check that is `approved` may be carried out, and only once: `claim`
moves it to `running` so two workers can't both do it. Checks expire after
`ttl` seconds (default a day) so a stale yes can't fire a week later.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from .store import Store, agency_root

PENDING, APPROVED, DECLINED, RUNNING, DONE, FAILED, EXPIRED = (
    "pending", "approved", "declined", "running", "done", "failed", "expired")
RISKS = ("low", "medium", "high")
DEFAULT_TTL = 24 * 3600
MAX_SAID = 500


class CheckError(ValueError):
    pass


def _store(settings) -> Store:
    return Store(agency_root(settings), "checks")


def _said(text: Any) -> str:
    said = " ".join(str(text or "").split())
    if len(said) < 2:
        raise CheckError("owner_said is required: the person's own words that decide this")
    return said[:MAX_SAID]


def ask(settings, source: str, action: str, args: Dict[str, Any], summary: str,
        risk: str = "medium", ttl: int = DEFAULT_TTL, ref: Optional[str] = None) -> Dict[str, Any]:
    if risk not in RISKS:
        raise CheckError(f"risk must be one of {', '.join(RISKS)}")
    if not summary.strip():
        raise CheckError("a check needs a summary the person can read")
    if ref:
        for c in _store(settings).find(ref=ref):
            if c["status"] in (PENDING, APPROVED, RUNNING):
                return c  # same thing already waiting: don't ask twice
    now = time.time()
    return _store(settings).add({
        "source": source, "action": action, "args": args, "summary": summary.strip(),
        "risk": risk, "status": PENDING, "expires_at": now + ttl, "ref": ref,
        "decided_by": None, "owner_said": None, "result": None})


def _expire(c: Dict[str, Any]) -> Dict[str, Any]:
    if c["status"] in (PENDING, APPROVED) and c.get("expires_at", 0) < time.time():
        c["status"] = EXPIRED
    return c


def get(settings, n: Any) -> Optional[Dict[str, Any]]:
    c = _store(settings).get(n)
    return _expire(c) if c else None


def listing(settings, status: Optional[str] = None) -> List[Dict[str, Any]]:
    items = [_expire(c) for c in _store(settings).all()]
    return [c for c in items if status is None or c["status"] == status]


def decide(settings, n: Any, approve: bool, owner_said: Any, who: str) -> Dict[str, Any]:
    said = _said(owner_said)

    def change(c: Dict[str, Any]) -> Dict[str, Any]:
        _expire(c)
        if c["status"] != PENDING:
            raise CheckError(f"check #{c['id']} is {c['status']}, not pending")
        c.update(status=APPROVED if approve else DECLINED, decided_by=who,
                 owner_said=said, decided_at=time.time())
        return c
    try:
        return _store(settings).update(n, change)
    except KeyError:
        raise CheckError(f"no check #{n}")


def claim(settings, n: Any) -> Dict[str, Any]:
    """Take an approved check to carry it out. Raises unless it is approved."""
    def change(c: Dict[str, Any]) -> Dict[str, Any]:
        _expire(c)
        if c["status"] != APPROVED:
            raise CheckError(f"check #{c['id']} is {c['status']}; only an approved check runs")
        c["status"] = RUNNING
        return c
    try:
        return _store(settings).update(n, change)
    except KeyError:
        raise CheckError(f"no check #{n}")


def finish(settings, n: Any, ok: bool, result: Any) -> Dict[str, Any]:
    def change(c: Dict[str, Any]) -> Dict[str, Any]:
        if c["status"] != RUNNING:
            raise CheckError(f"check #{c['id']} is not running")
        c.update(status=DONE if ok else FAILED, result=result)
        return c
    return _store(settings).update(n, change)
