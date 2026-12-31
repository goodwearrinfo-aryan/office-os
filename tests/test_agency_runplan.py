"""Tests for office_os.agency.runplan."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from office_os.agency.runplan import (
    PLAN_FILE,
    OWNER_KINDS,
    _plan_path,
    _load_plan,
    _save_plan,
    refresh,
    next_jobs,
    page,
)
from office_os.agency.store import agency_root


def _write_plan(settings, items: List[Dict[str, Any]]) -> None:
    p = _plan_path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"items": items}))


def test_refresh_no_repeats(office, tmp_path):
    # office fixture provides a Settings object with agency_root set to tmp_path
    items = [
        {"key": "1", "title": "Task 1", "why": "reason 1", "status": "next", "kind": "upgrade"},
        {"key": "2", "title": "Task 2", "why": "reason 2", "status": "next", "kind": "watch"},
    ]
    _write_plan(office, items)

    jobs = [
        {"ref": "plan:1", "status": "done"},
        {"ref": "plan:2", "status": "queued"},
    ]
    refresh(office, jobs)

    loaded = _load_plan(office)
    assert loaded[0]["status"] == "done"
    assert loaded[1]["status"] == "doing"
    # calling refresh again with same jobs should not change statuses
    refresh(office, jobs)
    loaded2 = _load_plan(office)
    assert loaded2[0]["status"] == "done"
    assert loaded2[1]["status"] == "doing"


def test_budget_stop(office, tmp_path):
    items = [
        {"key": "1", "title": "Task 1", "why": "reason 1", "status": "next", "kind": "upgrade"},
        {"key": "2", "title": "Task 2", "why": "reason 2", "status": "next", "kind": "watch"},
        {"key": "3", "title": "Task 3", "why": "reason 3", "status": "next", "kind": "triage"},
    ]
    _write_plan(office, items)

    called = []

    def fake_add(kind: str, title: str, inputs: Dict[str, Any], ref: str) -> Optional[Dict[str, Any]]:
        called.append((kind, title, inputs, ref))
        return {"id": "job1", "kind": kind, "title": title, "inputs": inputs, "ref": ref, "status": "queued"}

    # budget_left < 20 should stop and return empty list
    result = next_jobs(office, budget_left=10, max_new=3, add=fake_add)
    assert result == []
    assert called == []


def test_owner_kinds_not_queued(office, tmp_path):
    items = [
        {"key": "1", "title": "Merge task", "why": "need merge", "status": "next", "kind": "merge"},
        {"key": "2", "title": "Deploy task", "why": "need deploy", "status": "next", "kind": "deploy"},
        {"key": "3", "title": "Delete task", "why": "need delete", "status": "next", "kind": "delete"},
        {"key": "4", "title": "Spend task", "why": "need spend", "status": "next", "kind": "spend"},
        {"key": "5", "title": "Message task", "why": "need message", "status": "next", "kind": "message"},
    ]
    _write_plan(office, items)

    called = []

    def fake_add(kind: str, title: str, inputs: Dict[str, Any], ref: str) -> Optional[Dict[str, Any]]:
        called.append((kind, title, inputs, ref))
        return {"id": "job1", "kind": kind, "title": title, "inputs": inputs, "ref": ref, "status": "queued"}

    result = next_jobs(office, budget_left=100, max_new=3, add=fake_add)
    assert result == []
    assert called == []
    loaded = _load_plan(office)
    for item in loaded:
        assert item["status"] == "waits_for_owner"


def test_page_sections(office, tmp_path):
    items = [
        {"key": "1", "title": "Done task", "why": "done reason", "status": "done", "kind": "upgrade"},
        {"key": "2", "title": "Doing task", "why": "doing reason", "status": "doing", "kind": "watch"},
        {"key": "3", "title": "Next task", "why": "next reason", "status": "next", "kind": "triage"},
        {"key": "4", "title": "Waiting task", "why": "wait reason", "status": "waits_for_owner", "kind": "merge"},
    ]
    _write_plan(office, items)

    md = page(office)
    # Check three sections exist
    assert "## Done" in md
    assert "## Next" in md
    assert "## Waiting for Aryan" in md
    # Check content
    assert "Done task — done reason" in md
    assert "Doing task — doing reason" in md
    assert "Next task — next reason" in md
    assert "Waiting task — wait reason" in md
    # Check empty state lines not present
    assert "Office has no completed tasks yet." not in md
    assert "Office has no upcoming tasks." not in md
    assert "Office has nothing waiting for Aryan." not in md


def test_page_empty_state(office, tmp_path):
    _write_plan(office, [])
    md = page(office)
    assert "## Done" in md
    assert "## Next" in md
    assert "## Waiting for Aryan" in md
    assert "Office has no completed tasks yet." in md
    assert "Office has no upcoming tasks." in md
    assert "Office has nothing waiting for Aryan." in md


def test_next_jobs_skips_existing_jobs(office, tmp_path):
    # Ensure next_jobs does not queue items that already have a job queued/running/done
    items = [
        {"key": "1", "title": "Task 1", "why": "reason 1", "status": "next", "kind": "upgrade"},
        {"key": "2", "title": "Task 2", "why": "reason 2", "status": "next", "kind": "watch"},
    ]
    _write_plan(office, items)

    # Pre-populate job store with a job for key "1" status "queued"
    from office_os.agency.orchestra import _jobs as _jobs_store
    job_store = _jobs_store(office)
    job_store.add({
        "kind": "upgrade",
        "title": "Task 1",
        "inputs": {"why": "reason 1"},
        "ref": "plan:1",
        "status": "queued",
        "tier": "hard",
        "output": "",
        "model": "",
        "error": "",
    })

    called = []

    def fake_add(kind: str, title: str, inputs: Dict[str, Any], ref: str) -> Optional[Dict[str, Any]]:
        called.append((kind, title, inputs, ref))
        return {"id": "job2", "kind": kind, "title": title, "inputs": inputs, "ref": ref, "status": "queued"}

    result = next_jobs(office, budget_left=100, max_new=3, add=fake_add)
    # Only key "2" should be queued
    assert len(result) == 1
    assert result[0]["ref"] == "plan:2"
    assert len(called) == 1
    assert called[0][3] == "plan:2"
    loaded = _load_plan(office)
    assert loaded[0]["status"] == "next"  # unchanged because already has job
    assert loaded[1]["status"] == "doing"


def test_next_jobs_respects_max_new(office, tmp_path):
    items = [
        {"key": "1", "title": "Task 1", "why": "reason 1", "status": "next", "kind": "upgrade"},
        {"key": "2", "title": "Task 2", "why": "reason 2", "status": "next", "kind": "watch"},
        {"key": "3", "title": "Task 3", "why": "reason 3", "status": "next", "kind": "triage"},
        {"key": "4", "title": "Task 4", "why": "reason 4", "status": "next", "kind": "review"},
    ]
    _write_plan(office, items)

    called = []

    def fake_add(kind: str, title: str, inputs: Dict[str, Any], ref: str) -> Optional[Dict[str, Any]]:
        called.append((kind, title, inputs, ref))
        return {"id": "job", "kind": kind, "title": title, "inputs": inputs, "ref": ref, "status": "queued"}

    result = next_jobs(office, budget_left=100, max_new=2, add=fake_add)
    assert len(result) == 2
    assert len(called) == 2
    loaded = _load_plan(office)
    doing_count = sum(1 for i in loaded if i["status"] == "doing")
    assert doing_count == 2
