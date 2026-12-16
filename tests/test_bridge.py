import json

import pytest

from office_os import bridge


def test_brain_task_file_matches_brain_inbox_format(office):
    out = bridge.submit_brain_task(office, "Check the  screener\n", "# not a title\nline two", "audit")
    files = list(office.brain_inbox.glob("*.md"))
    assert len(files) == 1 and str(files[0]) == out["file"]
    text = files[0].read_text()
    lines = text.splitlines()
    assert lines[0] == "# Check the screener"
    assert lines[2].startswith("[audit] ")
    # the brain takes the first '# ' line as title; a body heading must not steal it
    assert [ln for ln in lines if ln.startswith("# ")] == ["# Check the screener"]
    assert not list(office.brain_inbox.glob(".tmp-*"))


@pytest.mark.parametrize("kwargs", [
    {"title": "   "},
    {"title": "x", "category": "Bad Category"},
    {"title": "x", "category": "../etc"},
])
def test_brain_task_refused(office, kwargs):
    with pytest.raises(bridge.BridgeError):
        bridge.submit_brain_task(office, **kwargs)
    assert not office.brain_inbox.exists() or not list(office.brain_inbox.iterdir())


def test_mini_task_follows_worker_contract(office):
    out = bridge.submit_mini_task(office, "Summarise today", "summary", 2, "daily")
    data = json.loads(open(out["file"]).read())
    assert set(data) == {"id", "type", "prompt", "from", "sent_at", "priority", "repeat"}
    assert data["from"] == "office-os" and data["priority"] == 2 and data["repeat"] == "daily"
    assert out["worker_paused"] is False


@pytest.mark.parametrize("kwargs", [
    {"prompt": ""},
    {"prompt": "x" * (bridge.MAX_TEXT + 1)},
    {"prompt": "x", "task_type": "Not OK"},
    {"prompt": "x", "priority": 0},
    {"prompt": "x", "priority": "high"},
    {"prompt": "x", "repeat": "yearly"},
    {"prompt": "x", "chain": "../../etc"},
    {"prompt": "x", "task_id": "../escape"},
])
def test_mini_task_refused(office, kwargs):
    with pytest.raises(bridge.BridgeError):
        bridge.submit_mini_task(office, **kwargs)
    assert not office.mini_inbox.exists() or not list(office.mini_inbox.iterdir())


def test_duplicate_id_refused(office):
    bridge.submit_mini_task(office, "a", task_id="same-1")
    with pytest.raises(bridge.BridgeError):
        bridge.submit_mini_task(office, "b", task_id="same-1")


def test_result_lifecycle(office):
    tid = bridge.submit_mini_task(office, "hello")["id"]
    assert bridge.mini_result(office, tid)["state"] == "waiting"
    office.mini_outbox.mkdir(parents=True)
    office.mini_results.mkdir(parents=True)
    (office.mini_outbox / f"{tid}.json").write_text(json.dumps(
        {"id": tid, "status": "completed", "model": "qwen2.5:7b"}))
    (office.mini_results / f"{tid}.md").write_text("the answer")
    (office.mini_inbox / f"{tid}.json").unlink()
    r = bridge.mini_result(office, tid)
    assert r["state"] == "completed" and r["text"] == "the answer"
    assert bridge.mini_result(office, "never-sent")["state"] == "unknown"
    with pytest.raises(bridge.BridgeError):
        bridge.mini_result(office, "../x")


def test_queue_and_pause(office):
    bridge.submit_mini_task(office, "one")
    office.mini_stop_file.write_text("")
    q = bridge.mini_queue(office)
    assert q["paused"] is True and q["waiting"] == 1 and q["answered"] == 0
    assert bridge.submit_mini_task(office, "two")["worker_paused"] is True
