import json
import os
import time

from office_os import api, config, insights, status
from office_os.brain import BrainReader

CONFIG = """paths:
  db: "{db}"
agents:
  brain:
    cycle_seconds: 20
  auditor:
    cycle_seconds: 300   # every 5 min
  librarian:
    cycle_seconds: 3600
  sweeper:
    cycle_seconds: 86400
    stale_days: 30
limits:
  cycle_seconds: 999
"""


def with_config(office):
    (office.office_tree / "brain" / "config.yaml").write_text(CONFIG.format(db=office.brain_db))
    return config.load({"HOME": str(office.office_tree.parent)})


def test_agent_cycles_parsed(office):
    s = with_config(office)
    assert config.brain_agent_cycles(s.office_tree) == {
        "brain": 20, "auditor": 300, "librarian": 3600, "sweeper": 86400}


def test_agent_roster(office):
    s = with_config(office)
    roster = {a["agent"]: a for a in insights.agents(s, BrainReader(s.brain_db))}
    assert roster["brain"]["state"] == "active"
    assert roster["auditor"]["state"] == "active"
    assert roster["sweeper"]["state"] == "active"   # daily agent, seen ~1h ago
    assert roster["librarian"]["state"] == "never seen"
    # fixer has a task in progress but no events: listed so the work isn't hidden
    assert roster["fixer"]["state"] == "never seen" and roster["fixer"]["in_progress"] == 1


def test_agent_quiet(office):
    s = with_config(office)
    later = time.time() + 2 * 3600
    roster = {a["agent"]: a for a in insights.agents(s, BrainReader(s.brain_db), now=later)}
    assert roster["brain"]["state"] == "quiet"
    assert roster["sweeper"]["state"] == "active"


def test_throughput(office):
    t = insights.throughput(BrainReader(office.brain_db), hours=24)
    assert (t["done"], t["failed"]) == (1, 1)
    assert t["failure_rate"] == 0.5
    assert t["by_agent"]["librarian"] == {"done": 1, "failed": 0}
    assert t["created"] == 5


def test_stale_locks_and_health(office):
    br = BrainReader(office.brain_db)
    assert insights.stale_locks(br) == []
    later = time.time() + 2 * 3600
    stale = insights.stale_locks(br, now=later)
    assert stale[0]["name"] == "compact" and stale[0]["held_minutes"] > 60
    h = status.health(office, now=later)
    check = next(c for c in h["checks"] if c["name"] == "stale_locks")
    assert check["ok"] is False and "compact" in check["reason"]


def test_mini_stats(office):
    office.mini_outbox.mkdir(parents=True)
    for i, (st, model) in enumerate([("completed", "qwen2.5:7b"), ("completed", "qwen2.5:7b"),
                                      ("failed", "mlx")]):
        (office.mini_outbox / f"t{i}.json").write_text(json.dumps(
            {"id": f"t{i}", "status": st, "model": model, "type": "summary"}))
    old = office.mini_outbox / "old.json"
    old.write_text(json.dumps({"id": "old", "status": "completed"}))
    os.utime(old, (time.time() - 3 * 86400,) * 2)
    m = insights.mini_stats(office)
    assert m["answered"] == 3 and m["completion_rate"] == 0.667
    assert m["by_model"] == {"qwen2.5:7b": 2, "mlx": 1} and m["by_type"] == {"summary": 3}


def test_api_routes(office):
    assert api.route(office, "GET", "/api/agents", {}, None)[0] == 200
    assert api.route(office, "GET", "/api/throughput", {"hours": "48"}, None)[1]["hours"] == 48
    assert api.route(office, "GET", "/api/throughput", {"hours": "9999"}, None)[0] == 400
    assert api.route(office, "GET", "/api/locks", {}, None)[1]["stale"] == []
    assert api.route(office, "GET", "/api/mini/stats", {}, None)[1]["answered"] == 0
