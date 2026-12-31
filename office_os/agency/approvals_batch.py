"""Approvals batch helpers for the Office Approvals page.

Provides functions to turn pending checks into display rows, compute a warning
line for risky selections, and approve many checks at once.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List

LINKEDIN_URL = "https://www.linkedin.com/feed/"


def _kind(action: str, summary: str) -> str:
    """Return the kind of action based on keywords in action and summary."""
    text = (action + " " + summary).lower()
    if any(w in text for w in ("post", "publish")):
        return "public_post"
    if any(w in text for w in ("delete", "remove")):
        return "delete"
    if any(w in text for w in ("pay", "spend", "money", "refund")):
        return "money"
    if "merge_into_main" in text or "merge to main" in text:
        return "merge_main"
    if any(w in text for w in ("send", "email", "message")):
        return "message"
    return "other"


def _sentence(action: str, summary: str) -> str:
    """Return a plain sentence combining action and summary."""
    return f"{action}: {summary}"


def rows(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert pending checks into display rows.

    Each row contains: id, what_happens, full_text, kind, risky, copy_open, source.
    """
    result = []
    for check in checks:
        kind = _kind(check["action"], check["summary"])
        what_happens = _sentence(check["action"], check["summary"])
        full_text = check["summary"]
        risky = kind in ("public_post", "merge_main")
        copy_open = None
        if kind == "public_post":
            copy_open = {
                "label": "Copy and open LinkedIn",
                "text": full_text,
                "url": LINKEDIN_URL,
            }
        result.append({
            "id": check["id"],
            "what_happens": what_happens,
            "full_text": full_text,
            "kind": kind,
            "risky": risky,
            "copy_open": copy_open,
            "source": check["source"],
        })
    return result


def warning(rows: List[Dict[str, Any]], ids: List[int]) -> str:
    """Return a one-line warning counting risky kinds among the ticked ids.

    Risky kinds are public_post and merge_main. Returns empty string if none.
    """
    kind_to_phrase = {
        "public_post": "public posts",
        "merge_main": "merge to main",
    }
    counts = {phrase: 0 for phrase in kind_to_phrase.values()}
    for row in rows:
        if row["id"] in ids:
            phrase = kind_to_phrase.get(row["kind"])
            if phrase:
                counts[phrase] += 1
    parts = []
    for phrase in ("public posts", "merge to main"):
        if counts[phrase]:
            parts.append(f"{counts[phrase]} {phrase}")
    return ", ".join(parts)


def approve_many(
    ids: List[int],
    rows: List[Dict[str, Any]],
    decide: Callable[[int, bool, str, str], Any],
    owner_said: str,
    by: str,
) -> Dict[str, List[int]]:
    """Approve each ticked id by calling decide once per id.

    Returns dict with approved and skipped lists.
    Refuses all (returns all skipped) when `by` is not 'owner'.
    Skips ids not found in rows and rows where source equals `by` (self-block).
    """
    if by != "owner":
        return {"approved": [], "skipped": ids}

    row_by_id = {row["id"]: row for row in rows}
    approved = []
    skipped = []
    for id_ in ids:
        row = row_by_id.get(id_)
        if row is None:
            skipped.append(id_)
            continue
        if row["source"] == by:
            skipped.append(id_)
            continue
        decide(id_, True, owner_said, by)
        approved.append(id_)
    return {"approved": approved, "skipped": skipped}
