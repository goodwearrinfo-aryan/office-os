"""Basic Office: the made-up office a stranger sees first. It repeats every 60 seconds."""
from __future__ import annotations

from typing import Any, Dict, List

LOOP = 60
SLOT = 10

# id, name, group, one task for each ten seconds of the minute
AGENTS = [
    ("ada", "Ada", "Research", ("Compare hosting prices", "Read five sources", "List the open questions",
                                "Check the dates", "Sum up the prices", "Look for newer prices")),
    ("cy", "Cy", "Research", ("Read five sources", "Find two examples", "Sort the notes",
                              "Compare three guides", "Pick the best sources", "Read the last source")),
    ("ed", "Ed", "Research", ("Collect reader questions", "Group the questions", "Find short answers",
                              "Look up hard words", "Count the answers", "Tidy the list")),
    ("ben", "Ben", "Writing", ("Draft the guide", "Write the first page", "Add the price table",
                               "Shorten the opening", "Write the summary", "Fix the headings")),
    ("flo", "Flo", "Writing", ("Name the pictures", "Write the questions page", "Draft the welcome note",
                               "Make the steps shorter", "Write the last page", "Add the reading list")),
    ("di", "Di", "Checks", ("Check the links", "Check the spelling", "Check the price table",
                            "Read the guide aloud", "Check the page titles", "Check the dates again")),
    ("gus", "Gus", "Checks", ("Test the page on a phone", "Test the search box", "Time the page",
                              "Test the print view", "Test the menu", "Test the page again")),
    ("ivy", "Ivy", "Checks", ("Check the facts", "Check the examples", "Compare with the notes",
                              "Check the summary", "Check the names", "Make the final check")),
]
GROUPS = ("Research", "Writing", "Checks")
PATTERN = ("working", "working", "waiting", "idle", "working", "failed")
QUESTIONS = {"Research": "Use the newer source?", "Writing": "Publish the page?", "Checks": "Accept this small change?"}

# second it starts, from, to, what is handed over
HANDOVERS = ((4, "ada", "ben", "Hosting prices"), (18, "ben", "di", "The first draft"),
             (33, "di", "flo", "Two broken links"), (47, "flo", "ivy", "The questions page"))


def _agent(row: tuple, n: int, at: float, s: float) -> Dict[str, Any]:
    """One agent as it looks at second s of the minute."""
    ident, name, group, tasks = row
    slot = int(s // SLOT)
    state = PATTERN[(slot + n) % len(PATTERN)]
    task = "" if state == "idle" else tasks[slot]
    lines: List[str] = []
    if state == "working":
        now = int(s % SLOT) + 1
        lines = ([f"Step {k} of {SLOT} done" for k in range(1, now)] + [f"Step {now} of {SLOT} now"])[-3:]
    elif state == "failed":
        lines = ["The page did not load. Trying again soon"]
    question = QUESTIONS[group] if state == "waiting" else ""
    return {"id": ident, "name": name, "state": state, "task": task,
            "since": at - s % SLOT, "lines": lines, "question": question}


def _log(at: float, s: float) -> List[Dict[str, Any]]:
    """This minute's handovers so far, newest first."""
    names = {row[0]: row[1] for row in AGENTS}
    return [{"at": at - (s - start), "text": f"{names[a]} handed {what} to {names[b]}"}
            for start, a, b, what in reversed(HANDOVERS) if start <= s][:8]


def board(at: float) -> Dict[str, Any]:
    """The whole sample office at one moment."""
    s = at % LOOP
    people = [(row[2], _agent(row, n, at, s)) for n, row in enumerate(AGENTS)]
    return {
        "at": at, "title": "Sample office", "sample": True,
        "groups": [{"name": g, "agents": [a for home, a in people if home == g]} for g in GROUPS],
        "handovers": [{"from": a, "to": b, "task": what} for start, a, b, what in HANDOVERS if start <= s < start + 4],
        "log": _log(at, s),
    }
