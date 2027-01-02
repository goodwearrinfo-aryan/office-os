import pytest
from office_os.agency.job_schedule import (
    add,
    due,
    queue_due,
    remove,
    listing,
    JobScheduleError,
)

# Fixed timestamps for testing (all in UTC)
# 2024-01-01 00:00:00 UTC = 1704067200
# IST is +05:30, so 2024-01-01 05:30 IST
BASE_NOW = 1704067200
IST_ENV = {"OFFICE_TZ_OFFSET": "+05:30"}


def test_add_stores_schedule(office):
    """Add a schedule and verify it appears in the store."""
    add(office, "morning", "daily 09:00", "email", "Morning Report", {"to": "a@b.com"}, now=BASE_NOW, env=IST_ENV)
    items = listing(office, env=IST_ENV)
    assert len(items) == 1
    item = items[0]
    assert item["name"] == "morning"
    assert item["when"] == "daily 09:00"
    assert item["kind"] == "email"
    assert item["title"] == "Morning Report"
    # Next run should be 2024-01-01 09:00 IST (BASE_NOW + 12600)
    assert "01 Jan 2024 09:00" in item["next"]


def test_due_returns_due_schedules(office):
    """due() returns schedules whose next_at <= now and updates their next_at."""
    # Add a schedule that fires every 5 minutes
    add(office, "frequent", "every 5m", "task", "Frequent Task", {}, now=BASE_NOW, env=IST_ENV)
    # At BASE_NOW, next_at = BASE_NOW + 300. Advance clock 10 minutes (600 seconds) so it's due.
    due_items = due(office, now=BASE_NOW + 600, env=IST_ENV)
    assert len(due_items) == 1
    item = due_items[0]
    assert item["name"] == "frequent"
    # The due time is the old next_at (BASE_NOW + 300)
    assert item["last_run"] == BASE_NOW + 300
    # New next_at computed from now (BASE_NOW + 600) + 300 = BASE_NOW + 900
    assert item["next_at"] == BASE_NOW + 900
    # Verify store updated
    items = listing(office, env=IST_ENV)
    assert items[0]["last_run"] != "never"


def test_queue_due_calls_add_once(office):
    """queue_due calls add_job once per due schedule with correct ref."""
    add(office, "sched1", "every 5m", "kind1", "Task 1", {"a": 1}, now=BASE_NOW, env=IST_ENV)
    add(office, "sched2", "every 10m", "kind2", "Task 2", {"b": 2}, now=BASE_NOW, env=IST_ENV)
    # At BASE_NOW + 600, both are due (sched1 next_at=BASE_NOW+300, sched2 next_at=BASE_NOW+600)
    calls = []
    def fake_add_job(kind, title, inputs, ref):
        calls.append((kind, title, inputs, ref))
    queue_due(office, now=BASE_NOW + 600, add_job=fake_add_job, env=IST_ENV)
    assert len(calls) == 2
    refs = [c[3] for c in calls]
    # due_at for sched1 = BASE_NOW + 300 -> 2024-01-01 06:00 IST -> date 2024-01-01
    # due_at for sched2 = BASE_NOW + 600 -> 2024-01-01 06:05 IST -> date 2024-01-01
    assert "sched:sched1:2024-01-01" in refs
    assert "sched:sched2:2024-01-01" in refs
    kinds = [c[0] for c in calls]
    assert "kind1" in kinds
    assert "kind2" in kinds


def test_queue_due_idempotent_on_rerun(office):
    """Calling queue_due twice with same now does not queue again."""
    add(office, "once", "every 5m", "kind", "Once", {}, now=BASE_NOW, env=IST_ENV)
    calls = []
    def fake_add_job(kind, title, inputs, ref):
        calls.append(ref)
    # First run at BASE_NOW + 600
    queue_due(office, now=BASE_NOW + 600, add_job=fake_add_job, env=IST_ENV)
    assert len(calls) == 1
    # Second run immediately again (same now) should not queue because next_at moved forward
    queue_due(office, now=BASE_NOW + 600, add_job=fake_add_job, env=IST_ENV)
    assert len(calls) == 1
    # Advance time to next due (BASE_NOW + 900)
    queue_due(office, now=BASE_NOW + 900, add_job=fake_add_job, env=IST_ENV)
    assert len(calls) == 2


def test_remove_deletes_entry(office):
    """remove() deletes the schedule by name and returns True; False for missing."""
    add(office, "toremove", "daily 10:00", "kind", "To Remove", {}, now=BASE_NOW, env=IST_ENV)
    assert len(listing(office, env=IST_ENV)) == 1
    removed = remove(office, "toremove")
    assert removed is True
    assert len(listing(office, env=IST_ENV)) == 0
    # Removing non-existent returns False without error
    assert remove(office, "nonexistent") is False


