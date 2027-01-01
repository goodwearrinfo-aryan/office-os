import pytest
from office_os.agency.rollback import (
    record,
    advice,
    ask,
    press,
    pending,
    done,
    tool,
)


def test_record_keeps_50(office):
    # Record 51 versions, only the newest 50 should remain
    for i in range(51):
        commit = f"{i:040x}"  # 40 hex chars
        record(office, commit)
    # Read the versions file directly to count
    from office_os.agency.rollback import _read_versions
    versions = _read_versions(office)
    assert len(versions) == 50
    # The oldest (0) should be gone, newest (50) should be last
    assert versions[0]["commit"] == f"{1:040x}"
    assert versions[-1]["commit"] == f"{50:040x}"


def test_bad_commit_refused(office):
    # Too short (6 chars)
    with pytest.raises(ValueError, match="commit must be 7-40 lowercase hex characters"):
        record(office, "abcdef")
    # Too long (41 chars)
    with pytest.raises(ValueError, match="commit must be 7-40 lowercase hex characters"):
        record(office, "a" * 41)
    # Non-hex
    with pytest.raises(ValueError, match="commit must be 7-40 lowercase hex characters"):
        record(office, "g" * 7)
    # Uppercase
    with pytest.raises(ValueError, match="commit must be 7-40 lowercase hex characters"):
        record(office, "ABCDEF0")


def test_advice_skips_failed_and_now(office):
    # No versions -> empty advice
    assert advice(office) == {}
    # Add a version with failed > 0 (current)
    record(office, "a" * 7)
    from office_os.agency.rollback import _read_versions, _write_versions
    versions = _read_versions(office)
    versions[-1]["failed"] = 1
    _write_versions(office, versions)
    assert advice(office) == {}
    # Add a second version that passed, but current is failed -> still empty
    record(office, "b" * 7)
    versions = _read_versions(office)
    versions[-1]["failed"] = 1
    _write_versions(office, versions)
    assert advice(office) == {}
    # Now make current passed, but no earlier passed version that differs
    versions = _read_versions(office)
    versions[-1]["failed"] = 0
    _write_versions(office, versions)
    assert advice(office) == {}


def test_advice_returns_back_to_why(office):
    # Add two passed versions with different commits
    record(office, "a" * 7)  # older
    record(office, "b" * 7)  # newer (current)
    adv = advice(office)
    assert adv["now"] == "b" * 7
    assert adv["back_to"] == "a" * 7
    assert "passed tests and differs from current" in adv["why"]
    # Add a third passed version, advice should point to the newest earlier passed (b)
    record(office, "c" * 7)
    adv = advice(office)
    assert adv["now"] == "c" * 7
    assert adv["back_to"] == "b" * 7


def test_ask_no_good_version(office):
    # No versions
    with pytest.raises(ValueError, match="Nothing to go back to"):
        ask(office, 1000.0)
    # Current version failed
    record(office, "a" * 7)
    from office_os.agency.rollback import _read_versions, _write_versions
    versions = _read_versions(office)
    versions[-1]["failed"] = 1
    _write_versions(office, versions)
    with pytest.raises(ValueError, match="Nothing to go back to"):
        ask(office, 1000.0)
    # Only one passed version (no earlier)
    versions = _read_versions(office)
    versions[-1]["failed"] = 0
    _write_versions(office, versions)
    with pytest.raises(ValueError, match="Nothing to go back to"):
        ask(office, 1000.0)


def test_press_by_other_refused(office):
    # Setup a valid request
    record(office, "a" * 7)
    record(office, "b" * 7)
    req = ask(office, 1000.0)
    # Press by non-owner
    with pytest.raises(PermissionError, match="only the owner can press rollback"):
        press(office, req["id"], "not-owner", 1000.0)


def test_press_old_request_refused(office):
    record(office, "a" * 7)
    record(office, "b" * 7)
    req = ask(office, 1000.0)
    # Press after 15 minutes + 1 second
    with pytest.raises(ValueError, match="request is too old"):
        press(office, req["id"], "owner", 1000.0 + 15 * 60 + 1)


def test_pending_after_press(office):
    record(office, "a" * 7)
    record(office, "b" * 7)
    req = ask(office, 1000.0)
    # Before press, pending is None
    assert pending(office) is None
    # Press
    pressed = press(office, req["id"], "owner", 1000.0)
    assert pressed["state"] == "pressed"
    # Now pending returns the pressed request
    pend = pending(office)
    assert pend is not None
    assert pend["id"] == req["id"]
    assert pend["state"] == "pressed"


def test_done(office):
    record(office, "a" * 7)
    record(office, "b" * 7)
    req = ask(office, 1000.0)
    press(office, req["id"], "owner", 1000.0)
    # Mark done
    done_req = done(office, req["id"], True, 2000.0)
    assert done_req["state"] == "done"
    assert done_req["id"] == req["id"]
    # Pending should now be None
    assert pending(office) is None
    # Mark failed
    req2 = ask(office, 3000.0)
    press(office, req2["id"], "owner", 3000.0)
    failed_req = done(office, req2["id"], False, 4000.0)
    assert failed_req["state"] == "failed"


def test_pending_none_when_no_request(office):
    assert pending(office) is None
    # After a request is done, pending is None
    record(office, "a" * 7)
    record(office, "b" * 7)
    req = ask(office, 1000.0)
    press(office, req["id"], "owner", 1000.0)
    done(office, req["id"], True, 2000.0)
    assert pending(office) is None
