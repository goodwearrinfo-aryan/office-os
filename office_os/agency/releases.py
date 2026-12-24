"""The deploy gate: nothing goes live until the owner approves a verified release.

A release names a piece (whatsapp, accounting, pipelines, dashboard, n8n) and the
commit it was built from. It moves:

  built     registered, nothing checked yet
  verified  its tests ran and passed, and its comparison against the agency's
            public offering was scored (see comparison.py)
  approved  the owner said yes, in their own words, after reading both
  deployed  the deploy step ran against a named target; only from approved
  declined  the owner said no (a new release can be built and verified again)

The owner's rule (Dec 24): deploy a piece only when it is better than the
agency's. So `approve` refuses a release whose comparison doesn't show it
ahead, unless the owner overrides in their own words with `override=True`.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from .store import Store, agency_root

BUILT, VERIFIED, APPROVED, DEPLOYED, DECLINED = "built", "verified", "approved", "deployed", "declined"
PIECES = ("dashboard", "whatsapp", "accounting", "pipelines", "n8n", "sales", "d2c")


class ReleaseError(ValueError):
    pass


def _store(settings) -> Store:
    return Store(agency_root(settings), "releases")


def _said(text: Any) -> str:
    said = " ".join(str(text or "").split())
    if len(said) < 2:
        raise ReleaseError("owner_said is required: the owner's own words")
    return said[:500]


def register(settings, piece: str, commit: str, notes: str = "") -> Dict[str, Any]:
    if piece not in PIECES:
        raise ReleaseError(f"piece must be one of {', '.join(PIECES)}")
    commit = str(commit).strip()
    if not commit:
        raise ReleaseError("a release needs the commit it was built from")
    return _store(settings).add({"piece": piece, "commit": commit, "notes": notes,
                                 "status": BUILT, "tests": None, "comparison": None,
                                 "history": [{"at": time.time(), "status": BUILT}]})


def _move(settings, n: Any, want_from: tuple, to: str, **fields: Any) -> Dict[str, Any]:
    def change(r: Dict[str, Any]) -> Dict[str, Any]:
        if r["status"] not in want_from:
            raise ReleaseError(f"release #{r['id']} is {r['status']}; "
                               f"it must be {' or '.join(want_from)} first")
        r.update(fields, status=to)
        r.setdefault("history", []).append({"at": time.time(), "status": to,
                                            **{k: fields[k] for k in ("by", "said", "target")
                                               if k in fields}})
        return r
    try:
        return _store(settings).update(n, change)
    except KeyError:
        raise ReleaseError(f"no release #{n}")


def verify(settings, n: Any, tests: Dict[str, Any], comparison: Dict[str, Any]) -> Dict[str, Any]:
    """Record a test run and a comparison. Fails tests keep the release at built."""
    if not isinstance(tests, dict) or "passed" not in tests or "failed" not in tests:
        raise ReleaseError("tests must say how many passed and failed")
    if int(tests["failed"]) > 0 or int(tests["passed"]) < 1:
        def keep(r: Dict[str, Any]) -> Dict[str, Any]:
            r["tests"] = tests
            return r
        _store(settings).update(n, keep)
        raise ReleaseError(f"release #{n} isn't verified: {tests['failed']} test(s) failed")
    return _move(settings, n, (BUILT, VERIFIED), VERIFIED, tests=tests, comparison=comparison,
                 verified_at=time.time())


def decide(settings, n: Any, approve: bool, owner_said: Any, who: str,
           override: bool = False) -> Dict[str, Any]:
    said = _said(owner_said)
    r = get(settings, n)
    if r is None:
        raise ReleaseError(f"no release #{n}")
    if approve and r["status"] == VERIFIED and not override:
        comp = r.get("comparison") or {}
        if not comp.get("ahead"):
            raise ReleaseError(
                f"release #{n} isn't ahead of the agency yet ({comp.get('verdict', 'no comparison')}); "
                "approve with override if you want it live anyway")
    if approve:
        return _move(settings, n, (VERIFIED,), APPROVED, by=who, said=said, override=override)
    return _move(settings, n, (BUILT, VERIFIED, APPROVED), DECLINED, by=who, said=said)


def mark_deployed(settings, n: Any, target: str, who: str) -> Dict[str, Any]:
    target = str(target or "").strip()
    if not target:
        raise ReleaseError("say where it was deployed")
    return _move(settings, n, (APPROVED,), DEPLOYED, by=who, target=target, deployed_at=time.time())


def may_deploy(settings, n: Any) -> bool:
    r = get(settings, n)
    return bool(r and r["status"] == APPROVED)


def get(settings, n: Any) -> Optional[Dict[str, Any]]:
    return _store(settings).get(n)


def listing(settings, piece: Optional[str] = None) -> List[Dict[str, Any]]:
    return [r for r in _store(settings).all() if piece is None or r["piece"] == piece]
