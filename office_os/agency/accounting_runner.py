"""Carry out accounting checks once a person has said yes.

Before this, an approved check sat as "approved" until someone ran the right
function by hand. `carry_out` does each approved accounting check exactly once
(checks.claim makes that safe across processes):

  ledger.post            book the voucher in Office's ledger
  close.lock             lock the month (close.py)
  accounting.lock_period lock the month (books.py; same lock as the ledger's)
  connector.push         push the voucher into the named app (Tally, Zoho, an ERP),
                         only when that app's settings are present

Reminders (`reminder.send`, `reminder.draft`) go to customers, so they are never
sent from here: an approved reminder is listed as ready for the owner to send.
Anything else is left for the piece that owns it.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Mapping, Optional

from . import checks

LOCAL = ("ledger.post", "close.lock", "accounting.lock_period")
PUSH = "connector.push"
REMINDERS = ("reminder.send", "reminder.draft")


def carry_out(settings, env: Optional[Mapping[str, str]] = None, transport=None,
              limit: int = 50) -> Dict[str, Any]:
    env = os.environ if env is None else env
    done: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    ready_to_send: List[Dict[str, Any]] = []
    for c in checks.listing(settings, checks.APPROVED)[:limit]:
        action, n = c["action"], c["id"]
        try:
            if action == "ledger.post":
                from . import ledger
                row = ledger.post(settings, n)
                done.append({"check": n, "action": action, "voucher": row["id"]})
            elif action == "close.lock":
                from . import close
                done.append(dict(close.close(settings, n), check=n, action=action))
            elif action == "accounting.lock_period":
                from . import books
                books.apply_lock(settings, n)
                done.append({"check": n, "action": action, "locked": c["args"].get("period")})
            elif action == PUSH:
                from .connectors import make, push_approved
                from .connectors.base import ConnectorError
                try:
                    conn = make(c["args"]["connector"], env, transport)
                except (ConnectorError, ValueError) as exc:
                    skipped.append({"check": n, "action": action, "why": str(exc)})
                    continue
                out = push_approved(settings, conn, n)
                done.append({"check": n, "action": action, "result": out})
            elif action in REMINDERS:
                ready_to_send.append({"check": n, "party": c["args"].get("party"),
                                      "text": c["args"].get("text", "")})
        except Exception as exc:  # each check fails on its own; the rest still run
            failed.append({"check": n, "action": action, "why": str(exc)})
    return {"done": done, "failed": failed, "skipped": skipped, "ready_to_send": ready_to_send}
