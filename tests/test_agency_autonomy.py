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
    one = autonomy.find_work(office, now=1000.0, modules=[], tests=[])  # 5 wait: still one own job, no more
    assert len(one) == 1 and autonomy.find_work(office, now=1001.0, modules=["office_os/agency/x.py"], tests=[]) == []
    for j in orchestra._jobs(office).all():
        if j["status"] == "queued":
            orchestra._jobs(office).update(j["id"], lambda x: dict(x, status="done"))
    mods = [f"office_os/agency/m{i}.py" for i in range(20)]
    made = autonomy.find_work(office, now=1000.0, modules=mods, tests=[])
    assert len(made) == 5  # the day's cap of 6, one of them used above
    assert autonomy.find_work(office, now=1000.0 + 60, modules=mods, tests=[]) == []
    for j in made:  # the day's jobs finish; on a new day Office may add more
        orchestra._jobs(office).update(j["id"], lambda x: dict(x, status="done"))
    assert len(autonomy.find_work(office, now=1000.0 + 86400, modules=mods, tests=[])) >= 1


def test_the_watchdog_notices_a_stall_hands_jobs_on_but_keeps_every_worker(office):
    _build(office, "waiting", "queued")
    _build(office, "old", "done", finished_at=0.0)
    assert autonomy.heal(office, now=10.0) == []          # starts watching
    handed = []
    why = autonomy.heal(office, now=10.0 + 3700, reap=lambda: handed.append(1) or [1, 2])
    assert why and "an hour" in why[0] and handed
    assert not autonomy.slowed(office, now=10.0 + 3800)  # fewer workers would only make the next stall likelier
    assert autonomy.heal(office, now=10.0 + 3800) == []  # one stall counts once an hour, not on every tick
    assert autonomy.heal(office, now=10.0 + 3700 + 3700)  # still nothing finished an hour later


def test_a_failed_build_counts_as_the_workers_moving(office):
    _build(office, "waiting", "queued")
    assert autonomy.heal(office, now=10.0) == []
    _build(office, "tried", "failed", error="tests failed", finished_at=3000.0)
    assert autonomy.heal(office, now=10.0 + 3700) == []


def test_refusals_still_slow_the_workers_down(office):
    for i in range(5):
        _build(office, f"r{i}", "failed", error="NIM answered 400", finished_at=100.0 + i)
    assert autonomy.heal(office, now=200.0)
    assert autonomy.slowed(office, now=300.0)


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


def test_with_a_long_queue_office_still_takes_one_own_job_in_ten(office):
    for i in range(30):
        _build(office, f"q{i}", "queued")
    mods = [f"office_os/agency/m{i}.py" for i in range(10)]
    made = autonomy.find_work(office, now=1000.0, modules=mods, tests=[])
    assert len(made) == 3 and all(orchestra._jobs(office).get(j["id"])["first"] for j in made)
    assert autonomy.find_work(office, now=1001.0, modules=mods, tests=[]) == []  # its share is in the queue


GOOD_IDEA = json.dumps([{"key": "app-health", "title": "A health line for the app", "goal_served": "January: builds that really pass, judged by hidden tests",
                         "write": ["office_os/agency/app_health.py", "tests/test_agency_app_health.py"],
                         "goal": "Write app_health.py: line(rates) returns one plain line; tests use made-up dicts."},
                        {"key": "pitch-sender", "title": "Send pitches", "goal_served": "February: one agency on a free two-week pilot, on a model whose terms allow customers",
                         "write": ["office_os/agency/pitch_sender.py"], "goal": "Email each agency the pitch."},
                        {"key": "outside", "title": "Edit the builder", "goal_served": "January: builds that really pass, judged by hidden tests",
                         "write": ["office_os/agency/builder.py"], "goal": "Change the builder."}])


