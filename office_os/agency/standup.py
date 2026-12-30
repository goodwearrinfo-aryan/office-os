"""Short standup notes and weekly plans for Office.

Plain text helpers only: nothing here sends, pays, deletes or merges.
"""
from datetime import timedelta

DONE = "done"
DOING = "doing"
STUCK = "stuck"
NONE = "none"
WEEK_LIMIT = 7


def _titles(jobs, status, day):
    """Titles of jobs with this status on this day, in order."""
    return [j["title"] for j in jobs if j.get("status") == status and j.get("day") == day]


def _line(label, titles):
    """One standup line, or the none word when there is nothing."""
    return "%s: %s" % (label, ", ".join(titles) if titles else NONE)


def note(manager, jobs, day):
    """Three short lines: done yesterday, doing today, stuck on."""
    yesterday = day - timedelta(days=1)
    return [
        _line("done yesterday", _titles(jobs, DONE, yesterday)),
        _line("doing today", _titles(jobs, DOING, day)),
        _line("stuck on", _titles(jobs, STUCK, day)),
    ]


def _open_items(jobs, plan):
    """Plan items whose title is not already done."""
    done = {j.get("title") for j in jobs if j.get("status") == DONE}
    return [p for p in plan if p.get("title") not in done]


def _entry(manager, item):
    """One weekly entry for Office: manager, title and day."""
    return {"manager": manager, "title": item.get("title"), "day": item.get("day")}


def week(manager, jobs, plan):
    """The week's plan: next open items from the running plan, at most 7."""
    return [_entry(manager, item) for item in _open_items(jobs, plan)[:WEEK_LIMIT]]
