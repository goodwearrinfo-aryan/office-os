"""Agent tree for Mission Control."""
from __future__ import annotations

import re
from typing import Any


KEY_PATTERNS = (
    "nvapi-",
    "ghp_",
    "github_pat_",
    "hf_",
    "sk-",
)


def _hide_keys(text: str) -> str:
    """Replace key-like substrings with [hidden]."""
    for pat in KEY_PATTERNS:
        text = re.sub(re.escape(pat) + r"\S*", "[hidden]", text)
    return text


def _strip_worker_prefix(note: str, worker: str) -> str:
    """Remove 'Worker: ' prefix from note if present."""
    prefix = f"{worker}: "
    if note.startswith(prefix):
        return note[len(prefix):]
    return note


def _truncate(text: str, limit: int = 160) -> str:
    """Cut text to limit characters."""
    return text[:limit]


def _extract_doing(note: str) -> str:
    """Extract one or two words describing current activity."""
    note_lower = note.lower()
    if "planning" in note_lower:
        return "Planning"
    if "writing" in note_lower:
        return "Writing"
    if "running test" in note_lower:
        return "Running tests"
    if "fresh tries side by side" in note_lower or "trying again" in note_lower or "failed" in note_lower:
        return "Trying again"
    return "Working"


def _parse_tries(note: str) -> int | None:
    """Extract N from 'N fresh tries side by side'."""
    m = re.search(r"(\d+)\s+fresh tries side by side", note, re.IGNORECASE)
    if m:
        return min(int(m.group(1)), 6)
    return None


def _get_worker_logs(log: list[dict], worker: str) -> list[dict]:
    """Return log entries for worker, newest first."""
    return [entry for entry in log if entry.get("worker") == worker]


def _get_running_job(jobs: list[dict], worker: str) -> dict | None:
    """Return the running job for worker, or None."""
    for job in jobs:
        if job.get("status") == "running" and job.get("worker") == worker:
            return job
    return None


def _compute_agent_node(
    worker: str,
    kind: str,
    parent: str,
    company: dict,
    jobs: list[dict],
    log: list[dict],
    needs: list[str],
    now: float,
    silent_after: float,
) -> dict:
    """Build a single agent node."""
    worker_logs = _get_worker_logs(log, worker)
    last_seen = worker_logs[0]["ts"] if worker_logs else 0.0
    running_job = _get_running_job(jobs, worker)

    if worker in needs:
        state = "needs_you"
    elif running_job:
        state = "working"
    elif last_seen >= now - silent_after:
        state = "idle"
    else:
        state = "gone"

    node = {
        "id": f"agent:{worker}",
        "name": worker,
        "kind": kind,
        "parent": parent,
        "state": state,
        "doing": "",
        "job": None,
        "title": "",
        "seconds": 0,
        "last_seen": last_seen,
        "lines": [],
    }

    if state == "working" and running_job:
        node["job"] = running_job["id"]
        node["title"] = running_job.get("title", "")
        node["seconds"] = int(now - running_job.get("started_at", now))
        if worker_logs:
            newest_note = worker_logs[0]["note"]
            node["doing"] = _extract_doing(newest_note)
            # lines: last 4 notes, oldest first
            notes = [_strip_worker_prefix(entry["note"], worker) for entry in worker_logs[:4]]
            notes.reverse()  # oldest first
            node["lines"] = [_truncate(_hide_keys(n)) for n in notes]

    return node


def _build_try_children(worker: str, job_id: int, note: str, parent_id: str) -> list[dict]:
    """Build try child nodes from note."""
    n = _parse_tries(note)
    if not n:
        return []
    children = []
    for i in range(1, n + 1):
        children.append({
            "id": f"try:{job_id}:{i}",
            "name": f"Try {i}",
            "kind": "try",
            "parent": parent_id,
            "state": "working",
            "doing": "Trying again",
            "job": job_id,
            "title": "",
            "seconds": 0,
            "last_seen": 0.0,
            "lines": [],
        })
    return children


def _build_mac_node(reports: dict | None, now: float, silent_after: float) -> dict:
    """Build the mac node."""
    if not reports:
        return {
            "id": "mac",
            "name": "On your Mac",
            "kind": "mac",
            "parent": "owner",
            "state": "not_connected",
            "doing": "",
            "job": None,
            "title": "",
            "seconds": 0,
            "last_seen": 0.0,
            "lines": [],
        }

    report_at = reports.get("at", 0)
    if report_at < now - silent_after:
        state = "gone"
    else:
        state = "idle"

    return {
        "id": "mac",
        "name": "On your Mac",
        "kind": "mac",
        "parent": "owner",
        "state": state,
        "doing": "",
        "job": None,
        "title": "",
        "seconds": 0,
        "last_seen": report_at,
        "lines": [],
    }


