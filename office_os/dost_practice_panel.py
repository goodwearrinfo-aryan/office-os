from __future__ import annotations

import html
from typing import Any, Dict, List


def panel_html(data: Dict[str, Any]) -> str:
    """Return an HTML section for the Dost practice panel.

    The section contains plain text only, with all values HTML-escaped.
    """
    if not data:
        return '<section id="dost-practice">No practice rounds yet.</section>'

    version = data.get("version", "—")
    rounds: List[Dict[str, Any]] = data.get("rounds", [])

    # Take the last 5 rounds (most recent)
    recent = rounds[-5:]

    lines = []
    lines.append(f"Version in use: {html.escape(str(version))}")
    if recent:
        lines.append("Last 5 rounds:")
        for r in recent:
            when = html.escape(str(r.get("when", "—")))
            attempt = html.escape(str(r.get("attempt", "—")))
            before = html.escape(str(r.get("before", "—")))
            after = html.escape(str(r.get("after", "—")))
            kept_val = r.get("kept")
            if kept_val is True:
                kept = "kept"
            elif kept_val is False:
                kept = "not kept"
            else:
                kept = "—"
            lines.append(f"{when} | {attempt} | before {before} | after {after} | {kept}")
    else:
        lines.append("Last 5 rounds: —")

    # Newest scores line (from the most recent round, if any)
    if rounds:
        last = rounds[-1]
        before = html.escape(str(last.get("before", "—")))
        after = html.escape(str(last.get("after", "—")))
    else:
        before = "—"
        after = "—"
    lines.append(f"Newest scores: before {before} | after {after}")

    content = "\n".join(lines)
    return f'<section id="dost-practice">{content}</section>'
