"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import pytest

app_notices = pytest.importorskip("office_os.app_notices")

WANTS = {"yes": True, "failed": True, "finished": False}


def pick(events, seen=(), hour=12, wants=WANTS):
    return app_notices.pick(events, set(seen), hour=hour, wants=wants)


ASK = {"kind": "yes", "ref": "check:7", "title": "Reply to a customer"}
FAIL = {"kind": "failed", "ref": "job:3", "title": "Read a photo"}
DONE = {"kind": "finished", "ref": "job:4", "title": "Bank match"}


def test_only_what_the_person_wants():
    out = pick([ASK, FAIL, DONE])
    assert [n["key"] for n in out] == ["yes:check:7", "failed:job:3"]
    assert out[0] == {"key": "yes:check:7", "title": "Office needs your yes", "body": "Reply to a customer",
                      "open": "#approvals"}
    assert out[1]["title"] == "A job failed" and out[1]["open"] == "#work"


def test_the_same_news_goes_out_once():
    assert pick([ASK], seen={"yes:check:7"}) == [] and len(pick([ASK, ASK])) == 1


def test_quiet_from_ten_at_night_to_eight():
    for hour in (22, 23, 0, 7):
        assert pick([ASK, FAIL], hour=hour) == []
    assert len(pick([ASK], hour=8)) == 1 and len(pick([ASK], hour=21)) == 1


def test_many_at_once_become_one():
    asks = [dict(ASK, ref=f"check:{n}") for n in range(5)]
    (one,) = pick(asks)
    assert one["title"] == "5 things need your yes" and one["open"] == "#approvals"
    assert sorted(one["keys"]) == [f"yes:check:{n}" for n in range(5)]


def test_no_private_words_on_a_lock_screen():
    (n,) = pick([dict(ASK, title="Pay 18,400 to a@example.com or +91 98765 43210 " + "x" * 200)])
    assert "@" not in n["body"] and "98765" not in n["body"] and len(n["body"]) <= 80