def _build_mac_agents(reports: dict | None, mac_id: str) -> list[dict]:
    """Build mac agent children from reports."""
    if not reports:
        return []
    agents = reports.get("agents", [])
    children = []
    for agent in agents:
        name = agent.get("name", "")
        if not name:
            continue
        children.append({
            "id": f"agent:mac:{name}",
            "name": name,
            "kind": "mac_agent",
            "parent": mac_id,
            "state": "idle",
            "doing": agent.get("doing", ""),
            "job": None,
            "title": "",
            "seconds": 0,
            "last_seen": agent.get("last_seen", 0.0),
            "lines": [],
        })
    return children


class Tree:
    """Build the agent tree for Mission Control."""

    def __init__(
        self,
        company: dict | None,
        jobs: list[dict],
        log: list[dict],
        needs: list[str],
        reports: dict | None,
        now: float,
        silent_after: float,
    ) -> None:
        self.company = company or {}
        self.jobs = jobs or []
        self.log = log or []
        self.needs = needs or []
        self.reports = reports
        self.now = now
        self.silent_after = silent_after

    def nodes(self) -> list[dict]:
        """Return flat list of nodes, parents before children."""
        result: list[dict] = []

        # Owner
        result.append({
            "id": "owner",
            "name": "You",
            "kind": "owner",
            "parent": None,
            "state": "idle",
            "doing": "",
            "job": None,
            "title": "",
            "seconds": 0,
            "last_seen": self.now,
            "lines": [],
        })

        # Dost (chief of staff)
        chief = self.company.get("chief_of_staff", "Dost")
        result.append({
            "id": "dost",
            "name": chief,
            "kind": "chief",
            "parent": "owner",
            "state": "idle",
            "doing": "",
            "job": None,
            "title": "",
            "seconds": 0,
            "last_seen": self.now,
            "lines": [],
        })

        # Teams and their workers
        teams = self.company.get("teams", [])
        known_workers = set()
        for team in teams:
            team_name = team.get("team", "")
            if not team_name:
                continue
            team_id = f"team:{team_name}"
            result.append({
                "id": team_id,
                "name": team_name,
                "kind": "team",
                "parent": "dost",
                "state": "idle",
                "doing": "",
                "job": None,
                "title": "",
                "seconds": 0,
                "last_seen": self.now,
                "lines": [],
            })

            head = team.get("head", "")
            workers = team.get("workers", [])
            for worker in workers:
                if not worker:
                    continue
                known_workers.add(worker)
                kind = "lead" if worker == head else "worker"
                node = _compute_agent_node(
                    worker, kind, team_id, self.company, self.jobs, self.log,
                    self.needs, self.now, self.silent_after
                )
                result.append(node)
                # Try children for working agents
                if node["state"] == "working":
                    worker_logs = _get_worker_logs(self.log, worker)
                    if worker_logs:
                        newest_note = worker_logs[0]["note"]
                        try_children = _build_try_children(worker, node["job"], newest_note, node["id"])
                        result.extend(try_children)

        # Helpers from log (workers not in any team)
        log_workers = {entry.get("worker") for entry in self.log if entry.get("worker")}
        for worker in log_workers:
            if worker and worker not in known_workers:
                node = _compute_agent_node(
                    worker, "helper", "dost", self.company, self.jobs, self.log,
                    self.needs, self.now, self.silent_after
                )
                result.append(node)
                if node["state"] == "working":
                    worker_logs = _get_worker_logs(self.log, worker)
                    if worker_logs:
                        newest_note = worker_logs[0]["note"]
                        try_children = _build_try_children(worker, node["job"], newest_note, node["id"])
                        result.extend(try_children)

        # Mac
        mac_node = _build_mac_node(self.reports, self.now, self.silent_after)
        result.append(mac_node)
        mac_agents = _build_mac_agents(self.reports, mac_node["id"])
        result.extend(mac_agents)

        return result


def nodes(
    company: dict | None,
    jobs: list[dict],
    log: list[dict],
    needs: list[str],
    reports: dict | None,
    now: float,
    silent_after: float,
) -> list[dict]:
    """Build the agent tree."""
    tree = Tree(company, jobs, log, needs, reports, now, silent_after)
    return tree.nodes()
