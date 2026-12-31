from __future__ import annotations
import csv
from io import StringIO
from typing import Any


def listing(jobs: list[dict[str, Any]], docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return finished work newest first as dicts with ref, type, title, by, at, link."""
    rows: list[dict[str, Any]] = []

    for job in jobs:
        if job.get("status") != "done":
            continue
        job_id = job["id"]
        kind = job.get("kind", "")
        ref = f"job:{job_id}"
        type_ = "Code" if kind == "build" else "Note"
        title = job.get("title", "")
        by = job.get("worker", "")
        at = job.get("finished_at", 0.0)
        pr = job.get("pr", {})
        url = pr.get("url", "") if isinstance(pr, dict) else ""
        link = url if url.startswith("https://github.com/") else ""
        rows.append({"ref": ref, "type": type_, "title": title, "by": by, "at": at, "link": link})

    for doc in docs:
        name = doc.get("name", "")
        ref = f"doc:{name}"
        type_ = "Table" if name.endswith(".csv") else "Page"
        title = doc.get("title", "")
        by = "Dost"
        at = doc.get("created_at", 0.0)
        link = ""
        rows.append({"ref": ref, "type": type_, "title": title, "by": by, "at": at, "link": link})

    rows.sort(key=lambda r: r["at"], reverse=True)
    return rows


def detail(ref: str, jobs: list[dict[str, Any]], docs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return the row for ref plus head, rows, text; None if not found."""
    row = _find_row(ref, jobs, docs)
    if row is None:
        return None

    if ref.startswith("doc:") and ref[4:].endswith(".csv"):
        doc = _find_doc(ref, docs)
        if doc is None:
            return None
        head, rows = _parse_csv(doc.get("text", ""))
        return {**row, "head": head, "rows": rows, "text": ""}

    if ref.startswith("job:"):
        job = _find_job(ref, jobs)
        if job is None:
            return None
        return {**row, "head": [], "rows": [], "text": job.get("output", "")}

    doc = _find_doc(ref, docs)
    if doc is None:
        return None
    return {**row, "head": [], "rows": [], "text": doc.get("text", "")}


def _find_row(ref: str, jobs: list[dict[str, Any]], docs: list[dict[str, Any]]) -> dict[str, Any] | None:
    if ref.startswith("job:"):
        job = _find_job(ref, jobs)
        if job is None:
            return None
        return _job_to_row(job)
    if ref.startswith("doc:"):
        doc = _find_doc(ref, docs)
        if doc is None:
            return None
        return _doc_to_row(doc)
    return None


def _find_job(ref: str, jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
    job_id = ref[4:]
    for job in jobs:
        if str(job.get("id")) == job_id and job.get("status") == "done":
            return job
    return None


def _find_doc(ref: str, docs: list[dict[str, Any]]) -> dict[str, Any] | None:
    name = ref[4:]
    for doc in docs:
        if doc.get("name") == name:
            return doc
    return None


def _job_to_row(job: dict[str, Any]) -> dict[str, Any]:
    job_id = job["id"]
    kind = job.get("kind", "")
    ref = f"job:{job_id}"
    type_ = "Code" if kind == "build" else "Note"
    title = job.get("title", "")
    by = job.get("worker", "")
    at = job.get("finished_at", 0.0)
    pr = job.get("pr", {})
    url = pr.get("url", "") if isinstance(pr, dict) else ""
    link = url if url.startswith("https://github.com/") else ""
    return {"ref": ref, "type": type_, "title": title, "by": by, "at": at, "link": link}


def _doc_to_row(doc: dict[str, Any]) -> dict[str, Any]:
    name = doc.get("name", "")
    ref = f"doc:{name}"
    type_ = "Table" if name.endswith(".csv") else "Page"
    title = doc.get("title", "")
    by = "Dost"
    at = doc.get("created_at", 0.0)
    link = ""
    return {"ref": ref, "type": type_, "title": title, "by": by, "at": at, "link": link}


def _parse_csv(text: str) -> tuple[list[str], list[list[str]]]:
    if not text:
        return [], []
    f = StringIO(text)
    reader = csv.reader(f)
    rows = list(reader)
    if not rows:
        return [], []
    return rows[0], rows[1:]
