"""Batch approvals for the Approvals page.

Turns pending checks into display rows, builds a warning line for risky kinds,
and approves many checks at once with an injected decide function.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

KINDS = ("public_post", "delete", "money", "merge_main", "message", "other")


def _kind_from(action: str, summary: str) -> str:
    """Map action and summary words to a kind."""
    text = f"{action} {summary}".lower()
    if "post" in text or "publish" in text:
        return "public_post"
    if "delete" in text or "remove" in text:
        return "delete"
    if "pay" in text or "spend" in text or "money" in text or "refund" in text:
        return "money"
    if "merge_into_main" in text or "merge to main" in text:
        return "merge_main"
    if "send" in text or "email" in text or "message" in text:
        return "message"
    return "other"


def _what_happens(action: str, summary: str) -> str:
    """One plain sentence from action and summary."""
    base = summary.strip()
    if not base.endswith("."):
        base += "."
    return base[0].upper() + base[1:] if base else ""


def rows(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert pending checks into display rows."""
    out = []
    for c in checks:
        kind = _kind_from(c.get("action", ""), c.get("summary", ""))
        risky = c.get("risk") == "high"
        copy_open = None
        if kind == "public_post":
            copy_open = {
                "label": "Copy and open LinkedIn",
                "text": c.get("summary", ""),
                "url": "https://www.linkedin.com/feed/",
            }
        out.append({
            "id": c["id"],
            "what_happens": _what_happens(c.get("action", ""), c.get("summary", "")),
            "full_text": c.get("summary", ""),
            "kind": kind,
            "risky": risky,
            "copy_open": copy_open,
            "source": c.get("source", ""),
        })
    return out


def warning(rows: List[Dict[str, Any]], ids: List[Any]) -> str:
    """One line counting risky kinds for the given ids, or empty string."""
    id_set = set(ids)
    counts: Dict[str, int] = {}
    for r in rows:
        if r["id"] in id_set and r["risky"]:
            kind = r["kind"]
            if kind == "public_post":
                label = "public posts"
            elif kind == "merge_main":
                label = "merge to main"
            elif kind == "delete":
                label = "deletes"
            elif kind == "money":
                label = "money actions"
            elif kind == "message":
                label = "messages"
            else:
                label = "other"
            counts[label] = counts.get(label, 0) + 1
    if not counts:
        return ""
    parts = [f"{v} {k}" for k, v in counts.items()]
    return ", ".join(parts)


def approve_many(
    ids: List[Any],
    rows: List[Dict[str, Any]],
    decide: Callable[[Any, bool, str, str], None],
    owner_said: str,
    by: str,
) -> Dict[str, List[Any]]:
    """Approve each ticked id by calling decide once per id.

    Returns dict with approved and skipped lists.
    Refuses all if by is not 'owner'.
    Skips ids not in rows.
    Skips rows whose source equals by.
    """
    approved: List[Any] = []
    skipped: List[Any] = []

    if by != "owner":
        return {"approved": [], "skipped": list(ids)}

    row_by_id = {r["id"]: r for r in rows}
    seen = set()

    for n in ids:
        if n in seen:
            continue
        seen.add(n)
        row = row_by_id.get(n)
        if not row:
            skipped.append(n)
            continue
        if row.get("source") == by:
            skipped.append(n)
            continue
        decide(n, True, owner_said, by)
        approved.append(n)

    return {"approved": approved, "skipped": skipped}
