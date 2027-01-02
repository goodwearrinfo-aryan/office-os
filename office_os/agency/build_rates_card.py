"""Build rates card for the Office dashboard.

card(rates) -> plain text headline + one line per pass reason.
compare(before, after) -> one line with first_try and overall rate changes in pp.
"""
from __future__ import annotations

from typing import Dict, Any


def card(rates: Dict[str, Any]) -> str:
    """Return dashboard text for build rates.

    rates keys: finished, passed, first_try, pass_rate, first_try_rate, by_how.
    by_how keys: first_try, fix_1, kept_files, swarm (counts).
    """
    finished = int(rates.get("finished", 0) or 0)
    if finished == 0:
        return "No builds finished yet."

    passed = int(rates.get("passed", 0) or 0)
    first_try = int(rates.get("first_try", 0) or 0)

    lines = [f"Builds today: {finished} of {passed} passed, {first_try} on the first try"]

    by_how = rates.get("by_how", {}) or {}
    reason_order = [
        ("first_try", "first try"),
        ("fix_1", "fix 1"),
        ("kept_files", "kept files"),
        ("swarm", "swarm"),
    ]
    for key, label in reason_order:
        count = int(by_how.get(key, 0) or 0)
        if count:
            lines.append(f"{label}: {count}")

    return "\n".join(lines)


def compare(before: Dict[str, Any], after: Dict[str, Any]) -> str:
    """Return one line describing change in first_try_rate and pass_rate in percentage points."""
    before_first = int(before.get("first_try_rate", 0) or 0)
    after_first = int(after.get("first_try_rate", 0) or 0)
    before_overall = int(before.get("pass_rate", 0) or 0)
    after_overall = int(after.get("pass_rate", 0) or 0)

    first_diff = after_first - before_first
    overall_diff = after_overall - before_overall

    def fmt(diff: int) -> str:
        if diff > 0:
            return f"up {diff}pp"
        if diff < 0:
            return f"down {abs(diff)}pp"
        return "unchanged"

    return f"first_try {fmt(first_diff)}, overall {fmt(overall_diff)}"
