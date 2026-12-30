from __future__ import annotations

import html
from typing import Any


def panel_html(data: dict[str, Any]) -> str:
    """Return a small HTML section for the Dost practice panel.

    The section has id="dost-practice" and contains only plain text with all
    values escaped. Missing fields show as a dash. An empty dict shows
    'No practice rounds yet.' No script tags, inline handlers, or outside links.
    """
    if not data:
        return '<section id="dost-practice">No practice rounds yet.</section>'

    parts = ['<section id="dost-practice">']

    version = data.get("version")
    parts.append(f"Version in use: {html.escape(str(version)) if version is not None else '-'}")

    rounds = data.get("rounds") or []
    if rounds:
        parts.append("Last 5 rounds:")
        for r in rounds[:5]:
            when = r.get("when")
            what = r.get("what")
            score_before = r.get("score_before")
            score_after = r.get("score_after")
            kept = r.get("kept")

            when_s = html.escape(str(when)) if when is not None else "-"
            what_s = html.escape(str(what)) if what is not None else "-"
            before_s = html.escape(str(score_before)) if score_before is not None else "-"
            after_s = html.escape(str(score_after)) if score_after is not None else "-"
            kept_s = "kept" if kept else "not kept" if kept is not None else "-"

            parts.append(
                f"  {when_s} — {what_s} — before: {before_s} — after: {after_s} — {kept_s}"
            )

        newest = rounds[0]
        before_n = newest.get("score_before")
        after_n = newest.get("score_after")
        before_s = html.escape(str(before_n)) if before_n is not None else "-"
        after_s = html.escape(str(after_n)) if after_n is not None else "-"
        parts.append(f"Newest — before: {before_s} — after: {after_s}")
    else:
        parts.append("No practice rounds yet.")

    parts.append("</section>")
    return "\n".join(parts)
