"""What the owner tells the workers while they work, and where they look for it.

- Freeze one team or one worker: they take no new job. A job that is already running finishes.
- A note on a job: the worker reads it before the next file it writes.
- A lesson: every later build reads the newest few.
- Start next, Try again, Stop: one job's place in the queue.

None of these is a yes to anything that waits for approval, and only the owner's own press in the
Office app makes one (space_app checks that). The one Freeze for all of Office is autonomy.py's.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from .. import app_notes, app_pause
from . import company
from .store import agency_root

STOPPED = "You stopped this job. Its work so far is kept."
MOST_LESSONS = 5


class Stopped(RuntimeError):
    """The owner pressed Stop on this job."""


class SteerError(ValueError):
    """A plain sentence for the owner."""


def _pauses(settings: Any) -> Path:
    return Path(agency_root(settings)) / "paused.json"


def _notes(settings: Any) -> Path:
    return Path(agency_root(settings)) / "notes.json"


def _store(settings: Any) -> Any:
    from . import orchestra
    return orchestra._jobs(settings)


# --- freeze one team or one worker ---
def paused(settings: Any) -> List[str]:
    """Who is frozen now, such as ['team:Quality', 'worker:Nemotron #1']."""
    return app_pause.paused(_pauses(settings))


def set_paused(settings: Any, who: str, on: bool) -> None:
    """Freeze or unfreeze `who`, which is team:NAME or worker:NAME."""
    if who.startswith("team:") and who[5:] not in company.NAMES:
        raise SteerError("Office has no team with that name.")
    try:
        (app_pause.pause if on else app_pause.resume)(_pauses(settings), who, "owner")
    except ValueError as exc:
        raise SteerError("Only a team or a worker can be frozen here.") from exc


def may_take(settings: Any, worker: str) -> Callable[[Dict[str, Any]], bool]:
    """Whether `worker` may start a given job now."""
    path = _pauses(settings)
    if not path.exists():
        return lambda job: True
    return lambda job: app_pause.may_work(path, worker, company.team_of(job))


# --- words for a worker ---
def tell(settings: Any, job: int, text: str, lesson: bool = False) -> None:
    """Keep a note for one job, or a lesson for every later one."""
    try:
        (app_notes.lesson if lesson else app_notes.tell)(_notes(settings), int(job), text, "owner", time.time())
    except ValueError as exc:
        raise SteerError("Write up to 1,000 characters, with no key or password in them.") from exc


def notes_part(settings: Any, job: int) -> str:
    """What the owner wrote about this job, for the worker's next question to its model."""
    path = _notes(settings)
    got = app_notes.notes(path, job) if path.exists() else []
    if not got:
        return ""
    app_notes.mark_read(path, job, time.time())
    return ("\n\nThe owner wrote this about the job. Follow it where it fits the goal and the tests:\n"
            + "\n".join("- " + " ".join(n["text"].split()) for n in got[-5:]))


def lessons_part(settings: Any) -> str:
    """The owner's newest lessons, for every build."""
    path = _notes(settings)
    got = app_notes.lessons(path)[-MOST_LESSONS:] if path.exists() else []
    return ("Lessons from the owner:\n" + "\n".join("- " + " ".join(n["text"].split()) for n in got) + "\n\n") if got else ""


# --- one job's place ---
def _job(settings: Any, job: Any) -> Dict[str, Any]:
    found = next((j for j in _store(settings).all() if str(j["id"]) == str(job)), None)
    if found is None:
        raise SteerError("That job isn't on the list any more.")
    return found


def _log(settings: Any, job: Dict[str, Any], status: str, note: str) -> None:
    from . import orchestra
    orchestra.log(settings, job, status, note)


def start_next(settings: Any, job: Any) -> None:
    """Put a waiting job in front of all the others."""
    j = _job(settings, job)
    if j["status"] != "queued":
        raise SteerError("Only a waiting job can go next.")
    _store(settings).update(j["id"], lambda x: dict(x, next=True, not_before=0))
    _log(settings, j, "queued", "the owner put this job next")


def again(settings: Any, job: Any) -> None:
    """Send a failed job back to the queue, with its kept files, in front of the others."""
    from . import builder
    j, store = _job(settings, job), _store(settings)
    if j["status"] != "failed":
        raise SteerError("Only a failed job can be tried again.")
    if builder._has_twin(store, j):
        raise SteerError("The same job is on the list already, so it isn't started twice.")
    store.update(j["id"], lambda x: dict(x, status="queued", worker="", error="", tries=0, stop=False, next=True,
                                         not_before=0, finished_at=None))
    _log(settings, j, "queued", "the owner asked for another try")


def stop(settings: Any, job: Any) -> None:
    """Ask a running build to stop. It does so at its next step, a few minutes at most."""
    j = _job(settings, job)
    if j["status"] != "running" or j.get("kind") != "build":
        raise SteerError("Only a build that is running can be stopped.")
    _store(settings).update(j["id"], lambda x: dict(x, stop=True))
    _log(settings, j, "running", "the owner pressed Stop; it stops at its next step")


def check(settings: Any, job: Any) -> None:
    """A build calls this between steps. Raises Stopped once the owner has pressed Stop."""
    if next((j.get("stop") for j in _store(settings).all() if j["id"] == job), False):
        raise Stopped(STOPPED)
