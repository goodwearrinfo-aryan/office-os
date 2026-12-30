from datetime import datetime, timedelta, timezone

import pytest

from office_os.agency import checks, triggers
from office_os.agency.brain import ScriptedBrain
from office_os.agency.pipelines import Runner

IST = timezone(timedelta(hours=5, minutes=30))
SPEC = {"name": "daily-summary", "steps": [
    {"id": "sum", "type": "llm", "prompt": "Sum up {input.trigger}"},
    {"id": "ok", "type": "approval", "summary": "Post the summary?"}]}


def t(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=IST).timestamp()


def test_schedules_in_plain_words():
    assert triggers.parse_schedule("every 30m") == {"every": 1800}
    assert triggers.parse_schedule("Weekly Mon,Thu 10:00") == {"days": [0, 3], "at": "10:00"}
    for bad in ("every 1m", "daily 25:00", "weekly funday 10:00", "sometimes"):
        with pytest.raises(triggers.TriggerError):
            triggers.parse_schedule(bad)
    rule = triggers.parse_schedule("weekdays 18:30")
    fri = t(2026, 12, 25, 19, 0)  # a Friday, after 18:30
    assert triggers.next_time(rule, fri) == t(2026, 12, 28, 18, 30)  # Monday
    assert triggers.next_time(triggers.parse_schedule("daily 09:00"), t(2026, 12, 25, 8, 0)) == t(2026, 12, 25, 9, 0)


def test_scheduled_pipeline_starts_once_and_stops_at_its_approval(office):
    runner = Runner(office, ScriptedBrain(["All quiet today."] * 5), {})
    trig = triggers.add(office, "Evening summary", SPEC, {}, schedule="daily 18:00", now=t(2026, 12, 25, 12, 0))
    assert triggers.listing(office)[0]["next"] == "25 Dec 2026 18:00"
    assert triggers.run_due(office, runner.start, now=t(2026, 12, 25, 17, 59)) == []
    # Office slept through three evenings: it runs once on waking, not three times
    started = triggers.run_due(office, runner.start, now=t(2026, 12, 28, 20, 0))
    assert len(started) == 1 and started[0]["status"] == "waiting"
    run = runner.get(started[0]["run"])
    assert run["ctx"]["sum"] == "All quiet today." and checks.get(office, run["waiting_on"])["status"] == "pending"
    assert triggers.listing(office)[0]["next"] == "29 Dec 2026 18:00"
    triggers.switch(office, trig["id"], False)
    assert triggers.run_due(office, runner.start, now=t(2026, 12, 30, 20, 0)) == []


def test_webhook_token_shown_once_and_limited(office):
    runner = Runner(office, ScriptedBrain(["ok"] * 10), {})
    trig = triggers.add(office, "New lead", SPEC, {}, webhook=True)
    token = trig["token"]
    assert token and "token" not in triggers._store(office).get(trig["id"])  # only the hash is kept
    out = triggers.call_webhook(office, token, b'{"name": "Priya"}', runner.start, now=1000)
    assert out["status"] == "waiting" and runner.get(out["run"])["ctx"]["input"]["body"] == {"name": "Priya"}
    with pytest.raises(triggers.TriggerError, match="no webhook"):
        triggers.call_webhook(office, "wrong", "{}", runner.start)
    with pytest.raises(triggers.TriggerError, match="JSON"):
        triggers.call_webhook(office, token, "not json", runner.start)
    with pytest.raises(triggers.TriggerError, match="64 KB"):
        triggers.call_webhook(office, token, "x" * 70000, runner.start)
    env = {"OFFICE_HOOKS_PER_HOUR": "2"}
    triggers.call_webhook(office, token, "{}", runner.start, now=1100, env=env)
    with pytest.raises(triggers.TriggerError, match="2 calls"):
        triggers.call_webhook(office, token, "{}", runner.start, now=1200, env=env)


def test_bad_triggers_are_refused(office):
    with pytest.raises(triggers.TriggerError, match="either"):
        triggers.add(office, "x", SPEC, {}, schedule="daily 09:00", webhook=True)
    with pytest.raises(triggers.TriggerError, match="isn't valid"):
        triggers.add(office, "x", {"name": "x", "steps": []}, {}, schedule="daily 09:00")
    with pytest.raises(triggers.TriggerError, match="name"):
        triggers.add(office, " ", SPEC, {}, schedule="daily 09:00")


def test_dashboard_adds_and_runs_triggers(office):
    import json
    from office_os.agency import space
    env = {"NVIDIA_API_KEY": ""}
    assert space.add_trigger(office, "x", "not json", "daily 09:00", env=env).startswith("Paste")
    assert "Not added" in space.add_trigger(office, "x", json.dumps(SPEC), "now and then", env=env)
    msg = space.add_trigger(office, "Morning", json.dumps(SPEC), "every 5m", env=env)
    assert msg.startswith("Added schedule #") and "first run" in msg
    hook = space.add_trigger(office, "Lead in", json.dumps(SPEC), "", True, env=env)
    token = hook.split("`")[1]
    assert space.trigger_rows(office)[1][2] == "webhook"
    brain = ScriptedBrain(["ok"] * 4)
    out = space.call_trigger(office, token, '{"lead": "Priya"}', env=env, brain=brain)
    assert out["status"] == "waiting"
    assert space.call_trigger(office, "nope", "{}", env=env, brain=brain)["error"].startswith("no webhook")
    sp = {"name": "push", "steps": [{"id": "ok", "type": "approval", "summary": "Send?"},
                                    {"id": "send", "type": "tool", "tool": "webhook", "requires": "ok",
                                     "args": {"url": "https://hooks.example.com/x", "body": {}}}]}
    assert "no tool named 'webhook'" in space.add_trigger(office, "p", json.dumps(sp), "daily 09:00", env=env)
    env2 = dict(env, OFFICE_WEBHOOK_HOSTS="hooks.example.com")
    assert space.add_trigger(office, "p", json.dumps(sp), "daily 09:00", env=env2).startswith("Added")
