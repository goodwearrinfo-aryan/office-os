"""Office agency job control helpers.

A job is ready when all jobs named in its ``after`` list are done.
Paused jobs are stored as ``<job_id>.pause`` files in the private state folder.
"""

import os
from typing import List, Dict, Any


def _state_path(settings) -> str:
    """Return the directory used for pause files.

    The folder is created if it does not exist.
    """
    state_dir = getattr(settings, "state_dir", None)
    if state_dir is None:
        raise RuntimeError("Settings must expose a 'state_dir' attribute")
    return state_dir


def ready(job: Dict[str, Any], jobs: List[Dict[str, Any]]) -> bool:
    """Return ``True`` if all dependencies of *job* are done.

    ``job`` may contain an ``after`` key with a list of job ids that must be
    completed before this job can start.  If the key is missing, empty,
    ``None`` or contains only falsy values the job is ready.
    """
    deps = job.get("after", [])
    # treat None, empty list, or any falsy iterable as no dependencies
    if not deps:
        return True
    for dep in deps:
        found = any(d["id"] == dep and d["done"] for d in jobs)
        if not found:
            return False
    return True


def pause(settings, job_id: str, why: str) -> None:
    """Create a pause file for *job_id*.

    The file contains *why* and is stored in the private state folder.
    Overwrites any existing file.
    """
    state_dir = _state_path(settings)
    os.makedirs(state_dir, exist_ok=True)
    pause_file = os.path.join(state_dir, f"{job_id}.pause")
    with open(pause_file, "w", encoding="utf-8") as f:
        f.write(why)


def resume(settings, job_id: str) -> None:
    """Remove the pause file for *job_id* if it exists.

    If the file does not exist the call is a no‑op.
    """
    state_dir = _state_path(settings)
    pause_file = os.path.join(state_dir, f"{job_id}.pause")
    try:
        os.remove(pause_file)
    except FileNotFoundError:
        pass


def claimable(jobs: List[Dict[str, Any]], settings) -> List[str]:
    """Return a list of job ids that can be claimed.

    A job is claimable when it is not done and not paused.
    Done jobs are excluded regardless of pause state.
    Paused jobs are excluded even if they are not done.
    """
    state_dir = _state_path(settings)
    os.makedirs(state_dir, exist_ok=True)  # ensure the directory exists
    paused_ids = {
        p.split(".pause")[0]
        for p in os.listdir(state_dir)
        if p.endswith(".pause")
    }
    return [
        job["id"]
        for job in jobs
        if not job.get("done", False) and job["id"] not in paused_ids
    ]
