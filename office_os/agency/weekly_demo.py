"""Weekly demo script for Office.

`week` gathers the last seven days of finished builds and open or merged
pull requests. `script` turns that into a short Markdown demo script and
`learned_note` writes what Office learned. Nothing is sent, paid, deleted
or merged here; a person makes the video later from the script.

Only the standard library is used. Every outside value (the clock, the
jobs, the pull requests) is passed in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping, Optional, Sequence, Tuple

APP_NAME = "Office"
WEEK_DAYS = 7
MAX_SCENES = 8

PROMPT = "prompt"
ERROR = "error"
FIXED = "fixed"

OPEN_STATES = ("open", "opened")
MERGED_STATES = ("merged", "merge")

CLOSING = "That is all Office did this week. Thank you for watching."
QUIET_LINE = "No finished builds this week."
NOTHING_NEW = "Nothing new this week."

PROMPT_HEAD = "Prompts Office improved"
ERROR_HEAD = "Errors Office stopped repeating"
FIXED_HEAD = "Builds that pass now"


@dataclass
class Job:
    """One finished build."""

    name: str = ""
    finished_at: Any = None
    what_it_does: str = ""
    show_on_screen: str = ""
    prompt_improved: bool = False
    error_stopped: str = ""
    failed_before: bool = False
    passed: bool = True


@dataclass
class PullRequest:
    """One pull request."""

    title: str = ""
    state: str = "open"
    opened_at: Any = None
    merged_at: Any = None
    what_it_does: str = ""
    show_on_screen: str = ""


@dataclass
class Scene:
    """One scene of the demo."""

    title: str
    does: str
    show: str


@dataclass
class Learned:
    """One line about what Office learned."""

    kind: str
    line: str


@dataclass
class Week:
    """Seven days of work, ready to be written up."""

    start: datetime
    end: datetime
    scenes: Tuple[Scene, ...] = ()
    extra: int = 0
    learned: Tuple[Learned, ...] = field(default_factory=tuple)


def _get(item: Any, key: str, default: Any = None) -> Any:
    """Read a field from a dataclass or a mapping."""
    if isinstance(item, Mapping):
        value = item.get(key, default)
    else:
        value = getattr(item, key, default)
    return default if value is None else value


def _as_time(value: Any) -> Optional[datetime]:
    """Turn a datetime, date or ISO text into a datetime, or None."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _text(value: Any) -> str:
    """Fold a value into one plain line."""
    if value is None:
        return ""
    return " ".join(str(value).split())


def _in_window(when: Optional[datetime], start: datetime, end: datetime) -> bool:
    """True when a time falls inside the week, ends included."""
    if when is None:
        return False
    return start <= when <= end


def _builds_in(jobs: Iterable[Any], start: datetime, end: datetime) -> list:
    """Finished builds from the week, oldest first."""
    found = []
    for job in jobs or ():
        when = _as_time(_get(job, "finished_at"))
        if _in_window(when, start, end):
            found.append((when, job))
    found.sort(key=lambda pair: pair[0])
    return [job for _, job in found]


def _pulls_in(pulls: Iterable[Any], start: datetime, end: datetime) -> list:
    """Open and merged pull requests from the week, oldest first."""
    found = []
    for pull in pulls or ():
        state = _text(_get(pull, "state", "")).lower()
        if state not in OPEN_STATES and state not in MERGED_STATES:
            continue
        when = _as_time(_get(pull, "opened_at")) or _as_time(_get(pull, "merged_at"))
        if _in_window(when, start, end):
            found.append((when, pull))
    found.sort(key=lambda pair: pair[0])
    return [pull for _, pull in found]


def _scene_for_build(job: Any) -> Scene:
    """One scene for one finished build."""
    name = _text(_get(job, "name")) or "this build"
    does = _text(_get(job, "what_it_does")) or name
    show = _text(_get(job, "show_on_screen")) or "the screen with " + name
    return Scene(name, does, show)


def _scene_for_pull(pull: Any) -> Scene:
    """One scene for one pull request."""
    title = _text(_get(pull, "title")) or "this change"
    does = _text(_get(pull, "what_it_does")) or title
    show = _text(_get(pull, "show_on_screen")) or "the screen with " + title
    return Scene(title, does, show)


def _scenes(items: Sequence[Any]) -> Tuple[Scene, ...]:
    """One scene per item, in the order given."""
    scenes = []
    for item in items:
        if isinstance(item, PullRequest) or (
            not isinstance(item, Mapping) and hasattr(item, "state")
        ):
            scenes.append(_scene_for_pull(item))
        else:
            scenes.append(_scene_for_build(item))
    return tuple(scenes)


def _learned_lines(jobs: Iterable[Any]) -> Tuple[Learned, ...]:
    """One line each for prompts, errors and builds that now pass."""
    lines = []
    for job in jobs or ():
        name = _text(_get(job, "name")) or "a build"
        if _get(job, "prompt_improved", False):
            lines.append(Learned(PROMPT, APP_NAME + " improved a prompt for " + name + "."))
        error = _text(_get(job, "error_stopped"))
        if error:
            lines.append(Learned(ERROR, APP_NAME + " stopped repeating this error: " + error))
        if _get(job, "failed_before", False) and _get(job, "passed", True):
            lines.append(Learned(FIXED, APP_NAME + " built " + name + " after it failed before."))
    return tuple(lines)


def _window_label(start: datetime, end: datetime) -> str:
    """A plain day range for the title."""
    return start.strftime("%d %b") + " to " + end.strftime("%d %b")


def week(jobs: Iterable[Any], pulls: Iterable[Any], now: datetime) -> Week:
    """Collect the last seven days of builds and pull requests."""
    end = _as_time(now) or datetime.now()
    start = end - timedelta(days=WEEK_DAYS)
    builds = _builds_in(jobs, start, end)
    open_pulls = _pulls_in(pulls, start, end)
    items = list(builds) + list(open_pulls)
    scenes = _scenes(items)
    kept = scenes[:MAX_SCENES]
    return Week(
        start=start,
        end=end,
        scenes=kept,
        extra=max(0, len(scenes) - MAX_SCENES),
        learned=_learned_lines(builds),
    )


def script(data: Week) -> str:
    """Write the demo script as short Markdown."""
    lines = ["# Office demo, " + _window_label(data.start, data.end), ""]
    if not data.scenes:
        lines.append(QUIET_LINE)
    for number, scene in enumerate(data.scenes, 1):
        lines.append("## Scene %d: %s" % (number, scene.title))
        lines.append("- What it does: " + scene.does)
        lines.append("- What to show: " + scene.show)
        lines.append("")
    if data.extra:
        lines.append("And %d more finished builds this week." % data.extra)
    lines.append(CLOSING)
    return "\n".join(lines).rstrip() + "\n"


def learned_note(data: Week) -> str:
    """Write the note about what Office learned this week."""
    lines = ["# What Office learned this week", ""]
    for kind, head in ((PROMPT, PROMPT_HEAD), (ERROR, ERROR_HEAD), (FIXED, FIXED_HEAD)):
        rows = [item.line for item in data.learned if item.kind == kind]
        lines.append("## " + head)
        lines.extend("- " + row for row in rows)
        if not rows:
            lines.append("- " + NOTHING_NEW)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_script(data: Week, path: Any) -> str:
    """Save the demo script to a path and return the text."""
    text = script(data)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return text


def write_learned_note(data: Week, path: Any) -> str:
    """Save the learned note to a path and return the text."""
    text = learned_note(data)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return text
