"""Office words for small Indian businesses.

Defines three pure functions that turn Office's machine lines into words its owner reads in the app.
"""

from __future__ import annotations

import re


def title(text: str | None) -> str:
    """Return text without spaces at its ends and without a leading 'Crew:' in any case,
    the rest starting with a capital letter; other text only loses the spaces at its ends.
    When nothing is left after 'Crew:' return the text as it was; None gives ''."""
    if text is None:
        return ""
    stripped = text.strip()
    if stripped.lower().startswith("crew:"):
        rest = stripped[5:].strip()
        if rest:
            return rest.capitalize()
        else:
            return stripped
    return stripped


def why(text: str | None) -> str:
    """Return a plain sentence based on the text.
    - If the text contains 's limit)' anywhere, return 'The model was too slow, so the job goes to the next worker.'
    - If the text contains 'tests still fail' or 'tests fail' (case-insensitive), return 'The code didn't pass its tests yet.'
    - If the text contains 'answered' followed by a space and a 5xx number (500-599), return 'The strong model had a fault, so the quick one took over.'
    - If the text contains 'answered' followed by a space and a 4xx number (400-499), return 'The strong model was busy, so the quick one took over.'
    - Otherwise, return the text unchanged.
    None gives ''."""
    if text is None:
        return ""
    txt = text.strip()
    if "s limit)" in txt:
        return "The model was too slow, so the job goes to the next worker."
    low = txt.lower()
    if "tests still fail" in low or "tests fail" in low:
        return "The code didn't pass its tests yet."
    # Look for 'answered' followed by a number
    for match in re.finditer(r"answered\s+(\d+)", txt, re.IGNORECASE):
        num = int(match.group(1))
        if 500 <= num <= 599:
            return "The strong model had a fault, so the quick one took over."
        if 400 <= num <= 499:
            return "The strong model was busy, so the quick one took over."
    return txt


def tidy(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Rows are dicts with ref, name and when, newest first. Return a new list of new dicts and leave the given ones as they were.
    Every name goes through title(). Rows named 'Changelog line for PR #N' become one row at the place of the first, which keeps the first row's ref and when; its name lists the PR numbers once each, in order: with one number 'Changelog line for PR #N', with two 'Changelog lines for PR #207 and #65', with three '#9, #8 and #7', with more the first three and the count: 'Changelog lines for PR #9, #8, #7 and 2 more'. At most 80 lines."""
    if not rows:
        return []

    # First pass: collect all PR numbers from changelog rows in order of appearance (newest first)
    pr_numbers: list[str] = []
    first_changelog_idx = -1
    for idx, row in enumerate(rows):
        name = row["name"]
        if name.startswith("Changelog line for PR "):
            if first_changelog_idx == -1:
                first_changelog_idx = idx
            # Extract all #N from this name
            for part in name.split("#")[1:]:
                num = part.split()[0] if part.split() else part
                # Remove any non-digit suffix (like commas)
                num = "".join(ch for ch in num if ch.isdigit())
                if num and num not in pr_numbers:
                    pr_numbers.append(num)

    # If no changelog rows, just apply title to each name
    if first_changelog_idx == -1:
        return [{"ref": r["ref"], "name": title(r["name"]), "when": r["when"]} for r in rows]

    # Build combined name
    if len(pr_numbers) == 1:
        combined_name = f"Changelog line for PR #{pr_numbers[0]}"
    elif len(pr_numbers) == 2:
        combined_name = f"Changelog lines for PR #{pr_numbers[0]} and #{pr_numbers[1]}"
    else:
        first_three = pr_numbers[:3]
        remaining = len(pr_numbers) - 3
        if remaining > 0:
            combined_name = f"Changelog lines for PR #{first_three[0]}, #{first_three[1]}, #{first_three[2]} and {remaining} more"
        else:
            combined_name = f"Changelog lines for PR #{first_three[0]}, #{first_three[1]}, #{first_three[2]}"

    # Build new rows
    new_rows: list[dict[str, str]] = []
    for idx, row in enumerate(rows):
        if row["name"].startswith("Changelog line for PR "):
            if idx == first_changelog_idx:
                new_rows.append({"ref": row["ref"], "name": combined_name, "when": row["when"]})
            # else skip
        else:
            new_rows.append({"ref": row["ref"], "name": title(row["name"]), "when": row["when"]})

    return new_rows
