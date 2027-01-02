from __future__ import annotations

import json
import os
import pytest

from office_os.agency.backup import (
    JOB_FIELDS,
    SKILL_FIELDS,
    snapshot,
    _scrub_dict,
    scrub,
    to_files,
    enabled,
    PushError,
    push,
)


def test_allow_list() -> None:
    jobs = [
        {
            "id": "1",
            "kind": "task",
            "title": "Test",
            "status": "done",
            "tries": 1,
            "model": "gpt",
            "worker": "alice",
            "created_at": "2024-01-01T00:00:00Z",
            "finished_at": "2024-01-01T01:00:00Z",
            "pr": 42,
            "inputs": {"secret": "key"},
            "outputs": {"result": "data"},
            "errors": ["oops"],
        }
    ]
    skills = [
        {
            "id": "s1",
            "kind": "skill",
            "title": "Demo",
            "steps": ["step1"],
            "uses": 5,
            "wins": 3,
            "on": True,
            "private_note": "hidden",
        }
    ]
    snap = snapshot(jobs, skills, "2024-01-01T00:00:00Z")
    assert set(snap["jobs"][0].keys()) == JOB_FIELDS
    assert set(snap["skills"][0].keys()) == SKILL_FIELDS
    assert "inputs" not in snap["jobs"][0]
    assert "private_note" not in snap["skills"][0]


def test_scrub_all() -> None:
    # GSTIN: 15 chars, e.g., 29ABCDE1234F1Z5
    assert scrub("GSTIN 29ABCDE1234F1Z5") == "GSTIN [hidden]"
    # PAN: 10 chars, e.g., ABCDE1234F
    assert scrub("PAN ABCDE1234F") == "PAN [hidden]"
    # Email
    assert scrub("Contact user@example.com") == "Contact [hidden]"
    # Indian phone +91
    assert scrub("Call +91 9876543210") == "Call [hidden]"
    # Indian phone 10 digits starting 6-9
    assert scrub("Call 9876543210") == "Call [hidden]"
    # Amount with ₹
    assert scrub("Price ₹ 1,234.56") == "Price [hidden]"
    # Amount with Rs
    assert scrub("Price Rs. 1,234.56") == "Price [hidden]"
    # Account number 9-18 digits
    assert scrub("Acc 123456789") == "Acc [hidden]"
    assert scrub("Acc 123456789012345678") == "Acc [hidden]"
    # API keys
    assert scrub("Key nvapi-abc123") == "Key [hidden]"
    assert scrub("Key ghp_abc123") == "Key [hidden]"
    assert scrub("Key github_pat_abc123") == "Key [hidden]"
    assert scrub("Key sk-abc123") == "Key [hidden]"
    assert scrub("Key hf_abc123") == "Key [hidden]"


def test_branch_guard() -> None:
    def fake_call(method: str, path: str, body: dict | None) -> dict:
        return {}

    with pytest.raises(PushError):
        push({"backup/jobs.json": "[]"}, "", fake_call)
    with pytest.raises(PushError):
        push({"backup/jobs.json": "[]"}, "main", fake_call)


def test_commit_calls() -> None:
    calls: list[tuple[str, str, dict | None]] = []

    def fake_call(method: str, path: str, body: dict | None) -> dict:
        calls.append((method, path, body))
        if method == "GET" and path == "/git/ref/heads/backup-branch":
            return {"object": {"sha": "base_sha"}}
        if method == "POST" and path == "/git/blobs":
            return {"sha": "blob_sha"}
        if method == "GET" and path == "/git/trees/base_sha":
            return {"sha": "base_tree_sha"}
        if method == "POST" and path == "/git/trees":
            return {"sha": "tree_sha"}
        if method == "POST" and path == "/git/commits":
            return {"sha": "commit_sha"}
        if method == "PATCH" and path == "/git/refs/heads/backup-branch":
            return {}
        if method == "POST" and path == "/git/refs":
            return {}
        return {}

    files = {
        "backup/jobs.json": json.dumps([{"id": "1"}]),
        "backup/skills.json": json.dumps([{"id": "s1"}]),
    }
    sha = push(files, "backup-branch", fake_call)
    assert sha == "commit_sha"

    # Verify sequence of calls
    methods = [c[0] for c in calls]
    paths = [c[1] for c in calls]
    assert methods == ["GET", "POST", "POST", "GET", "POST", "POST", "PATCH"]
    assert paths == [
        "/git/ref/heads/backup-branch",
        "/git/blobs",
        "/git/blobs",
        "/git/trees/base_sha",
        "/git/trees",
        "/git/commits",
        "/git/refs/heads/backup-branch",
    ]


def test_enabled_false_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OFFICE_BACKUP_BRANCH", raising=False)
    assert enabled() is False


def test_enabled_true_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OFFICE_BACKUP_BRANCH", "backup-branch")
    assert enabled() is True


def test_scrub_dict_recursively() -> None:
    data = {
        "id": "1",
        "nested": {"secret": "ghp_token123"},
        "list": ["sk-abc", "plain"],
    }
    cleaned = _scrub_dict(data)
    assert cleaned["nested"]["secret"] == "[hidden]"
    assert cleaned["list"][0] == "[hidden]"
    assert cleaned["list"][1] == "plain"


def test_to_files_returns_json_strings() -> None:
    snap = {"jobs": [{"id": "1"}], "skills": [{"id": "s1"}]}
    files = to_files(snap)
    assert set(files.keys()) == {"backup/jobs.json", "backup/skills.json"}
    assert json.loads(files["backup/jobs.json"]) == [{"id": "1"}]
    assert json.loads(files["backup/skills.json"]) == [{"id": "s1"}]


def test_snapshot_drops_private_fields() -> None:
    jobs = [
        {
            "id": "1",
            "kind": "task",
            "title": "Test",
            "status": "done",
            "tries": 1,
            "model": "gpt",
            "worker": "alice",
            "created_at": "2024-01-01T00:00:00Z",
            "finished_at": "2024-01-01T01:00:00Z",
            "pr": 42,
            "chat": "private conversation",
            "memory": "secret memory",
            "brief": "customer brief",
            "customer": "Acme Corp",
            "supplier": "Supply Co",
            "employee": "Bob",
        }
    ]
    skills = []
    snap = snapshot(jobs, skills, "2024-01-01T00:00:00Z")
    job = snap["jobs"][0]
    for field in ("chat", "memory", "brief", "customer", "supplier", "employee"):
        assert field not in job
    assert set(job.keys()) == JOB_FIELDS
