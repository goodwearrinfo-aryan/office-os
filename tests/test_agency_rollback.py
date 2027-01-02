from __future__ import annotations

import pytest

from office_os.agency.rollback import (
    record,
    advice,
    ask,
    press,
    pending,
    done,
    tool,
    _MAX_VERSIONS,
    _MAX_AGE_SECONDS,
    _read_versions,
    _write_versions,
)


def test_record_and_50_limit(office):
    now = 1_000_000.0
    for i in range(_MAX_VERSIONS + 1):
        commit = f"{i:040x}"  # 40 hex chars
        record(office, commit, now + i)
    versions = _read_versions(office)
    assert len(versions) == _MAX_VERSIONS
    # The oldest (i=0) should be gone, newest (i=50) should be last
    assert versions[0]["commit"] == f"{1:040x}"
    assert versions[-1]["commit"] == f"{_MAX_VERSIONS:040x}"


def test_bad_commit_refused(office):
    with pytest.raises(ValueError, match="commit must be 7-40 lower-case hex characters"):
        record(office, "abc", 1_000_000.0)
    with pytest.raises(ValueError, match="commit must be 7-40 lower-case hex characters"):
        record(office, "G" * 7, 1_000_000.0)  # non-hex
    with pytest.raises(ValueError, match="commit must be 7-40 lower-case hex characters"):
        record(office, "a" * 6, 1_000_000.0)  # too short
    with pytest.raises(ValueError, match="commit must be 7-40 lower-case hex characters"):
        record(office, "a" * 41, 1_000_000.0)  # too long


def test_advice_skips_failed_and_current(office):
    now = 1_000_000.0
    # No versions -> empty advice
    assert advice(office) == {}
    # Add a version that failed
    record(office, "a" * 40, now)
    versions = _read_versions(office)
    versions[0]["failed"] = 1
    _write_versions(office, versions)
    # Advice should be empty because the only version failed
    assert advice(office) == {}
    # Add a good version (failed=0)
    record(office, "b" * 40, now + 1)
    # Now advice should be empty because current is b (good) and earlier a failed
    assert advice(office) == {}
    # Add another good version (c)
    record(office, "c" * 40, now + 2)
    # Now current is c, earlier good version is b (failed=0). Advice should point to b.
    adv = advice(office)
    assert adv["now"] == "c" * 40
    assert adv["back_to"] == "b" * 40
    assert "passed tests" in adv["why"]


def test_ask_without_good_version_refused(office):
    now = 1_000_000.0
    # No versions
    with pytest.raises(ValueError, match="Nothing to go back to"):
        ask(office, now)
    # Only failed versions
    record(office, "a" * 40, now)
    versions = _read_versions(office)
    versions[0]["failed"] = 1
    _write_versions(office, versions)
    with pytest.raises(ValueError, match="Nothing to go back to"):
        ask(office, now + 1)


def test_press_by_other_name_refused(office):
    now = 1_000_000.0
    record(office, "a" * 40, now)
    record(office, "b" * 40, now + 1)
    req = ask(office, now + 2)
    with pytest.raises(PermissionError, match="Only the owner can press rollback"):
        press(office, req["id"], "not-owner", now + 3)


def test_old_request_refused(office):
    now = 1_000_000.0
    record(office, "a" * 40, now)
    record(office, "b" * 40, now + 1)
    req = ask(office, now + 2)
    old_now = now + 2 + _MAX_AGE_SECONDS + 1
    with pytest.raises(ValueError, match="Request is too old"):
        press(office, req["id"], "owner", old_now)


def test_press_not_waiting_refused(office):
    now = 1_000_000.0
    record(office, "a" * 40, now)
    record(office, "b" * 40, now + 1)
    req = ask(office, now + 2)
    pressed = press(office, req["id"], "owner", now + 3)
    assert pressed["state"] == "pressed"
    with pytest.raises(ValueError, match="Request is not waiting"):
        press(office, req["id"], "owner", now + 4)


def test_pending_after_press(office):
    now = 1_000_000.0
    record(office, "a" * 40, now)
    record(office, "b" * 40, now + 1)
    req = ask(office, now + 2)
    assert pending(office) is None
    press(office, req["id"], "owner", now + 3)
    p = pending(office)
    assert p is not None
    assert p["id"] == req["id"]
    assert p["state"] == "pressed"


def test_done_marks_state(office):
    now = 1_000_000.0
    record(office, "a" * 40, now)
    record(office, "b" * 40, now + 1)
    req = ask(office, now + 2)
    press(office, req["id"], "owner", now + 3)
    done_req = done(office, req["id"], True, now + 4)
    assert done_req["state"] == "done"
    assert done_req["ok"] is True
    assert pending(office) is None
    # Mark failed on a new request
    req2 = ask(office, now + 5)
    press(office, req2["id"], "owner", now + 6)
    failed_req = done(office, req2["id"], False, now + 7)
    assert failed_req["state"] == "failed"
    assert failed_req["ok"] is False


def test_pending_none_when_no_pressed(office):
    assert pending(office) is None
    now = 1_000_000.0
    record(office, "a" * 40, now)
    record(office, "b" * 40, now + 1)
    req = ask(office, now + 2)
    press(office, req["id"], "owner", now + 3)
    done(office, req["id"], True, now + 4)
    assert pending(office) is None


def test_tool_shows_current_back_to_and_state(office):
    now = 1_000_000.0
    # No versions
    t = tool(office)
    assert t["id"] == "rollback"
    assert t["name"] == "Go back"
    assert "Current: unknown" in t["line"]
    assert "Back to: none" in t["line"]
    assert "(none)" in t["line"]
    # Add versions
    record(office, "a" * 40, now)
    record(office, "b" * 40, now + 1)
    t = tool(office)
    assert "Current: bbbbbbb" in t["line"]  # first 7 chars of b*40
    assert "Back to: aaaaaaa" in t["line"]
    assert "(none)" in t["line"]  # no request yet
    # Create request
    req = ask(office, now + 2)
    t = tool(office)
    assert "waiting" in t["line"]
    # Press request
    press(office, req["id"], "owner", now + 3)
    t = tool(office)
    assert "pressed" in t["line"]
    # Mark done
    done(office, req["id"], True, now + 4)
    t = tool(office)
    assert "(none)" in t["line"]
