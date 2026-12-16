import hashlib
import sqlite3

import pytest

from office_os.brain import BrainReader, BrainUnavailable
from tests.conftest import make_brain_db


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_counts_and_tasks(office):
    br = BrainReader(office.brain_db, office.reports)
    assert br.task_counts() == {"QUEUED": 1, "IN_PROGRESS": 2, "DONE": 1, "FAILED": 2}
    assert [t["task_id"] for t in br.tasks(limit=2)] == ["t-queued", "t-running"]
    assert {t["task_id"] for t in br.tasks("FAILED")} == {"t-failed", "t-failed-old"}
    assert br.task("t-done")["title"] == "Write report"
    assert br.task("missing") is None


def test_bad_status_refused(office):
    with pytest.raises(ValueError):
        BrainReader(office.brain_db).tasks("DROP TABLE")


def test_events_payload_decoded(office):
    ev = BrainReader(office.brain_db).events(limit=5)
    assert ev[0]["agent"] == "brain" and ev[0]["payload"] == {"n": 1}
    assert [e["agent"] for e in BrainReader(office.brain_db).events("auditor")] == ["auditor"]


def test_stuck_locks_approvals_brief(office):
    br = BrainReader(office.brain_db, office.reports)
    assert [t["task_id"] for t in br.stuck_tasks(hours=6)] == ["t-stuck"]
    assert br.locks()[0]["owner"] == "sweeper"
    assert [a["summary"] for a in br.pending_approvals()] == ["Paper order on market X"]
    brief = br.latest_brief()
    assert brief["day"] == "2026-12-16" and "All quiet" in brief["text"]


def test_missing_db(tmp_path):
    with pytest.raises(BrainUnavailable):
        BrainReader(tmp_path / "nope.db").task_counts()


def test_brain_without_duet_reads_empty(tmp_path):
    db = make_brain_db(tmp_path / "b.db", duet=False)
    assert BrainReader(db).pending_approvals() == []


def test_reader_never_writes(office):
    before = digest(office.brain_db)
    br = BrainReader(office.brain_db, office.reports)
    br.task_counts(); br.tasks(); br.events(); br.locks(); br.pending_approvals()
    assert digest(office.brain_db) == before
    with br._conn() as conn:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM tasks")