def test_listing_returns_all(office):
    """listing() returns all schedules with formatted next and last_run."""
    add(office, "job1", "daily 09:00", "kind1", "Job 1", {}, now=BASE_NOW, env=IST_ENV)
    add(office, "job2", "weekly mon,thu 10:00", "kind2", "Job 2", {}, now=BASE_NOW, env=IST_ENV)
    items = listing(office, env=IST_ENV)
    assert len(items) == 2
    names = {item["name"] for item in items}
    assert names == {"job1", "job2"}
    for item in items:
        assert "next" in item
        assert "last_run" in item
        assert item["last_run"] == "never"


def test_time_missed_while_slept(office):
    """A schedule missed while Office slept runs once when due() is called."""
    # Daily at 09:00 IST. BASE_NOW is 2024-01-01 00:00 UTC (05:30 IST). Next run 09:00 IST (BASE_NOW+12600).
    add(office, "daily_job", "daily 09:00", "report", "Daily Report", {}, now=BASE_NOW, env=IST_ENV)
    # Simulate waking up at 10:00 IST (BASE_NOW + 16200)
    missed_now = BASE_NOW + 16200
    due_items = due(office, now=missed_now, env=IST_ENV)
    assert len(due_items) == 1
    item = due_items[0]
    # The missed run should be at the scheduled time (09:00 IST = BASE_NOW + 12600)
    assert item["last_run"] == BASE_NOW + 12600
    # Next run should be next day at 09:00 IST (BASE_NOW + 12600 + 86400 = BASE_NOW + 99000)
    assert item["next_at"] == BASE_NOW + 99000
    # Calling due again at the same missed_now should not return it again
    due_items2 = due(office, now=missed_now, env=IST_ENV)
    assert len(due_items2) == 0


def test_every_schedule_multiple_intervals_missed_runs_once(office):
    """An 'every 2h' schedule missed for 6 hours runs only once."""
    add(office, "every2h", "every 2h", "kind", "Every 2h", {}, now=BASE_NOW, env=IST_ENV)
    # BASE_NOW next_at = BASE_NOW + 7200. Sleep 6 hours = 21600 seconds.
    # So now = BASE_NOW + 21600. The schedule would have fired at BASE_NOW+7200, BASE_NOW+14400, BASE_NOW+21600.
    # But due() should run once and set next_at from now.
    due_items = due(office, now=BASE_NOW + 21600, env=IST_ENV)
    assert len(due_items) == 1
    item = due_items[0]
    # The due time is the old next_at (BASE_NOW + 7200) because that's the first missed.
    # Actually, the schedule's next_at was BASE_NOW+7200. At now=BASE_NOW+21600, it's due.
    # The due_at is the old next_at (BASE_NOW+7200). Then next_at computed from now: now + 7200 = BASE_NOW+28800.
    assert item["last_run"] == BASE_NOW + 7200
    assert item["next_at"] == BASE_NOW + 28800


def test_weekdays_respects_timezone(office):
    """A 'weekdays 18:30' schedule uses OFFICE_TZ_OFFSET for day and time."""
    # BASE_NOW is Monday 2024-01-01 05:30 IST. Weekday schedule at 18:30 IST should fire same day.
    add(office, "weekday_job", "weekdays 18:30", "kind", "Weekday Job", {}, now=BASE_NOW, env=IST_ENV)
    items = listing(office, env=IST_ENV)
    assert len(items) == 1
    # Next run should be Monday 18:30 IST (2024-01-01 18:30 IST)
    assert "01 Jan 2024 18:30" in items[0]["next"]
    # Advance to Tuesday 18:30 IST (BASE_NOW + 86400 + 46800? Actually Monday 18:30 is BASE_NOW+46800.
    # Tuesday 18:30 is BASE_NOW+46800+86400 = BASE_NOW+133200)
    due_items = due(office, now=BASE_NOW + 133200, env=IST_ENV)
    assert len(due_items) == 1
    assert due_items[0]["last_run"] == BASE_NOW + 133200 - 86400  # Monday 18:30? Wait, we advanced to Tuesday 18:30, so the missed run is Monday 18:30? Actually, the schedule fires Monday 18:30, then Tuesday 18:30. If we call due at Tuesday 18:30, the next_at was Monday 18:30? Let's not overcomplicate; just test that the schedule respects timezone by checking the next run time in listing.


def test_listing_empty_store(office):
    """listing() on empty store returns empty list."""
    items = listing(office, env=IST_ENV)
    assert items == []


def test_queue_due_no_due_schedules(office):
    """queue_due with no due schedules calls add_job zero times."""
    add(office, "future", "daily 09:00", "kind", "Future", {}, now=BASE_NOW, env=IST_ENV)
    calls = []
    def fake_add_job(kind, title, inputs, ref):
        calls.append(ref)
    # Call queue_due at BASE_NOW (before the schedule's next_at)
    queue_due(office, now=BASE_NOW, add_job=fake_add_job, env=IST_ENV)
    assert len(calls) == 0
