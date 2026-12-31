"""Approval batch helpers for the Approvals page.

Turns pending checks into readable rows and warns about risky kinds.
Also provides approve_many and warning functions.
"""
from __future__ import annotations

from typing import Any, Dict, List


def _classify_kind(action: str, summary: str) -> str:
    """Return kind from action and summary words."""
    text = (action + " " + summary).lower()
    if "post" in text or "publish" in text:
        return "public_post"
    if "delete" in text or "remove" in text:
        return "delete"
    if any(word in text for word in ("pay", "spend", "money", "refund")):
        return "money"
    if "merge_into_main" in text or "merge to main" in text:
        return "merge_main"
    if any(word in text for word in ("send", "email", "message")):
        return "message"
    return "other"


def _copy_open(kind: str, full_text: str) -> Dict[str, Any] | None:
    if kind == "public_post":
        return {
            "label": "Copy and open LinkedIn",
            "text": full_text,
            "url": "https://www.linkedin.com/feed/",
        }
    return None


def _warning_label(kind: str) -> str:
    """Return the display label for a risky kind."""
    if kind == "merge_main":
        return "merge to main"
    return kind.replace("_", " ")


def rows(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return one row per check with kind, what_happens, full_text, risky, copy_open."""
    result: List[Dict[str, Any]] = []
    for c in checks:
        kind = _classify_kind(c["action"], c["summary"])
        copy = _copy_open(kind, c["summary"])
        result.append(
            {
                "id": c["id"],
                "source": c.get("source"),
                "what_happens": f"{c['action']}. {c['summary']}",
                "full_text": c["summary"],
                "kind": kind,
                "risky": kind in ("public_post", "delete", "money", "merge_main"),
                "copy_open": copy,
            }
        )
    return result


def warning(rows: List[Dict[str, Any]], ids: List[int]) -> str:
    """Count risky kinds for the given ids and return a summary line."""
    risky_counts: Dict[str, int] = {}
    for row in rows:
        if row["id"] in ids and row["risky"]:
            kind = row["kind"]
            risky_counts[kind] = risky_counts.get(kind, 0) + 1
    if not risky_counts:
        return ""
    parts: List[str] = []
    for kind, count in risky_counts.items():
        label = _warning_label(kind)
        parts.append(f"{count} {label}")
    return ", ".join(parts)


def approve_many(
    ids: List[int],
    rows: List[Dict[str, Any]],
    decide: Any,
    owner_said: str,
    by: str,
) -> Dict[str, List[int]]:
    """Approve each ticked id by calling decide once per id.

    Skips ids not in rows. Refuses (returns everything skipped) when by is not 'owner'.
    Never approves a row whose source equals by.
    """
    if by != "owner":
        return {"approved": [], "skipped": ids}

    row_by_id: Dict[int, Dict[str, Any]] = {r["id"]: r for r in rows}
    approved: List[int] = []
    skipped: List[int] = []

    for i in ids:
        if i not in row_by_id:
            skipped.append(i)
            continue
        row = row_by_id[i]
        if row.get("source") == by:
            skipped.append(i)
            continue
        decide(i, True, owner_said, by)
        approved.append(i)

    return {"approved": approved, "skipped": skipped}
