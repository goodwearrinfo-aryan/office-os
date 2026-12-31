import time

from office_os.agency import company


def _t(y, mo, d, h, mi=0):  # an India-time moment as UTC seconds
    return time.mktime((y, mo, d, h, mi, 0, 0, 0, 0)) - time.timezone - company.IST


def _job(i, status, key, at, **kw):
    return dict({"id": i, "kind": "build", "status": status, "ref": f"build:{key}:v1", "title": key,
                 "inputs": {"branch": key}, "finished_at": at}, **kw)


BIG = ["A working Office app on phone and laptop", "Dost ready to talk to", "Builds that pass more often",
       "Ready for a first agency pilot"]


def test_jobs_go_to_the_right_team():
    assert company.team_of(_job(1, "done", "app-tasks-screen", 0)) == "Product"
    assert company.team_of(_job(2, "done", "linkedin-drafts", 0)) == "Growth"
    assert company.team_of(_job(3, "done", "gst-invoice", 0)) == "Engineering"
    assert company.team_of(_job(4, "done", "practice-scorer", 0)) == "Training"


def test_every_team_has_a_head_and_engineering_gets_the_rest():
    teams = company.org([f"w{i}" for i in range(9)])
    assert [t["team"] for t in teams] == company.NAMES and all(t["head"] for t in teams)
    assert len(next(t for t in teams if t["team"] == "Engineering")["workers"]) == 4


def test_morning_goals_come_from_yesterday_and_the_evening_scorecard_from_records(office):
    y = _t(2026, 12, 29, 15)
    jobs = [_job(i, "done", f"k{i}", y) for i in range(10)] + [_job(20, "failed", "k20", y)]
    jobs += [_job(30, "done", "app-one", y)]
    day = company.morning(office, jobs, BIG, _t(2026, 12, 30, 9, 5))
    goals = {g["team"]: g for g in day["goals"]}
    assert goals["Engineering"]["yesterday"] == 11 and goals["Engineering"]["target"] == 13
    assert goals["Product"]["serves"] == BIG[0] and goals["Operations"]["target"] == 0
    today = [_job(40 + i, "done", f"t{i}", _t(2026, 12, 30, 12)) for i in range(5)]
    card = company.evening(office, jobs + today, _t(2026, 12, 30, 21, 5))
    eng = next(g for g in card["goals"] if g["team"] == "Engineering")
    assert eng["actual"] == 5 and eng["hit"] is False and "5 builds ended" in eng["why"]


def test_a_missed_goal_goes_first_then_resets_after_two_misses(office):
    jobs = [_job(i, "done", f"k{i}", _t(2026, 12, 29, 15)) for i in range(4)]
    company.morning(office, jobs, BIG, _t(2026, 12, 30, 9))
    company.evening(office, jobs, _t(2026, 12, 30, 21))
    d2 = company.morning(office, jobs, BIG, _t(2026, 12, 31, 9))
    assert d2["goals"][0]["carried"] is True and d2["goals"][0]["note"].startswith("missed yesterday")
    company.evening(office, jobs, _t(2026, 12, 31, 21))
    d3 = company.morning(office, jobs, BIG, _t(2027, 1, 1, 9))
    eng = next(g for g in d3["goals"] if g["team"] == "Engineering")
    assert "missed two days" in eng["note"] and not eng["carried"]


def test_the_owner_can_change_a_goal_and_the_app_sees_everything(office):
    now = _t(2026, 12, 30, 10)
    company.tick(office, [], BIG, now=now)
    company.set_goal(office, "Growth", 3, now=now)
    s = company.status(office, [_job(1, "running", "app-x", None, started_at=now, worker="w1")], ["w1", "w2"], now)
    growth = next(g for g in s["today"] if g["team"] == "Growth")
    assert growth["target"] == 3 and growth["set_by"] == "owner"
    assert next(t for t in s["teams"] if t["team"] == "Product")["running"][0]["worker"] == "w1"
    assert s["chief_of_staff"] == "Dost" and "Freeze" in s["above_every_head"]


def test_stuck_builds_count_against_operations():
    now = _t(2026, 12, 30, 12)
    jobs = [_job(1, "running", "k", None, started_at=now - 7200)]
    assert company.numbers(jobs, "2026-12-30", now=now)["Operations"] == 1


def test_the_app_gets_the_company_and_practice_stays_off_in_the_day(office):
    from office_os.agency import space
    s = space.company_status(office)
    assert [t["team"] for t in s["teams"]] == company.NAMES and "score" in s["practice"]
    noon = _t(2026, 12, 30, 12)
    assert space.start_practice(office, {}, now=noon) is None
    assert space.start_practice(office, {"OFFICE_PRACTICE": "off"}, now=noon + 12 * 3600) is None
    space.set_team_goal(office, "Quality", 70)
