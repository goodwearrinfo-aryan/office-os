import json
import time
from pathlib import Path

import pytest

from office_os.agency.audit import Audit


def test_record_and_read(tmp_path: Path) -> None:
    """Record one action and read it back via for_bot."""
    clock = iter([1_700_000_000.0, 1_700_000_001.0]).__next__
    audit = Audit(tmp_path / "audit.jsonl", clock=clock)

    audit.record("bot1", "deploy", "service-a", "ok")

    lines = audit.for_bot("bot1", since=0)
    assert len(lines) == 1
    rec = lines[0]
    assert rec["bot"] == "bot1"
    assert rec["action"] == "deploy"
    assert rec["target"] == "service-a"
    assert rec["result"] == "ok"
    assert rec["ts"] == 1_700_000_000.0
    assert "hash" not in rec
    assert "prev_hash" not in rec


def test_hide_tokens(tmp_path: Path) -> None:
    """Tokens in any field are replaced with [hidden] before writing."""
    clock = iter([1_700_000_000.0]).__next__
    audit = Audit(tmp_path / "audit.jsonl", clock=clock)

    audit.record(
        "nvapi-abc123",
        "ghp_secret push",
        "github_pat_token target",
        "hf_token result sk-private",
    )

    lines = audit.for_bot("[hidden]", since=0)
    assert len(lines) == 1
    rec = lines[0]
    assert rec["bot"] == "[hidden]"
    assert rec["action"] == "[hidden] push"
    assert rec["target"] == "[hidden] target"
    assert rec["result"] == "[hidden] result [hidden]"


def test_verify_edited_line(tmp_path: Path) -> None:
    """verify() detects a modified line and returns its 1-based index."""
    clock = iter([1_700_000_000.0, 1_700_000_001.0, 1_700_000_002.0]).__next__
    audit = Audit(tmp_path / "audit.jsonl", clock=clock)

    audit.record("bot1", "action1", "target1", "result1")
    audit.record("bot2", "action2", "target2", "result2")
    audit.record("bot3", "action3", "target3", "result3")

    # Edit line 2: change the result field
    path = tmp_path / "audit.jsonl"
    lines = path.read_text().splitlines()
    rec = json.loads(lines[1])
    rec["result"] = "tampered"
    lines[1] = json.dumps(rec, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n")

    res = audit.verify()
    assert res["ok"] is False
    assert res["first_bad_line"] == 2


def test_verify_removed_line(tmp_path: Path) -> None:
    """verify() detects a deleted line and returns the index of the gap."""
    clock = iter([1_700_000_000.0, 1_700_000_001.0, 1_700_000_002.0]).__next__
    audit = Audit(tmp_path / "audit.jsonl", clock=clock)

    audit.record("bot1", "action1", "target1", "result1")
    audit.record("bot2", "action2", "target2", "result2")
    audit.record("bot3", "action3", "target3", "result3")

    # Remove line 2 entirely
    path = tmp_path / "audit.jsonl"
    lines = path.read_text().splitlines()
    del lines[1]
    path.write_text("\n".join(lines) + "\n")

    res = audit.verify()
    assert res["ok"] is False
    assert res["first_bad_line"] == 2


def test_for_bot_since(tmp_path: Path) -> None:
    """for_bot(bot, since=N) returns only lines after index N for that bot."""
    clock = iter([
        1_700_000_000.0,  # line 1
        1_700_000_001.0,  # line 2
        1_700_000_002.0,  # line 3
        1_700_000_003.0,  # line 4
        1_700_000_004.0,  # line 5
    ]).__next__
    audit = Audit(tmp_path / "audit.jsonl", clock=clock)

    audit.record("botA", "a1", "t1", "r1")   # line 1
    audit.record("botB", "b1", "t2", "r2")   # line 2
    audit.record("botA", "a2", "t3", "r3")   # line 3
    audit.record("botA", "a3", "t4", "r4")   # line 4
    audit.record("botB", "b2", "t5", "r5")   # line 5

    # since=2 -> lines 3,4,5; only botA lines are 3 and 4
    lines = audit.for_bot("botA", since=2)
    assert len(lines) == 2
    assert lines[0]["action"] == "a2"
    assert lines[1]["action"] == "a3"

    # since=3 -> lines 4,5; only botA line is 4
    lines = audit.for_bot("botA", since=3)
    assert len(lines) == 1
    assert lines[0]["action"] == "a3"

    # since=0 -> all botA lines (1,3,4)
    lines = audit.for_bot("botA", since=0)
    assert len(lines) == 3
    assert [l["action"] for l in lines] == ["a1", "a2", "a3"]


def test_today_filters_by_day(tmp_path: Path) -> None:
    """today(now) returns only lines whose timestamp falls on that calendar day."""
    # Day 1: 2023-11-15 10:00 UTC = 1_700_042_400.0
    # Day 2: 2023-11-16 10:00 UTC = 1_700_128_800.0
    clock_vals = [
        1_700_042_400.0,  # line 1: day 1
        1_700_042_500.0,  # line 2: day 1
        1_700_128_800.0,  # line 3: day 2
        1_700_128_900.0,  # line 4: day 2
    ]
    clock = iter(clock_vals).__next__
    audit = Audit(tmp_path / "audit.jsonl", clock=clock)

    audit.record("bot1", "a1", "t1", "r1")
    audit.record("bot1", "a2", "t2", "r2")
    audit.record("bot1", "a3", "t3", "r3")
    audit.record("bot1", "a4", "t4", "r4")

    # Ask for day 1
    day1_lines = audit.today(now=1_700_042_400.0)
    assert len(day1_lines) == 2
    assert [l["action"] for l in day1_lines] == ["a1", "a2"]

    # Ask for day 2
    day2_lines = audit.today(now=1_700_128_800.0)
    assert len(day2_lines) == 2
    assert [l["action"] for l in day2_lines] == ["a3", "a4"]


def test_truncation_at_300_chars(tmp_path: Path) -> None:
    """All text fields are truncated to 300 characters before hashing."""
    clock = iter([1_700_000_000.0]).__next__
    audit = Audit(tmp_path / "audit.jsonl", clock=clock)

    long = "x" * 400
    audit.record(long, long, long, long)

    lines = audit.for_bot("x" * 300, since=0)
    assert len(lines) == 1
    rec = lines[0]
    assert len(rec["bot"]) == 300
    assert len(rec["action"]) == 300
    assert len(rec["target"]) == 300
    assert len(rec["result"]) == 300


def test_empty_file_verify_ok(tmp_path: Path) -> None:
    """verify() on missing or empty file returns ok=True."""
    audit = Audit(tmp_path / "missing.jsonl")
    assert audit.verify() == {"ok": True, "first_bad_line": None}

    # Empty file
    (tmp_path / "empty.jsonl").write_text("")
    audit2 = Audit(tmp_path / "empty.jsonl")
    assert audit2.verify() == {"ok": True, "first_bad_line": None}


def test_no_rewrite_or_delete_functions(tmp_path: Path) -> None:
    """Audit class has no method that rewrites or deletes lines."""
    audit = Audit(tmp_path / "audit.jsonl")
    methods = [m for m in dir(audit) if not m.startswith("_")]
    forbidden = {"rewrite", "delete", "remove", "truncate", "clear", "purge"}
    assert not any(f in m.lower() for m in methods for f in forbidden)
