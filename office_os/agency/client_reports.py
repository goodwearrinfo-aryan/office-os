"""Office agency client reports.

Plain-word weekly summaries, short before-and-after case studies, and a small
HTML wrapper for client-facing text.

Rules kept here:
- Nothing is sent, paid, deleted or merged; these functions only build text.
- Case studies use finished jobs only and invent nothing.
- Money, when shown, is paise as an int.
- The suite is always called Office, never "crew".
"""

from html import escape

DONE = "done"
DOING = "doing"
WAITING = "waiting"
STATUSES = (DONE, DOING, WAITING)

DEFAULT_COLOUR = "#333333"


def _jobs(jobs):
    """Yield the job dicts in jobs, skipping anything that is not a mapping."""
    for job in jobs or ():
        if hasattr(job, "get"):
            yield job


def _with_status(jobs, status):
    """Return the jobs whose status is exactly status."""
    return [job for job in _jobs(jobs) if job.get("status") == status]


def _count_line(word, count):
    """Return '3 done' style words for one status."""
    return f"{count} {word}"


def weekly(client, jobs):
    """Return a plain-word line for the week's done, doing and waiting jobs."""
    name = str(client)
    counts = {status: len(_with_status(jobs, status)) for status in STATUSES}
    parts = [_count_line(status, counts[status]) for status in STATUSES]
    return f"Office week for {name}: " + ", ".join(parts) + "."


def _case_lines(job):
    """Return the before and after words of one finished job, if both exist."""
    before = job.get("before")
    after = job.get("after")
    lines = []
    if before:
        lines.append(f"Before: {before}")
    if after:
        lines.append(f"After: {after}")
    return lines


def _money_line(job):
    """Return a paise line for a finished job when both amounts are ints."""
    before = job.get("paise_before")
    after = job.get("paise_after")
    if isinstance(before, int) and isinstance(after, int):
        return f"Cost before: {before} paise. Cost after: {after} paise."
    return None


def case_study(client, jobs):
    """Return a short before-and-after note built from finished jobs only."""
    name = str(client)
    finished = _with_status(jobs, DONE)
    if not finished:
        return f"Office case study for {name}: no finished jobs yet, nothing to show."
    lines = []
    for job in finished:
        lines.extend(_case_lines(job))
        money = _money_line(job)
        if money:
            lines.append(money)
    if not lines:
        return f"Office case study for {name}: finished jobs have no before or after notes yet."
    return f"Office case study for {name}: " + " ".join(lines) + " Please check."


def _colour_or_default(colour):
    """Return the colour text, or a plain default when it is missing."""
    colour = str(colour).strip() if colour else ""
    return colour or DEFAULT_COLOUR


def brand(text, name, colour=None):
    """Wrap text in simple HTML carrying the client's name and colour."""
    body = escape(str(text))
    title = escape(str(name))
    colour = escape(_colour_or_default(colour))
    return (
        f'<div class="office-report" style="color: {colour};">'
        f"<p>Office for {title}</p>"
        f"<p>{body}</p>"
        f"</div>"
    )
