from __future__ import annotations

import json
import os
import re
from typing import Any


JOB_FIELDS = {
    "id",
    "kind",
    "title",
    "status",
    "tries",
    "model",
    "worker",
    "created_at",
    "finished_at",
    "pr",
}

SKILL_FIELDS = {
    "id",
    "kind",
    "title",
    "steps",
    "uses",
    "wins",
    "on",
}


def snapshot(jobs: list[dict[str, Any]], skills: list[dict[str, Any]], now: str) -> dict[str, Any]:
    """Return a snapshot with only allow-listed fields, scrubbed."""
    clean_jobs = []
    for job in jobs:
        clean = {k: v for k, v in job.items() if k in JOB_FIELDS}
        clean_jobs.append(_scrub_dict(clean))

    clean_skills = []
    for skill in skills:
        clean = {k: v for k, v in skill.items() if k in SKILL_FIELDS}
        clean_skills.append(_scrub_dict(clean))

    return {"jobs": clean_jobs, "skills": clean_skills, "at": now}


def _scrub_dict(d: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in d.items():
        if isinstance(v, str):
            out[k] = scrub(v)
        elif isinstance(v, dict):
            out[k] = _scrub_dict(v)
        elif isinstance(v, list):
            out[k] = [_scrub_dict(i) if isinstance(i, dict) else scrub(i) if isinstance(i, str) else i for i in v]
        else:
            out[k] = v
    return out


def scrub(text: str) -> str:
    """Replace sensitive patterns with [hidden]."""
    # API keys and tokens
    text = re.sub(r"\bnvapi-[\w-]+\b", "[hidden]", text)
    text = re.sub(r"\bghp_[\w-]+\b", "[hidden]", text)
    text = re.sub(r"\bgithub_pat_[\w-]+\b", "[hidden]", text)
    text = re.sub(r"\bsk-[\w-]+\b", "[hidden]", text)
    text = re.sub(r"\bhf_[\w-]+\b", "[hidden]", text)

    # 10-char PAN: 5 letters, 4 digits, 1 letter
    text = re.sub(r"\b[A-Z]{5}\d{4}[A-Z]\b", "[hidden]", text)

    # 15-char GSTIN
    text = re.sub(r"\b\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d\b", "[hidden]", text)

    # Email addresses
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.\w+\b", "[hidden]", text)

    # Indian phone numbers: +91 followed by 10 digits, or 10 digits starting with 6-9
    text = re.sub(r"\+91[\s-]?\d{10}\b", "[hidden]", text)
    text = re.sub(r"\b[6-9]\d{9}\b", "[hidden]", text)

    # Amounts with ₹ or Rs
    text = re.sub(r"₹\s*\d+(?:,\d{3})*(?:\.\d+)?", "[hidden]", text)
    text = re.sub(r"Rs\.?\s*\d+(?:,\d{3})*(?:\.\d+)?", "[hidden]", text)

    # 9-18 digit account-like numbers
    text = re.sub(r"\b\d{9,18}\b", "[hidden]", text)

    return text


def to_files(snap: dict[str, Any]) -> dict[str, str]:
    """Convert snapshot to file paths with JSON content."""
    return {
        "backup/jobs.json": json.dumps(snap["jobs"], ensure_ascii=False, indent=2),
        "backup/skills.json": json.dumps(snap["skills"], ensure_ascii=False, indent=2),
    }


def enabled(env: dict[str, str] | None = None) -> bool:
    """True only when OFFICE_BACKUP_BRANCH is set."""
    if env is None:
        env = os.environ
    return bool(env.get("OFFICE_BACKUP_BRANCH"))


class PushError(RuntimeError):
    pass


def push(files: dict[str, str], branch: str, call: callable) -> str:
    """
    Write files as one commit on branch via GitHub git-data API.
    Refuses to run when branch is default ('main') or empty.
    Returns the commit SHA.
    """
    if not branch or branch == "main":
        raise PushError("refusing to push to default or empty branch")

    # Get the current ref
    ref_path = f"refs/heads/{branch}"
    ref_resp = call("GET", f"/git/ref/heads/{branch}", None)
    base_sha = None
    if ref_resp.get("object", {}).get("sha"):
        base_sha = ref_resp["object"]["sha"]

    # Create blobs for each file
    blob_shas = {}
    for path, content in files.items():
        blob_resp = call("POST", "/git/blobs", {"content": content, "encoding": "utf-8"})
        blob_shas[path] = blob_resp["sha"]

    # Create tree
    tree_items = [{"path": path, "mode": "100644", "type": "blob", "sha": sha} for path, sha in blob_shas.items()]
    tree_body = {"tree": tree_items}
    if base_sha:
        tree_body["base_tree"] = call("GET", f"/git/trees/{base_sha}", None)["sha"]
    tree_resp = call("POST", "/git/trees", tree_body)
    tree_sha = tree_resp["sha"]

    # Create commit
    commit_body = {
        "message": "chore: nightly backup",
        "tree": tree_sha,
    }
    if base_sha:
        commit_body["parents"] = [base_sha]
    commit_resp = call("POST", "/git/commits", commit_body)
    commit_sha = commit_resp["sha"]

    # Update or create ref
    if base_sha:
        call("PATCH", f"/git/refs/heads/{branch}", {"sha": commit_sha, "force": False})
    else:
        call("POST", "/git/refs", {"ref": ref_path, "sha": commit_sha})

    return commit_sha
