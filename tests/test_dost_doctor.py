import pytest
import io
import json
import time

from office_os import api, dost, dost_api, dost_brief, dost_doctor, dost_routines

NOW = time.time()


def by_name(result):
    return {c["name"]: c for c in result["checks"]}


def test_fresh_install_warns_with_next_steps(office, tmp_path):
    r = dost_doctor.run(office, now=NOW, env={"HOME": str(tmp_path)}, home=tmp_path)
    c = by_name(r)
    assert r["ok"] is True
    assert c["dost_db"]["level"] == "ok"
    assert c["nim_key"]["level"] == "warn" and "NVIDIA_API_KEY" in c["nim_key"]["fix"]
    assert c["time_zone"]["level"] == "warn" and "Asia/Kolkata" in c["time_zone"]["fix"]
    assert c["quiet_hours"]["detail"] == "22:00 to 9:00"
    assert c["timer"]["level"] == "warn" and "checkin-plist" in c["timer"]["fix"]
    assert c["outbox"]["level"] == "ok" and c["schedules"]["level"] == "ok"
    assert c["browser"]["level"] == "warn"
    text = dost_doctor.render(r)
    assert text.splitlines()[0].startswith("ok   dost_db") and "-> set NVIDIA_API_KEY" in text


def test_all_set(office, tmp_path):
    env = {"HOME": str(tmp_path), "NVIDIA_API_KEY": "k" * 20, "OFFICE_DOST_TZ": "Asia/Kolkata",
           "OFFICE_DOST_QUIET": "off", "OFFICE_BROWSER_ALLOWED_HOSTS": "example.com"}
    dost_brief.checkin(office, now=NOW - 600, env=env)
    c = by_name(dost_doctor.run(office, now=NOW, env=env, home=tmp_path))
    assert c["nim_key"]["level"] == c["time_zone"]["level"] == c["timer"]["level"] == "ok"
    assert c["quiet_hours"]["detail"] == "none"
    assert c["timer"]["detail"].startswith("last check-in 10 minutes ago")


def test_problems_are_named(office, tmp_path):
    t = dost.create(office, "x", now=NOW - 3 * 86400)
    dost.block(office, t["id"], "a", now=NOW - 3 * 86400)
    plist = tmp_path / "Library" / "LaunchAgents" / dost_doctor.PLIST
    plist.parent.mkdir(parents=True)
    plist.write_text("<plist/>")
    r = dost_routines.add_routine(office, "Broken", "every 1h", "x", to_brain=True, category="Not A Word!",
                                  now=NOW - 7200)
    dost_routines.run_due(office, now=NOW - 3600)
    env = {"HOME": str(tmp_path), "OFFICE_DOST_TZ": "Nowhere/City", "OFFICE_DOST_QUIET": "99"}
    res = dost_doctor.run(office, now=NOW, env=env, home=tmp_path)
    c = by_name(res)
    assert res["ok"] is False
    assert c["time_zone"]["level"] == "fail" and c["quiet_hours"]["level"] == "fail"
    assert c["timer"]["level"] == "warn" and c["timer"]["fix"].startswith("launchctl load")
    assert c["outbox"]["level"] == "warn" and "hours ago" in c["outbox"]["detail"]
    assert c["schedules"]["level"] == "warn" and "Broken" in c["schedules"]["detail"]
    assert r["id"]


def test_surfaces(office):
    st, r = api.route(office, "GET", "/api/dost/doctor", {}, None)
    assert st == 200 and {c["name"] for c in r["checks"]} >= {"dost_db", "timer", "browser"}
    out = io.StringIO()
    code = dost_api.cli(office, ["doctor", "--json"], out)
    assert code in (0, 1) and json.loads(out.getvalue())["checks"]


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
