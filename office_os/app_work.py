from __future__ import annotations

from typing import Any


def _extract_why(error: str) -> str:
    """Return last error line without exception-class prefix, max 140 chars."""
    if not error:
        return ""
    lines = error.strip().splitlines()
    last = lines[-1].strip()
    if ": " in last:
        prefix, rest = last.split(": ", 1)
        if prefix.endswith("Error"):
            last = rest
    return last[:140]


def _latest_note(log: list[dict[str, Any]], job_id: int) -> str:
    """Return newest log note for job_id, or empty string."""
    notes = [row["note"] for row in log if row.get("job") == job_id]
    if not notes:
        return ""
    # log rows have 'ts'; newest = max ts
    latest = max((row for row in log if row.get("job") == job_id), key=lambda r: r.get("ts", 0))
    return latest.get("note", "")


def _job_dict(job: dict[str, Any], now: float) -> dict[str, Any]:
    """Build output job dict with id, title, worker, why, when."""
    status = job.get("status", "")
    why = _extract_why(job.get("error", ""))
    if status == "running":
        when = job.get("started_at", 0)
    elif status in ("failed", "done"):
        when = job.get("finished_at", 0)
    else:
        when = 0
    return {
        "id": job["id"],
        "title": job.get("title", ""),
        "worker": job.get("worker", ""),
        "why": why,
        "when": when,
    }


def snapshot(
    jobs: list[dict[str, Any]],
    log: list[dict[str, Any]],
    workers: list[str],
    now: float,
    frozen: bool = False,
) -> dict[str, Any]:
    """Return Work screen snapshot: workers, at_work, frozen, jobs grouped by status."""
    # Index running jobs by worker
    running_by_worker: dict[str, dict[str, Any]] = {}
    for job in jobs:
        if job.get("status") == "running" and job.get("worker"):
            running_by_worker[job["worker"]] = job

    # Build workers list
    workers_out = []
    at_work = 0
    for name in workers:
        job = running_by_worker.get(name)
        if job and not frozen:
            busy = True
            job_id = job["id"]
            title = job.get("title", "")
            step = _latest_note(log, job_id)
            seconds = int(now - job.get("started_at", now))
            at_work += 1
        else:
            busy = False
            job_id = None
            title = ""
            step = ""
            seconds = 0
        workers_out.append({
            "name": name,
            "busy": busy,
            "job": job_id,
            "title": title,
            "step": step,
            "seconds": seconds,
        })

    # Group jobs
    working, waiting, failed, finished = [], [], [], []
    cutoff = now - 86_400  # 24 hours
    for job in jobs:
        status = job.get("status", "")
        jd = _job_dict(job, now)
        if status == "running":
            working.append(jd)
        elif status == "queued":
            waiting.append(jd)
        elif status == "failed":
            if job.get("finished_at", 0) >= cutoff:
                failed.append(jd)
        elif status == "done":
            if job.get("finished_at", 0) >= cutoff:
                finished.append(jd)

    return {
        "workers": workers_out,
        "at_work": at_work,
        "frozen": frozen,
        "jobs": {
            "working": working,
            "waiting": waiting,
            "failed": failed,
            "finished": finished,
        },
    }
