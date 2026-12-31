"""Basic Office approvals: an agent asks, a person says yes or no. Fixed; skipped until it's written."""
import json

import pytest

asks = pytest.importorskip("office_os.basic.asks")
events = pytest.importorskip("office_os.basic.events")


def state(folder, name, now):
    return {a["name"]: a for g in events.board(folder, now=now)["groups"] for a in g["agents"]}[name]


def test_ask_then_yes(tmp_path):
    i = asks.ask(tmp_path, "Scout", "Send the mail?", now=1.0)
    assert asks.waiting(tmp_path) == [{"id": i, "agent": "Scout", "question": "Send the mail?", "at": 1.0}]
    assert state(tmp_path, "Scout", 1.5)["state"] == "waiting" and state(tmp_path, "Scout", 1.5)["question"] == "Send the mail?"
    assert asks.answered(tmp_path, i) is None
    asks.answer(tmp_path, i, True, now=2.0)
    assert asks.answered(tmp_path, i) is True and asks.waiting(tmp_path) == []
    a = state(tmp_path, "Scout", 2.5)
    assert a["state"] == "working" and a["lines"][-1] == "You said yes"


def test_no_is_a_no_and_one_answer_only(tmp_path):
    i = asks.ask(tmp_path, "Scout", "Delete it?", now=1.0)
    asks.answer(tmp_path, i, False, now=2.0)
    assert asks.answered(tmp_path, i) is False and state(tmp_path, "Scout", 3.0)["lines"][-1] == "You said no"
    with pytest.raises(ValueError):
        asks.answer(tmp_path, i, True)
    assert asks.answered(tmp_path, i) is False
    with pytest.raises(KeyError):
        asks.answer(tmp_path, "nope", True)
    for bad in ("yes", 1, None):
        with pytest.raises(ValueError):
            asks.answer(tmp_path, asks.ask(tmp_path, "Rex", "Go?"), bad)
    with pytest.raises(ValueError):
        asks.ask(tmp_path, "Scout", "  ")


def test_waiting_for_the_answer(tmp_path):
    i, t = asks.ask(tmp_path, "Scout", "Go?"), [0.0]

    def sleep(s):
        t[0] += s
        if t[0] > 3:
            asks.answer(tmp_path, i, True)
    assert asks.wait(tmp_path, i, sleep=sleep, clock=lambda: t[0]) is True and t[0] < 6
    j, t2 = asks.ask(tmp_path, "Rex", "Go?"), [0.0]
    assert asks.wait(tmp_path, j, timeout=5, sleep=lambda s: t2.__setitem__(0, t2[0] + s), clock=lambda: t2[0]) is None
    assert [w["id"] for w in asks.waiting(tmp_path)] == [j], "no answer is never a yes, and the question stays"


def test_ids_and_bad_lines(tmp_path):
    ids = {asks.ask(tmp_path, "A", "Same?", now=1.0) for _ in range(20)}
    assert len(ids) == 20 and all(len(i) >= 8 and i.isalnum() for i in ids)
    with open(tmp_path / asks.FILE, "a", encoding="utf-8") as f:
        f.write("not json\n[1]\n")
    assert len(asks.waiting(tmp_path)) == 20
    k = asks.ask(tmp_path, "B", "Use sk-abcdefghijklmnopqrstuvwx\nnow? " + "x" * 300)
    w = [x for x in asks.waiting(tmp_path) if x["id"] == k][0]["question"]
    assert "sk-abc" not in json.dumps(w) and "\n" not in w and len(w) <= 200
