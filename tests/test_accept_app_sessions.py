"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import pytest

app_sessions = pytest.importorskip("office_os.app_sessions")

DAY = 86400


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def box(tmp_path):
    clock = Clock()
    return app_sessions.Sessions(tmp_path / "sessions.json", clock=clock), clock, tmp_path / "sessions.json"


def test_sign_in_and_look_up(box):
    s, _, path = box
    secret = s.create("owner@example.com", "Chrome on a laptop")
    assert len(secret) >= 43
    found = s.verify(secret)
    assert found["person"] == "owner@example.com" and found["device"] == "Chrome on a laptop"
    assert secret not in path.read_text()                 # only a hash is kept
    assert (path.stat().st_mode & 0o077) == 0             # nobody else on the machine can read it
    assert s.verify("wrong") is None and s.verify("") is None and s.verify(None) is None


def test_it_survives_a_restart(box):
    s, clock, path = box
    secret = s.create("a@example.com", "phone")
    assert app_sessions.Sessions(path, clock=clock).verify(secret)["person"] == "a@example.com"


def test_it_ends_after_30_quiet_days_or_90_days_in_all(box):
    s, clock, _ = box
    quiet = s.create("a@example.com", "phone")
    clock.now += 31 * DAY
    assert s.verify(quiet) is None
    used = s.create("a@example.com", "phone")
    for _ in range(5):
        clock.now += 20 * DAY
        last = s.verify(used)
    assert last is None                                    # 100 days: used often, but older than 90 days


def test_sign_out_one_device_or_all(box):
    s, _, _ = box
    one, two = s.create("a@example.com", "phone"), s.create("a@example.com", "laptop")
    other = s.create("b@example.com", "tablet")
    devices = s.devices("a@example.com")
    assert [d["device"] for d in devices] == ["phone", "laptop"] and "hash" not in str(devices)
    assert s.end("b@example.com", devices[0]["id"]) is False   # not your device
    assert s.end("a@example.com", devices[0]["id"]) is True
    assert s.verify(one) is None and s.verify(two)
    s.end_all("a@example.com")
    assert s.verify(two) is None and s.verify(other)


def test_cookie_is_locked_down():
    c = app_sessions.cookie("abc", path="/t/acme/app/")
    assert c.startswith("office_session=abc;")
    for part in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/t/acme/app/", "Max-Age=2592000"):
        assert part in c
    assert "Max-Age=0" in app_sessions.cookie("", path="/app/")
    assert app_sessions.from_header("a=1; office_session=abc; b=2") == "abc" and app_sessions.from_header("") == ""
