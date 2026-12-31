"""Build rates card for the Office dashboard.

card(rates) -> headline + one line per pass type.
compare(before, after) -> one line with first-try and overall rate changes in pp.
"""
from __future__ import annotations

from typing import Dict


def card(rates: Dict[str, int]) -> str:
    """Plain text card for the dashboard.

    rates keys: finished, passed, first_try, pass_rate, first_try_rate, by_how
    by_how is a dict with keys: first_try, fix_1, kept_files, swarm
    """
    finished = int(rates.get("finished", 0))
    if finished == 0:
        return "No builds finished yet."

    passed = int(rates.get("passed", 0))
    first_try = int(rates.get("first_try", 0))
    by_how = rates.get("by_how", {}) or {}

    lines = [f"Builds today: {passed} of {finished} passed, {first_try} on the first try"]

    # Order matters for display
    for key, label in [
        ("first_try", "first try"),
        ("fix_1", "fix 1"),
        ("kept_files", "kept files"),
        ("swarm", "swarm"),
    ]:
        count = int(by_how.get(key, 0))
        if count:
            lines.append(f"{label}: {count}")

    return "\n".join(lines)


def compare(before: Dict[str, int], after: Dict[str, int]) -> str:
    """One line with first-try and overall rate changes in percentage points."""
    before_ft = int(before.get("first_try_rate", 0))
    after_ft = int(after.get("first_try_rate", 0))
    before_ov = int(before.get("pass_rate", 0))
    after_ov = int(after.get("pass_rate", 0))

    ft_diff = after_ft - before_ft
    ov_diff = after_ov - before_ov

    def fmt(d: int) -> str:
        return f"{d:+d}pp"

    return f"first_try {fmt(ft_diff)}, overall {fmt(ov_diff)}"
