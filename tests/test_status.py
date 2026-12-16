import time

from office_os import bridge, config, status


def test_health_all_parts(office):
    h = status.health(office)
    assert h["brain"]["tasks"]["FAILED"] == 2
    assert h["duet"]["pending_approvals"] == 1
    assert h["mini"] == {"paused": False, "waiting": 0, "answered": 0}
    names = {c["name"]: c for c in h["checks"]}
    assert names["brain_db"]["ok"] and names["brain_loop"]["ok"]
    assert names["stuck_tasks"]["ok"] is False  # t-stuck
    assert h["ok"] is False


def test_health_quiet_brain(office):
    h = status.health(office, now=time.time() + 3 * 3600)
    loop = next(c for c in h["checks"] if c["name"] == "brain_loop")
    assert loop["ok"] is False and "minutes ago" in loop["reason"]


def test_health_without_brain_never_raises(tmp_path):
    s = config.load({"HOME": str(tmp_path)})
    h = status.health(s)
    assert h["ok"] is False and h["brain"] is None
    assert next(c for c in h["checks"] if c["name"] == "brain_db")["ok"] is False


def test_health_counts_brain_inbox(office):
    bridge.submit_brain_task(office, "x")
    assert status.health(office)["brain_inbox_waiting"] == 1


def test_needs_you(office):
    n = status.needs_you(office)
    assert [a["kind"] for a in n["approvals"]] == ["order"]
    assert [t["task_id"] for t in n["failed_last_24h"]] == ["t-failed"]
    assert [t["task_id"] for t in n["stuck"]] == ["t-stuck"]
