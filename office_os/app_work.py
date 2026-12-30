from __future__ import annotations


def _extract_why(error: str) -> str:
    """Return last error line without exception-class prefix, truncated to 140 chars."""
    if not error:
        return ""
    lines = [line.strip() for line in error.splitlines() if line.strip()]
    if not lines:
        return ""
    last = lines[-1]
    if ": " in last:
        prefix, _, rest = last.partition(": ")
        if prefix.isidentifier():
            last = rest
    return last[:140]


def _latest_note(log: list[dict], job_id: int) -> str:
    """Return the newest log note for a job, or empty string."""
    notes = [entry for entry in log if entry.get("job") == job_id]
    if not notes:
        return ""
    latest = max(notes, key=lambda e: e.get("ts", 0))
    return latest.get("note", "")


def _is_recent(ts: float, now: float) -> bool:
    """True if timestamp is within the last 24 hours."""
    return now - ts <= 86_400


def snapshot(
    jobs: list[dict],
    log: list[dict],
    workers: list[str],
    now: float,
    frozen: bool = False,
) -> dict:
    """Build the Work screen snapshot from jobs, log, and worker list."""
    # Worker status
    running_by_worker = {
        job["worker"]: job
        for job in jobs
        if job.get("status") == "running" and job.get("worker")
    }

    workers_out = []
    at_work = 0
    for name in workers:
        job = running_by_worker.get(name)
        if job and not frozen:
            job_id = job["id"]
            started = job.get("started_at", now)
            workers_out.append({
                "name": name,
                "busy": True,
                "job": job_id,
                "title": job.get("title", ""),
                "step": _latest_note(log, job_id),
                "seconds": int(now - started),
            })
            at_work += 1
        else:
            workers_out.append({
                "name": name,
                "busy": False,
                "job": None,
                "title": "",
                "step": "",
                "seconds": 0,
            })

    # Job groups
    working, waiting, failed, finished = [], [], [], []
    for job in jobs:
        status = job.get("status")
        base = {
            "id": job["id"],
            "title": job.get("title", ""),
            "worker": job.get("worker", ""),
            "why": _extract_why(job.get("error", "")),
        }
        if status == "running":
            base["when"] = job.get("started_at", 0)
            working.append(base)
        elif status == "queued":
            base["when"] = 0
            waiting.append(base)
        elif status == "failed":
            ft = job.get("finished_at", 0)
            if _is_recent(ft, now):
                base["when"] = ft
                failed.append(base)
        elif status == "done":
            ft = job.get("finished_at", 0)
            if _is_recent(ft, now):
                base["when"] = ft
                finished.append(base)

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
