"""Prompt parts manager for Office OS.

Fits a prompt by dropping or trimming lowest-priority parts,
never cutting the goal or the rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class PromptPart:
    """A named prompt part with a priority level."""
    name: str
    priority: int
    text: str


def fit(parts: List[PromptPart], limit_chars: int) -> str:
    """Trim or drop parts until the prompt fits *limit_chars*.

    Parts with lower priority are removed first. The *goal* and *rules*
    parts are never dropped or trimmed.

    Returns the concatenated text of the kept parts and a report of
    what was cut.
    """
    goal_text = ""
    rules_text = ""
    mutable: List[PromptPart] = []

    for part in parts:
        if part.name == "goal":
            goal_text = part.text
        elif part.name == "rules":
            rules_text = part.text
        else:
            mutable.append(part)

    # Lowest priority first: keep what fits, drop what does not.
    mutable_sorted = sorted(mutable, key=lambda p: p.priority)

    current_length = len(goal_text) + len(rules_text)
    kept: List[PromptPart] = []
    cut_names: List[str] = []

    for part in mutable_sorted:
        if current_length + len(part.text) <= limit_chars:
            kept.append(part)
            current_length += len(part.text)
        else:
            cut_names.append(part.name)

    # If still over the limit, trim the lowest-priority kept part.
    if current_length > limit_chars and kept:
        last = min(kept, key=lambda p: p.priority)
        allowed = limit_chars - (current_length - len(last.text))
        if allowed > 0:
            kept = [
                PromptPart(last.name, last.priority, last.text[:allowed])
                if p is last else p
                for p in kept
            ]
            cut_names.append(f"{last.name}_trimmed")
            current_length = limit_chars
        else:
            kept = [p for p in kept if p is not last]
            cut_names.append(last.name)
            current_length -= len(last.text)

    kept_text = " ".join([goal_text, rules_text] + [p.text for p in kept]).strip()
    report = "Cut: " + (", ".join(cut_names) if cut_names else "none")
    return kept_text + "\n" + report


__all__ = ["fit", "PromptPart"]
