"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import json

import pytest

app_work = pytest.importorskip("office_os.app_work")

NOW = 10_000.0
WORKERS = ["Nemotron #1", "Nemotron #2", "GLM Flash #1"]
JOBS = [
    {"id": 1, "kind": "build", "title": "Build the courier table", "status": "running", "worker": "GLM Flash #1",
     "model": "z-ai/glm-5.3-flash", "started_at": NOW - 90, "error": "", "inputs": {"goal": "secret goal nvapi-abc"}},
    {"id": 2, "kind": "draft", "title": "Reminder draft", "status": "queued", "worker": "", "error": ""},
    {"id": 3, "kind": "build", "title": "Read a photo", "status": "failed", "worker": "Nemotron #1",
     "finished_at": NOW - 60, "error": "Traceback (most recent call last):\n  File \"x.py\"\nValueError: the photo is too blurry"},
    {"id": 4, "kind": "build", "title": "Bank match", "status": "done", "worker": "Nemotron #2",
     "finished_at": NOW - 30, "error": "", "output": "Draft PR #9 opened"},
    {"id": 5, "kind": "build", "title": "Old one", "status": "done", "worker": "Nemotron #2",
     "finished_at": NOW - 200_000, "error": ""},
]
LOG = [{"ts": NOW - 5, "job": 1, "worker": "GLM Flash #1", "status": "running", "note": "tests fail after try 1"},
       {"ts": NOW - 50, "job": 1, "worker": "GLM Flash #1", "status": "running", "note": "writing the file"}]


def snap(**kw):
    return app_work.snapshot(JOBS, LOG, WORKERS, now=NOW, **kw)


def test_each_worker_shows_what_it_is_doing():
    s = snap()
    assert [w["name"] for w in s["workers"]] == WORKERS
    busy = s["workers"][2]
    assert busy == {"name": "GLM Flash #1", "busy": True, "job": 1, "title": "Build the courier table",
                    "step": "tests fail after try 1", "seconds": 90}
    assert s["workers"][0] == {"name": "Nemotron #1", "busy": False, "job": None, "title": "", "step": "", "seconds": 0}
    assert s["at_work"] == 1 and s["frozen"] is False


def test_jobs_are_sorted_into_plain_groups():
    s = snap()
    assert {k: [j["id"] for j in v] for k, v in s["jobs"].items()} == {
        "working": [1], "waiting": [2], "failed": [3], "finished": [4]}   # finished: the last 24 hours only
    assert s["jobs"]["failed"][0]["why"] == "the photo is too blurry"
    assert set(s["jobs"]["working"][0]) == {"id", "title", "worker", "why", "when"}


def test_nothing_private_leaves():
    text = json.dumps(snap())
    for secret in ("nvapi-", "secret goal", "Traceback", "z-ai/", "inputs"):
        assert secret not in text


def test_frozen_office_has_nobody_at_work():
    s = snap(frozen=True)
    assert s["frozen"] is True and s["at_work"] == 0 and not any(w["busy"] for w in s["workers"])
    assert [j["id"] for j in s["jobs"]["working"]] == [1]   # the job is kept, not lost


def test_empty_office():
    s = app_work.snapshot([], [], [], now=NOW)
    assert s["workers"] == [] and s["at_work"] == 0 and s["jobs"] == {"working": [], "waiting": [], "failed": [], "finished": []}
