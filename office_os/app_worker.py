"""Worker detail view for Office."""
import re
from typing import Any, Optional


def detail(name: str, job: Optional[dict], log: list, now: float) -> dict:
    """Process worker job record and activity rows."""
    if job is None:
        return {
            "name": name,
            "busy": False,
            "job": None,
            "title": "",
            "seconds": 0,
            "log": [],
            "tests": None,
            "pr": None,
        }

    job_id = job.get("id")
    title = str(job.get("title", ""))
    started_at = job.get("started_at", now)
    try:
        seconds = int(now - float(started_at))
    except (TypeError, ValueError):
        seconds = 0
    if seconds < 0:
        seconds = 0

    # Filter log for this job, keep oldest first, max 40
    job_rows = []
    for row in log:
        if not isinstance(row, dict):
            continue
        if row.get("job") == job_id:
            job_rows.append(row)
    job_rows.reverse()  # oldest first
    job_rows = job_rows[-40:]

    formatted_log = []
    for row in job_rows:
        ts = row.get("ts", now)
        try:
            seconds_ago = int(now - float(ts))
        except (TypeError, ValueError):
            seconds_ago = 0
        if seconds_ago < 0:
            seconds_ago = 0
        text = str(row.get("note", ""))[:200]
        formatted_log.append({"seconds_ago": seconds_ago, "text": text})

    # Extract tests from newest row with N passed/failed
    tests = None
    for row in log:  # newest first
        if not isinstance(row, dict):
            continue
        note = str(row.get("note", ""))
        passed_match = re.search(r'(\d+)\s+passed', note)
        failed_match = re.search(r'(\d+)\s+failed', note)
        if passed_match or failed_match:
            passed = int(passed_match.group(1)) if passed_match else 0
            failed = int(failed_match.group(1)) if failed_match else 0
            tests = {"passed": passed, "failed": failed}
            break

    # Extract PR: only number and url, only github.com
    pr = None
    pr_data = job.get("pr")
    if isinstance(pr_data, dict):
        number = pr_data.get("number")
        url = pr_data.get("url")
        if isinstance(number, int) and isinstance(url, str) and url.startswith("https://github.com/"):
            pr = {"number": number, "url": url}

    return {
        "name": name,
        "busy": True,
        "job": job_id,
        "title": title,
        "seconds": seconds,
        "log": formatted_log,
        "tests": tests,
        "pr": pr,
    }
