import json

import pytest

from office_os.agency import autonomy, automerge, orchestra, space


def _build(office, key, status, **extra):
    j = orchestra.add(office, "build", key, {"goal": f"make {key}", "write": [f"office_os/agency/{key}.py"]},
                      ref=f"build:{key}:v1")
    return orchestra._jobs(office).update(j["id"], lambda x: dict(x, status=status, **extra))


def test_nothing_in_always_ask_is_ever_allowed_whatever_the_level(office):
    r = autonomy.rules()
    for lv in r["levels"]:
        autonomy.set_level(office, lv, "test")
        for action in r["always_ask"]:
            assert not autonomy.may(office, action)
            with pytest.raises(autonomy.NeedsYes):
                autonomy.require(office, action)
    assert {"message_people", "spend_money", "permanent_delete", "merge_into_main", "publish", "real_trade",
            "account_or_security_change", "touch_private_repos"} <= set(r["always_ask"])
    assert not set(r["always_ask"]) & set(r["alone"])


def test_an_unknown_action_is_not_allowed_and_an_env_cannot_unlock_it(office):
    assert not autonomy.may(office, "wire_money", {"OFFICE_AUTONOMY": "most"})
    assert not autonomy.may(office, "merge_into_main", {"OFFICE_AUTONOMY": "most"})


def test_freeze_stops_every_action_and_the_round(office):
    space.freeze(office, "testing")
    assert not autonomy.may(office, "build") and autonomy.tick(office) == {"frozen": True}
    assert space.autonomy_status(office)["frozen"]
    space.unfreeze(office)
    assert autonomy.may(office, "build")


def test_the_ask_level_queues_no_own_jobs_and_merges_nothing(office):
    space.set_autonomy(office, "ask")
    assert not autonomy.may(office, "queue_own_jobs") and not autonomy.may(office, "merge_into_build_branch")
    _build(office, "board", "failed", error="the tests still fail", partial={"tail": "E   NameError: post"})
    assert autonomy.find_work(office, now=1000.0, modules=[], tests=[]) == []
    with pytest.raises(ValueError):
        space.set_autonomy(office, "everything")


def test_workers_cannot_merge_changes_to_the_rules_the_gate_or_freeze():
    for f in ("office_os/agency/autonomy.py", "office_os/agency/autonomy_rules.json", "office_os/agency/killswitch.py",
              "office_os/agency/checks.py", "office_os/agency/automerge.py"):
        assert f in automerge.PROTECTED


def test_office_finds_its_own_work_from_failed_builds_and_untested_modules(office):
    _build(office, "board", "failed", error="the tests still fail", partial={"tail": "E   NameError: name 'post'"})
    _build(office, "done-one", "done")
    _build(office, "flaky", "failed", error="x", partial={"tail": "something odd"})  # unknown cause: skipped
    made = autonomy.find_work(office, now=1000.0, modules=["office_os/agency/lonely.py", "office_os/agency/board.py"],
                              tests=["test_agency_board.py"])
    refs = sorted(j["ref"] for j in made)
    assert refs == ["build:board:auto-1970-01-01", "build:tests-lonely:auto-1970-01-01"]
    retry = next(j for j in made if j["ref"].startswith("build:board"))
    assert "exactly the names" in retry["inputs"]["goal"] and orchestra._jobs(office).get(retry["id"])["own"]
    assert autonomy.find_work(office, now=1000.0, modules=["office_os/agency/lonely.py"], tests=[]) == []  # no repeats


def test_own_jobs_stop_at_the_day_cap_and_when_enough_wait(office):
    for i in range(5):
        _build(office, f"q{i}", "queued")
    _build(office, "board", "failed", error="e", partial={"tail": "SyntaxError"})
    assert autonomy.find_work(office, now=1000.0, modules=[], tests=[]) == []  # 5 already wait
    for j in orchestra._jobs(office).all():
        if j["status"] == "queued":
            orchestra._jobs(office).update(j["id"], lambda x: dict(x, status="done"))
    mods = [f"office_os/agency/m{i}.py" for i in range(20)]
    made = autonomy.find_work(office, now=1000.0, modules=mods, tests=[])
    assert len(made) == 6
    assert autonomy.find_work(office, now=1000.0 + 60, modules=mods, tests=[]) == []
    for j in made:  # the day's jobs finish; on a new day Office may add more
        orchestra._jobs(office).update(j["id"], lambda x: dict(x, status="done"))
    assert len(autonomy.find_work(office, now=1000.0 + 86400, modules=mods, tests=[])) >= 1


def test_the_watchdog_notices_a_stall_hands_jobs_on_and_slows_down(office):
    _build(office, "waiting", "queued")
    _build(office, "old", "done", finished_at=0.0)
    assert autonomy.heal(office, now=10.0) == []          # starts watching
    handed = []
    why = autonomy.heal(office, now=10.0 + 3700, reap=lambda: handed.append(1) or [1, 2])
    assert why and "an hour" in why[0] and handed
    assert autonomy.slowed(office, now=10.0 + 3800) and not autonomy.slowed(office, now=10.0 + 3700 + 1900)


def test_the_watchdog_notices_a_run_of_refusals(office):
    for i in range(5):
        _build(office, f"r{i}", "failed", error="NIM answered 400", finished_at=100.0 + i)
    why = autonomy.heal(office, now=200.0)
    assert any("refusals" in w for w in why)


def test_the_daily_summary_says_what_finished_failed_and_waits(office):
    _build(office, "a", "done", finished_at=1000.0, own=True, pr={"number": 7})
    _build(office, "b", "failed", finished_at=1000.0, error="x", partial={"tail": "E   SyntaxError"})
    s = autonomy.summary(office, now=1200.0)
    assert s["finished"] == 1 and s["failed"] == 1 and s["own"] == 1 and s["prs"] == [7]
    assert "picked by itself" in s["text"] and "syntax 1" in s["text"] and "Nothing waits for your yes." in s["text"]


def test_the_rule_file_ships_with_the_package():
    assert "autonomy_rules.json" in open("pyproject.toml").read()
    assert json.loads(autonomy.RULES_FILE.read_text())["default_level"] == "normal"
