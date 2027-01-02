"""HTML panel for Dost practice rounds."""
from __future__ import annotations

import html
from typing import Any, Dict, List


def dost_practice_panel_html(data: Dict[str, Any]) -> str:
    """Return a <section id="dost-practice"> with escaped plain text from practice data."""
    if not data:
        return '<section id="dost-practice">No practice rounds yet.</section>'

    parts: List[str] = ['<section id="dost-practice">']

    version = data.get("version")
    parts.append(f"Version: {html.escape(str(version)) if version is not None else '-'}")

    rounds = data.get("rounds", [])
    if not isinstance(rounds, list):
        rounds = []

    # Show at most last 5 rounds
    shown = rounds[-5:]

    if not shown:
        parts.append("No practice rounds yet.")
    else:
        for r in shown:
            when = r.get("when")
            what = r.get("what")
            before = r.get("before")
            after = r.get("after")
            kept = r.get("kept")

            when_s = html.escape(str(when)) if when is not None else "-"
            what_s = html.escape(str(what)) if what is not None else "-"
            before_s = html.escape(str(before)) if before is not None else "-"
            after_s = html.escape(str(after)) if after is not None else "-"
            kept_s = "kept" if kept else "not kept"

            parts.append(
                f"Round: when={when_s} what={what_s} before={before_s} after={after_s} {kept_s}"
            )

    # Newest before/after line
    if shown:
        newest = shown[-1]
        before = newest.get("before")
        after = newest.get("after")
        before_s = html.escape(str(before)) if before is not None else "-"
        after_s = html.escape(str(after)) if after is not None else "-"
        parts.append(f"Newest: before={before_s} after={after_s}")

    parts.append("</section>")
    return "\n".join(parts)