def test_the_council_proposes_from_the_goals_and_a_second_model_checks_each_job(office):
    checked = []
    made = autonomy.find_work(office, now=5000.0, modules=[], tests=[], propose=lambda p: GOOD_IDEA,
                              check=lambda p: checked.append(p) or "OK: new and testable")
    assert [j["ref"] for j in made] == ["build:app-health:auto-1970-01-01"]
    assert len(checked) == 1 and "January: builds that really pass, judged by hidden tests" in checked[0]
    job = orchestra._jobs(office).get(made[0]["id"])
    assert job["why"] == "goal: January: builds that really pass, judged by hidden tests" and "only a draft" in job["inputs"]["goal"]


def test_the_council_waits_an_hour_and_a_no_from_the_checker_queues_nothing(office):
    assert autonomy.find_work(office, now=5000.0, modules=[], tests=[], propose=lambda p: GOOD_IDEA,
                              check=lambda p: "NO: repeats planned work") == []
    asked = []
    autonomy.find_work(office, now=5100.0, modules=[], tests=[], propose=lambda p: asked.append(p) or "[]",
                       check=lambda p: "OK")
    assert asked == []


def test_the_owner_can_read_and_edit_the_goals(office):
    assert autonomy.goals(office) == autonomy.GOALS
    space.set_goals(office, "First agency pilot by January\n\nDost on WhatsApp\n")
    assert space.autonomy_status(office)["goals"] == ["First agency pilot by January", "Dost on WhatsApp"]


def test_goals_not_set_by_the_owner_give_way_to_the_new_plan(office):
    autonomy._write(office, "goals.json", {"goals": ["an old line"], "by": "office"})
    assert autonomy.goals(office) == autonomy.GOALS
    autonomy.set_goals(office, ["my own goal"], by="owner")
    assert autonomy.goals(office) == ["my own goal"]


def test_private_jobs_come_from_a_space_secret_once(office):
    env = {"OFFICE_PRIVATE_JOBS": json.dumps([{"ref": "growth:x:1", "title": "Text", "prompt": "Write it", "tier": "hard"},
                                              {"ref": "bad"}])}
    made = space.seed_private_jobs(office, env)
    assert len(made) == 1 and made[0]["private"] and made[0]["lane"] == "hard" and made[0]["kind"] == "draft"
    assert space.seed_private_jobs(office, env) == []
    assert space.seed_private_jobs(office, {"OFFICE_PRIVATE_JOBS": "not json"}) == []


def test_private_drafts_are_checked_by_office_and_wait_on_the_approvals_list(office):
    from office_os.agency import checks
    env = {"OFFICE_PRIVATE_JOBS": json.dumps([{"ref": "growth:posts", "title": "Posts", "prompt": "Write",
                                               "facts": "Office has no customers.", "approve": True, "every": "week"}])}
    j = space.seed_private_jobs(office, env)[0]
    store = orchestra._jobs(office)
    store.update(j["id"], lambda x: dict(x, status="done", output="Post one text"))
    assert space.review_private_drafts(office, lambda p: "NO: claims a customer") == []
    again = store.get(j["id"])
    assert again["status"] == "queued" and "refused" in again["inputs"]["prompt"]
    store.update(j["id"], lambda x: dict(x, status="done", output="Post one text"))
    made = space.review_private_drafts(office, lambda p: "OK")
    assert len(made) == 1 and "Post one text" in made[0]["summary"] and made[0]["status"] == "pending"
    assert space.review_private_drafts(office, lambda p: "OK") == []
    assert len(checks.listing(office, "pending")) == 1


def test_jobs_put_first_go_before_builds(office):
    a = orchestra.add(office, "build", "b", {"goal": "x", "write": []}, ref="build:a:1")
    d = orchestra.add(office, "draft", "d", {"prompt": "p"}, ref="growth:d")
    orchestra._jobs(office).update(d["id"], lambda x: dict(x, first=True, lane="hard"))
    assert orchestra.claim(office, "w", ("hard",))["id"] == d["id"]
