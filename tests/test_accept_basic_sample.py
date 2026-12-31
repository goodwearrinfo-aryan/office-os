"""Basic Office: the sample office a stranger sees first. Fixed; skipped until it's written."""
import json
import re

import pytest

sample = pytest.importorskip("office_os.basic.sample")
LOOP = 60


def agents(b):
    return [a for g in b["groups"] for a in g["agents"]]


def test_same_second_same_office_and_it_loops():
    for t in (0, 7.5, 31, 59):
        a, b = sample.board(t), sample.board(t + LOOP)
        assert a == sample.board(t) and a["at"] == t and a["sample"] is True and a["title"] == "Sample office"
        assert [x["state"] for x in agents(a)] == [x["state"] for x in agents(b)]
    json.dumps(sample.board(3))


def test_three_groups_and_real_looking_agents():
    for t in range(0, LOOP):
        b = sample.board(t)
        assert len(b["groups"]) == 3 and 7 <= len(agents(b)) <= 10
        ids = [a["id"] for a in agents(b)]
        assert len(set(ids)) == len(ids)
        for a in agents(b):
            assert set(a) == {"id", "name", "state", "task", "since", "lines", "question"}
            assert a["state"] in ("working", "waiting", "idle", "failed")
            assert a["since"] <= t and len(a["lines"]) <= 4 and all(len(x) <= 80 for x in a["lines"])
            assert bool(a["question"]) == (a["state"] == "waiting")
            assert a["task"] or a["state"] == "idle"
        assert len(b["log"]) <= 8 and [x["at"] for x in b["log"]] == sorted((x["at"] for x in b["log"]), reverse=True)


def test_it_is_never_dull():
    seen, moved, last, still = set(), 0, None, 0
    for t in range(0, LOOP):
        b = sample.board(t)
        states = [a["state"] for a in agents(b)]
        assert states.count("working") >= 2
        seen |= set(states)
        now = json.dumps([[a["state"], a["lines"]] for a in agents(b)])
        still = still + 1 if now == last else 0
        assert still < 4, f"nothing moved for 4 seconds at {t}"
        last = now
        home = {a["id"]: g["name"] for g in b["groups"] for a in g["agents"]}
        for h in b["handovers"]:
            moved += 1
            assert home[h["from"]] != home[h["to"]] and h["task"]
    assert seen == {"working", "waiting", "idle", "failed"} and moved >= 3


def test_words_suit_any_reader():
    words = " ".join(json.dumps(sample.board(t), ensure_ascii=False) for t in range(LOOP))
    assert not re.search(r"\bcrew\b|₹|\bGST\b|Claude|OpenAI|NVIDIA|http|@|Lorem", words, re.I)
