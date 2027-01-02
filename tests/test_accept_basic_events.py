"""Basic Office: your own agents, kept in one small file. Fixed; skipped until it's written."""
import json
import threading

import pytest

events = pytest.importorskip("office_os.basic.events")


def agents(b):
    return {a["name"]: a for g in b["groups"] for a in g["agents"]}


def test_an_empty_folder_is_an_empty_board(tmp_path):
    b = events.board(tmp_path / "none", now=5.0)
    assert (b["groups"], b["handovers"], b["log"], b["sample"], b["at"]) == ([], [], [], False, 5.0)
    assert b["title"] == "Your agents"


def test_what_an_agent_says_is_what_the_board_shows(tmp_path):
    events.add(tmp_path, "Scout", "working", task="Read the docs", line="Page 1", now=10.0)
    events.add(tmp_path, "Scout", "working", line="Page 2", now=12.0)
    events.add(tmp_path, "Rex", "waiting", task="Send mail", question="Send it?", group="Outreach", now=13.0)
    b = events.board(tmp_path, now=14.0)
    a = agents(b)["Scout"]
    assert (a["state"], a["task"], a["lines"], a["since"], a["question"]) == ("working", "Read the docs", ["Page 1", "Page 2"], 10.0, "")
    assert agents(b)["Rex"]["question"] == "Send it?" and [g["name"] for g in b["groups"]] == ["Your agents", "Outreach"]
    for i in range(9):
        events.add(tmp_path, "Scout", "working", line=f"More {i} " + "x" * 200, now=15.0 + i)
    a = agents(events.board(tmp_path, now=30.0))["Scout"]
    assert len(a["lines"]) == 4 and all(len(x) <= 80 for x in a["lines"]) and a["lines"][-1].startswith("More 8")


def test_a_handover_shows_for_five_seconds(tmp_path):
    events.add(tmp_path, "Ada", "idle", task="Prices", to="Ben", now=10.0)
    events.add(tmp_path, "Ben", "working", task="Prices", now=10.5)
    b = events.board(tmp_path, now=12.0)
    ids = {n: a["id"] for n, a in agents(b).items()}
    assert b["handovers"] == [{"from": ids["Ada"], "to": ids["Ben"], "task": "Prices"}]
    assert events.board(tmp_path, now=16.0)["handovers"] == []
    assert "Ada handed Prices to Ben" in [x["text"] for x in b["log"]]


def test_a_silent_agent_is_not_shown_as_busy(tmp_path):
    events.add(tmp_path, "Scout", "working", task="Read", now=0.0)
    a = agents(events.board(tmp_path, now=901.0))["Scout"]
    assert a["state"] == "idle" and a["lines"][-1] == "Not seen for 15 minutes"


def test_bad_input(tmp_path):
    with pytest.raises(ValueError):
        events.add(tmp_path, "Scout", "flying")
    with pytest.raises(ValueError):
        events.add(tmp_path, "  ", "working")
    events.add(tmp_path, "Scout", "working", line="key sk-abcdefghijklmnopqrstuvwx and\nnew line", now=1.0)
    with open(tmp_path / events.FILE, "a", encoding="utf-8") as f:
        f.write("not json\n[1]\n")
    text = json.dumps(events.board(tmp_path, now=2.0))
    assert "sk-abc" not in text and "[hidden]" in text and "\\n" not in text


def test_two_agents_writing_at_once_and_a_small_file(tmp_path):
    def many(n):
        for i in range(60):
            events.add(tmp_path, n, "working", line=str(i), now=float(i))
    ts = [threading.Thread(target=many, args=(n,)) for n in ("A", "B", "C")]
    [t.start() for t in ts], [t.join() for t in ts]
    b = events.board(tmp_path, now=60.0)
    assert {a["lines"][-1] for a in agents(b).values()} == {"59"}
    for i in range(events.KEEP * 2 + 10):
        events.add(tmp_path, "D", "working", line="x", now=61.0)
    assert len((tmp_path / events.FILE).read_text().splitlines()) <= events.KEEP * 2
