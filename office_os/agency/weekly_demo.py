"""Weekly demo script for Office.

This module only writes text. It never sends a message, pays, deletes
or merges anything. A person makes the video later, from the script.

Every outside call is injected: the caller passes ``now`` in, and the
data comes in as plain lists. Nothing here reads a clock, a file or a
network.
"""

from __future__ import annotations

import datetime as _dt

__all__ = [
    "WEEK_DAYS",
    "MAX_SCENES",
    "FINISHED",
    "MERGED",
    "OPENED",
    "week",
    "script",
    "learned_note",
]

WEEK_DAYS = 7
MAX_SCENES = 8
FINISHED = "finished"
MERGED = "merged"
OPENED = "opened"
_SHOWN_STATES = (MERGED, OPENED)
_EMPTY = "- Nothing this week."


def _day(value):
    """Return the date part of a datetime or date, else None."""
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    return None


def _text(item, key):
    """Return one clean line of text from a field, or an empty string."""
    value = item.get(key)
    if value is None:
        return ""
    return " ".join(str(value).split())


def _in_week(item, key, start):
    """True when the item's date field falls in the last WEEK_DAYS days."""
    day = _day(item.get(key))
    if day is None:
        return False
    return start <= day <= start + _dt.timedelta(days=WEEK_DAYS - 1)


def _sort_key(item):
    """Sort key that puts items without a date first."""
    day = _day(item.get("finished_at")) or _dt.date.min
    return (day, _text(item, "id"))


def _finished_jobs(jobs, start):
    """Keep finished builds from the last week, oldest first."""
    kept = [
        dict(job)
        for job in jobs
        if _text(job, "status") == FINISHED and _in_week(job, "finished_at", start)
    ]
    kept.sort(key=_sort_key)
    return kept


def _week_prs(prs, start):
    """Keep merged or opened pull requests from the last week."""
    kept = [
        dict(pr)
        for pr in prs
        if _text(pr, "state") in _SHOWN_STATES
        and _in_week(pr, "updated_at", start)
    ]
    kept.sort(key=lambda pr: (_day(pr.get("updated_at")) or _dt.date.min, _text(pr, "id")))
    return kept


def _count_state(prs, state):
    """Count pull requests in one state."""
    return sum(1 for pr in prs if _text(pr, "state") == state)


def _lines(items, key):
    """Clean lines from a field, without repeats, capped at MAX_SCENES."""
    out = []
    for item in items:
        line = _text(item, key)
        if line and line not in out:
            out.append(line)
    return out[:MAX_SCENES]


def _learned(finished):
    """Build the three one-line lists Office learned from."""
    prompts = []
    errors = []
    fixed = []
    for job in finished:
        note = _text(job, "prompt_note")
        if note:
            name = _text(job, "prompt_id") or _text(job, "name") or _text(job, "id")
            prompts.append("Prompt %s now says: %s" % (name, note))
        before = _text(job, "error_before")
        if not before:
            continue
        name = _text(job, "name") or _text(job, "id")
        if _text(job, "error_after"):
            fixed.append("%s passed after failing with: %s" % (name, before))
        else:
            errors.append("Stopped repeating: %s" % before)
    return {
        "prompts": prompts[:MAX_SCENES],
        "errors": errors[:MAX_SCENES],
        "fixed": fixed[:MAX_SCENES],
    }


def week(jobs, prs, now):
    """Collect the last 7 days of finished builds and pull requests."""
    end = _day(now)
    if end is None:
        raise ValueError("now must be a date or datetime")
    start = end - _dt.timedelta(days=WEEK_DAYS - 1)
    finished = _finished_jobs(jobs, start)
    pull_requests = _week_prs(prs, start)
    return {
        "start": start,
        "end": end,
        "days": WEEK_DAYS,
        "finished": finished,
        "prs": pull_requests,
        "learned": _learned(finished),
    }


def _scene_name(job):
    """Plain name for a scene."""
    return _text(job, "name") or _text(job, "id") or "a build"


def _scene_what(job):
    """One line saying what the build does."""
    what = _text(job, "what")
    if what:
        return what
    return "%s is ready in Office." % _scene_name(job)


def _scene_show(job):
    """One line saying what to show on screen."""
    show = _text(job, "show")
    if show:
        return show
    return "Show the Office screen for %s." % _scene_name(job)


def _scenes(finished):
    """At most MAX_SCENES scenes, one per finished build."""
    scenes = []
    for job in finished[:MAX_SCENES]:
        scenes.append(
            {
                "name": _scene_name(job),
                "what": _scene_what(job),
                "show": _scene_show(job),
            }
        )
    return scenes


def _closing(week_data):
    """One closing line, using only numbers from the data."""
    prs = week_data["prs"]
    done = len(week_data["finished"])
    merged = _count_state(prs, MERGED)
    opened = _count_state(prs, OPENED)
    if done == 0 and not prs:
        return "Office had a quiet week. Nothing to show yet."
    return (
        "That is all Office did this week: %d builds finished, "
        "%d pull requests merged, %d pull requests opened." % (done, merged, opened)
    )


def script(week_data):
    """Write a short Markdown demo script for the week."""
    lines = ["# Office demo, week of %s" % week_data["start"].isoformat(), ""]
    scenes = _scenes(week_data["finished"])
    if not scenes:
        lines += ["No finished builds this week.", ""]
    for number, scene in enumerate(scenes, 1):
        lines += [
            "## Scene %d - %s" % (number, scene["name"]),
            "",
            "- What it does: %s" % scene["what"],
            "- Show: %s" % scene["show"],
            "",
        ]
    lines += [_closing(week_data), ""]
    return "\n".join(lines)


def _section(title, items):
    """One Markdown section with at most MAX_SCENES one-line items."""
    lines = ["## %s" % title, ""]
    if items:
        lines += ["- %s" % item for item in items[:MAX_SCENES]]
    else:
        lines += [_EMPTY]
    lines += [""]
    return lines


def learned_note(week_data):
    """Write the 'what Office learned this week' note."""
    learned = week_data.get("learned") or {}
    lines = ["# What Office learned this week", ""]
    lines += _section("Prompts improved", learned.get("prompts", []))
    lines += _section("Errors stopped repeating", learned.get("errors", []))
    lines += _section("Builds that passed after failing", learned.get("fixed", []))
    return "\n".join(lines)
