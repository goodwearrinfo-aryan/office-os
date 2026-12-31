"""Tests for job_schedule."""
from __future__ import annotations

import pytest
from datetime import datetime, timezone

from office_os.agency.job_schedule import add, due, queue_due, remove, listing


def test_add_and_list(office):
    """add then listing checks name and when present."""
    add(office, "mow", "daily 09:00", "schedule", "Mow lawn", {})
    items = listing(office)
    assert len(items) == 1
    assert items[0]["name"] == "mow"
    assert items[0]["when"] == "daily 09:00"
    assert items[0]["kind"] == "schedule"
    assert items[0]["title"] == "Mow lawn"
    assert items[0]["inputs"] == {}
    assert items[0]["last_run"] == 0


def test_due_returns_and_marks(office):
    """due returns schedules and sets last_run to now."""
    # 2024-01-01 09:01 IST = 2024-01-01 03:31 UTC
    now = 1704079860.0
    add(office, "mow", "daily 09:00", "schedule", "Mow lawn", {"area": "garden"})
    due_list = due(office, now)
    assert len(due_list) == 1
    assert due_list[0]["title"] == "Mow lawn"
    assert due_list[0]["inputs"] == {"area": "garden"}
    # after due, last_run should be now
    items = listing(office)
    assert items[0]["last_run"] == now


def test_queue_due_calls_add_job_once(office):
    """queue_due with fixed clock calls add_job once per schedule."""
    add_calls: list = []

    def fake_add_job(kind, title, inputs, ref):
        add_calls.append((kind, title, inputs, ref))

    # 2024-01-01 09:01 IST
    now = 1704079860.0
    add(office, "mow", "daily 09:00", "schedule", "Mow lawn", {"area": "garden"})
    queue_due(office, now, fake_add_job)
    assert len(add_calls) == 1
    kind, title, inputs, ref = add_calls[0]
    assert kind == "schedule"
    assert title == "Mow lawn"
    assert inputs == {"area": "garden"}
    assert ref == "sched:mow:2024-01-01"


def test_queue_due_idempotent_on_rerun(office):
    """queue_due called twice with same time does not call add_job twice."""
    add_calls: list = []

    def fake_add_job(kind, title, inputs, ref):
        add_calls.append((kind, title, inputs, ref))

    now = 1704079860.0
    add(office, "mow", "daily 09:00", "schedule", "Mow lawn", {})
    queue_due(office, now, fake_add_job)
    queue_due(office, now, fake_add_job)
    assert len(add_calls) == 1


def test_remove_deletes_entry(office):
    """remove then listing shows name absent."""
    add(office, "mow", "daily 09:00", "schedule", "Mow lawn", {})
    remove(office, "mow")
    items = listing(office)
    assert len(items) == 0


def test_missed_while_sleeping_runs_once(office):
    """simulate sleep then due finds the schedule due once."""
    add(office, "mow", "daily 09:00", "schedule", "Mow lawn", {})
    # first due should fire (09:01 on day 1)
    now1 = 1704079860.0  # 2024-01-01 09:01 IST
    due_list = due(office, now1)
    assert len(due_list) == 1
    # second call with same now should not fire again because last_run was set
    due_list = due(office, now1)
    assert len(due_list) == 0


def test_due_past_runs_again(office):
    """schedule runs again after next scheduled time passes."""
    add(office, "mow", "daily 09:00", "schedule", "Mow lawn", {})
    # day 1 09:01
    now1 = 1704079860.0
    due_list = due(office, now1)
    assert len(due_list) == 1
    # day 2 09:01 (86400 seconds later)
    now2 = now1 + 86400
    due_list = due(office, now2)
    assert len(due_list) == 1
    # day 2 same time again - should not fire
    due_list = due(office, now2)
    assert len(due_list) == 0


def test_remove_non_existent_does_not_error(office):
    """remove of non-existent name does not error."""
    remove(office, "ghost")
    # should not raise


def test_listing_returns_empty_when_no_schedules(office):
    """listing returns empty list when no schedules exist."""
    items = listing(office)
    assert items == []


def test_edge_time_missed_while_asleep(office):
    """simulate sleep skipping over multiple run times, runs once."""
    add(office, "mow", "daily 09:00", "schedule", "Mow lawn", {})
    # Office starts on day 1 09:01 - first run
    now1 = 1704079860.0
    due_list = due(office, now1)
    assert len(due_list) == 1
    # Office sleeps, wakes on day 4 09:01 (3 days missed)
    now4 = now1 + 3 * 86400
    due_list = due(office, now4)
    # Should run once for the missed period, not 3 times
    assert len(due_list) == 1
    # Immediately after, should not run again
    due_list = due(office, now4)
    assert len(due_list) == 0
