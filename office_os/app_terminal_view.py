"""Terminal view for a job, hiding secrets and cutting long lines."""
import re
from typing import List, Dict, Any

# Pattern 1: prefix secrets (nvapi-, ghp_, github_pat_, hf_, sk-) followed by 16+ allowed chars
PREFIX_SECRET_RE = re.compile(r'(nvapi-|ghp_|github_pat_|hf_|sk-)[0-9a-zA-Z_-]{16,}')
# Pattern 2: name ending with TOKEN, KEY, SECRET, PASSWORD then = or : then non-space value
NAME_SECRET_RE = re.compile(r'(\b\w*(?:TOKEN|KEY|SECRET|PASSWORD)\b)([=:])(\S+)')

def _hide(text: str) -> str:
    """Replace secrets in text with [hidden]."""
    # Replace prefix secrets entirely with [hidden]
    text = PREFIX_SECRET_RE.sub('[hidden]', text)
    # Replace value after name= or name: with [hidden], keeping name and separator
    text = NAME_SECRET_RE.sub(r'\1\2[hidden]', text)
    return text

def _clean(text: str) -> str:
    """Hide secrets and truncate to 400 characters."""
    text = _hide(text)
    return text[:400]

def view(job: Dict[str, Any], log: List[Dict[str, Any]], seen: float, boot: float, limit: int = 200) -> Dict[str, Any]:
    """Return a summary of a job and its recent activity lines."""
    # Extract job fields with defaults
    job_id = job.get("id", 0)
    job_name = job.get("worker", "")
    job_title = job.get("title", "")
    job_status = job.get("status", "not_running")
    job_started_at = job.get("started_at", 0)

    # Determine state
    if job_status == "running":
        if job_started_at < boot:
            state = "restarted"
        else:
            state = "running"
    else:
        state = job_status

    # Filter rows for this job
    job_rows = [row for row in log if row.get("job") == job_id] if log else []
    # Sort by timestamp ascending (oldest first)
    job_rows.sort(key=lambda r: r.get("ts", 0))

    # Count missed rows (newer than seen)
    missed = sum(1 for row in job_rows if row.get("ts", 0) > seen)

    # Determine cut and take newest `limit` rows
    total_rows = len(job_rows)
    if limit <= 0:
        taken = []
        cut = total_rows > 0
    else:
        taken = job_rows[-limit:] if total_rows > limit else job_rows
        cut = total_rows > limit

    # Build lines: oldest first, each with at and cleaned text
    lines = []
    for row in taken:
        text = row.get("note", "")
        if text:
            text = _clean(text)
        lines.append({
            "at": row.get("ts", 0),
            "text": text
        })

    return {
        "id": job_id,
        "name": job_name,
        "title": job_title,
        "state": state,
        "lines": lines,
        "missed": missed,
        "cut": cut
    }
