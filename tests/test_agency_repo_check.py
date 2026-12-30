import time
from pathlib import Path

from office_os.agency import repo_check as rc


def _ist(h, m=0, d=31):
    return time.mktime((2026, 12, d, h, m, 0, 0, 0, 0)) - time.timezone - rc.IST


def _fetch(files):
    def fetch(repo, dest):
        dest.mkdir(parents=True)
        for p, t in files.get(repo, {}).items():
            (dest / p).parent.mkdir(parents=True, exist_ok=True)
            (dest / p).write_text(t)
        return dest
    return fetch


FILES = {"good": {"tests/test_a.py": "def test_a():\n    pass\n"},
         "leaky": {"cfg.py": "KEY = 'AKIA" + "ABCDEFGHIJKLMNOP'\n", "tests/test_b.py": "x"},
         "bare": {"README.md": "hi"}}


def test_the_morning_check_reports_tests_keys_and_staleness_and_keeps_no_key(office):
    now = _ist(6, 30)
    runs = lambda root: (not (root / "cfg.py").exists(), "1 failed")  # noqa: E731
    e = rc.run_morning(office, _fetch(FILES), runs, lambda r: now - 30 * 86400 if r == "bare" else now, now=now,
                       repos=("good", "leaky", "bare"))
    r = e["report"]
    assert "good: tests pass" in r["works"] and "bare: no tests to run" in r["works"]
    assert any("leaky: something shaped like a key is in cfg.py" == x for x in r["needs_you"])
    assert any("bare: no change in 30 days" == x for x in r["needs_you"])
    assert "AKIA" not in str(e) and e["done_right"]["ok"] is True
    assert rc.run_morning(office, _fetch(FILES), runs, lambda r: now, now=now + 60, repos=("good",)) is None


def test_it_waits_for_six_am_and_a_late_or_shaky_day_is_not_done_right(office):
    assert rc.run_morning(office, _fetch(FILES), lambda r: (True, ""), lambda r: None, now=_ist(5, 0)) is None
    flaky = iter([True, False])
    e = rc.run_morning(office, _fetch(FILES), lambda r: (next(flaky), ""), lambda r: None, now=_ist(7, 45),
                       repos=("good",))
    assert e["done_right"]["ok"] is False and "after 7:30" in e["done_right"]["why"] and "no firm answer" in e["done_right"]["why"]


def test_a_break_since_yesterday_shows_and_the_streak_counts_days_done_right(office):
    ok = lambda r: (True, "")  # noqa: E731
    rc.run_morning(office, _fetch(FILES), ok, lambda r: None, now=_ist(6, 10, 30), repos=("good",))
    e = rc.run_morning(office, _fetch(FILES), lambda r: (False, "E boom"), lambda r: None, now=_ist(6, 10, 31),
                       repos=("good",))
    assert e["report"]["broke"] == ["good: tests fail (they passed yesterday): E boom"]
    assert rc.streak(office, now=_ist(8, 0, 31)) == 2
    assert "Days in a row: 2 of 5" in rc.latest(office, now=_ist(8, 0, 31))["text"]


def test_only_public_repos_are_checked():
    assert set(rc.REPOS) == {"trading-tools", "alpha-system", "notes-basic-signals", "polymarket-bots"}
