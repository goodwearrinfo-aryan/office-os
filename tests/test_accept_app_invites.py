"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import pytest

app_invites = pytest.importorskip("office_os.app_invites")


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def box(tmp_path):
    clock = Clock()
    return app_invites.Invites(tmp_path / "invites.json", clock=clock), clock, tmp_path / "invites.json"


def test_an_invite_works_once(box):
    inv, _, path = box
    code = inv.create("teammate@example.com", "operator", by="owner@example.com")
    assert len(code) >= 22 and code not in path.read_text() and (path.stat().st_mode & 0o077) == 0
    assert inv.use(code) == {"person": "teammate@example.com", "role": "operator"}
    assert inv.use(code) is None


def test_it_ends_after_two_days(box):
    inv, clock, _ = box
    code = inv.create("a@example.com", "viewer", by="owner@example.com")
    clock.now += 48 * 3600
    assert inv.use(code) is None


def test_nobody_is_invited_as_admin(box):
    inv, _, _ = box
    for role in ("admin", "owner", "", "boss"):
        with pytest.raises(ValueError):
            inv.create("a@example.com", role, by="owner@example.com")
    with pytest.raises(ValueError):
        inv.create("not an email", "viewer", by="owner@example.com")


def test_the_owner_can_take_it_back(box):
    inv, _, _ = box
    code = inv.create("a@example.com", "viewer", by="owner@example.com")
    (row,) = inv.waiting()
    assert row["person"] == "a@example.com" and row["role"] == "viewer" and code not in str(row)
    assert inv.cancel(row["id"]) is True and inv.cancel(row["id"]) is False
    assert inv.use(code) is None and inv.waiting() == []


def test_a_new_invite_replaces_the_old_one(box):
    inv, _, _ = box
    old = inv.create("a@example.com", "viewer", by="owner@example.com")
    new = inv.create("a@example.com", "approver", by="owner@example.com")
    assert inv.use(old) is None and inv.use(new)["role"] == "approver"


def test_guessing_is_locked_out(box):
    inv, clock, _ = box
    code = inv.create("a@example.com", "viewer", by="owner@example.com")
    for _ in range(10):
        assert inv.use("guess") is None
    assert inv.use(code) is None               # locked for 15 minutes after 10 wrong codes
    clock.now += 15 * 60 + 1
    assert inv.use(code)["person"] == "a@example.com"
