"""Additional dashboard helper functions for the Office agency module."""

def search(query, jobs, checks, docs):
    """Return items whose title or details contain the query (case‑insensitive).

    The result items are dictionaries with ``title`` and ``details`` keys.
    """
    q = query.lower()
    matches = []

    for job in jobs:
        title = job["title"]
        details = job.get("description", "")
        if q in title.lower() or q in details.lower():
            matches.append({"title": title, "details": details})

    for chk in checks:
        title = chk["title"]
        details = chk["details"]
        if q in title.lower() or q in details.lower():
            matches.append({"title": title, "details": details})

    for doc in docs:
        title = doc["title"]
        details = doc["body"]
        if q in title.lower() or q in details.lower():
            matches.append({"title": title, "details": details})

    return matches


def shortcuts():
    """List the main keyboard shortcuts available in the dashboard."""
    return [
        ("Ctrl+N", "New job"),
        ("Ctrl+S", "Save draft"),
        ("Ctrl+P", "Print"),
        ("Ctrl+F", "Find"),
        ("Ctrl+E", "Export"),
    ]


def glossary():
    """Plain‑word meanings for terms shown on the dashboard."""
    return {
        "job": "A task or assignment to be completed.",
        "approval": "Verification step to confirm correctness.",
        "note": "Brief written remark or record.",
        "status": "Current state of an item.",
        "priority": "Importance level assigned to a task.",
    }


def export_csv(rows, headers):
    """Convert a table (rows and headers) to CSV formatted text."""
    lines = [",".join(str(h) for h in headers)]
    for row in rows:
        lines.append(",".join(str(v) for v in row))
    return "\n".join(lines)
