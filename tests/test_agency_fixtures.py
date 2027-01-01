"""Tests for office_os.agency.fixtures."""
from __future__ import annotations

import json
import pytest

from office_os.agency.fixtures import (
    shape,
    fake,
    save_shape,
    load_shape,
    _made_up_words,
    _fake_text,
)


def test_shape_keeps_only_names_and_counts() -> None:
    jobs = [
        {
            "id": 1,
            "title": "Upgrade the thing",
            "goal": "make it faster",
            "status": "queued",
            "tier": "hard",
            "kind": "upgrade",
            "size": 5,
            "email": "user@example.com",
            "key": "secret-key-123",
            "link": "http://example.com",
        },
        {
            "id": 2,
            "title": "Watch the page",
            "goal": "detect changes",
            "status": "running",
            "tier": "fast",
            "kind": "watch",
            "size": 10,
        },
    ]
    sh = shape(jobs)

    # Check structure
    assert set(sh.keys()) == {"fields", "kinds", "statuses", "tiers", "sizes"}
    # Fields should have type names, not values
    assert sh["fields"]["id"] == "int"
    assert sh["fields"]["title"] == "str"
    assert sh["fields"]["goal"] == "str"
    assert sh["fields"]["status"] == "str"
    assert sh["fields"]["tier"] == "str"
    assert sh["fields"]["kind"] == "str"
    assert sh["fields"]["size"] == "int"
    assert sh["fields"]["email"] == "str"
    assert sh["fields"]["key"] == "str"
    assert sh["fields"]["link"] == "str"
    # Counts
    assert sh["kinds"] == {"upgrade": 1, "watch": 1}
    assert sh["statuses"] == {"queued": 1, "running": 1}
    assert sh["tiers"] == {"hard": 1, "fast": 1}
    # Sizes for string fields
    assert sh["sizes"]["title"] == [14, 17]
    assert sh["sizes"]["goal"] == [14, 14]
    assert sh["sizes"]["status"] == [6, 7]
    assert sh["sizes"]["tier"] == [4, 4]
    assert sh["sizes"]["kind"] == [5, 7]
    assert sh["sizes"]["email"] == [16, 16]
    assert sh["sizes"]["key"] == [14, 14]
    assert sh["sizes"]["link"] == [18, 18]
    # Ensure no input values appear in shape
    shape_str = json.dumps(sh)
    assert "Upgrade the thing" not in shape_str
    assert "make it faster" not in shape_str
    assert "user@example.com" not in shape_str
    assert "secret-key-123" not in shape_str
    assert "http://example.com" not in shape_str


def test_fake_preserves_shares_for_n100() -> None:
    # Create a shape with known distribution
    jobs = [
        {"kind": "upgrade", "status": "queued", "tier": "hard", "title": "a", "goal": "b"},
        {"kind": "upgrade", "status": "queued", "tier": "hard", "title": "c", "goal": "d"},
        {"kind": "watch", "status": "running", "tier": "fast", "title": "e", "goal": "f"},
    ]
    sh = shape(jobs)
    generated = fake(sh, 100, seed=0)

    assert len(generated) == 100

    # Count kinds, statuses, tiers
    kind_counts = {}
    status_counts = {}
    tier_counts = {}
    for job in generated:
        kind_counts[job["kind"]] = kind_counts.get(job["kind"], 0) + 1
        status_counts[job["status"]] = status_counts.get(job["status"], 0) + 1
        tier_counts[job["tier"]] = tier_counts.get(job["tier"], 0) + 1

    # Expected shares: upgrade 2/3, watch 1/3. For 100 jobs, within 1 job.
    assert abs(kind_counts.get("upgrade", 0) - 67) <= 1
    assert abs(kind_counts.get("watch", 0) - 33) <= 1
    # Status: queued 2/3, running 1/3
    assert abs(status_counts.get("queued", 0) - 67) <= 1
    assert abs(status_counts.get("running", 0) - 33) <= 1
    # Tier: hard 2/3, fast 1/3
    assert abs(tier_counts.get("hard", 0) - 67) <= 1
    assert abs(tier_counts.get("fast", 0) - 33) <= 1

    # Check string lengths for title and goal are within shape's min/max
    title_min, title_max = sh["sizes"]["title"]
    goal_min, goal_max = sh["sizes"]["goal"]
    for job in generated:
        assert title_min <= len(job["title"]) <= title_max
        assert goal_min <= len(job["goal"]) <= goal_max


def test_seed_reproducibility() -> None:
    jobs = [
        {"kind": "upgrade", "status": "queued", "tier": "hard", "title": "a", "goal": "b"},
        {"kind": "watch", "status": "running", "tier": "fast", "title": "c", "goal": "d"},
    ]
    sh = shape(jobs)
    first = fake(sh, 10, seed=42)
    second = fake(sh, 10, seed=42)
    assert first == second


def test_empty_list_shape_and_fake() -> None:
    sh = shape([])
    assert sh == {"fields": {}, "kinds": {}, "statuses": {}, "tiers": {}, "sizes": {}}
    generated = fake(sh, 0)
    assert generated == []
    generated = fake(sh, 5, seed=0)
    assert generated == []


def test_no_personal_data_in_output() -> None:
    jobs = [
        {
            "id": 1,
            "title": "Contact user@example.com for key secret-key-123",
            "goal": "Send email to admin@office.org",
            "status": "queued",
            "tier": "hard",
            "kind": "upgrade",
        }
    ]
    sh = shape(jobs)
    # Shape should not contain the email or key
    shape_str = json.dumps(sh)
    assert "user@example.com" not in shape_str
    assert "secret-key-123" not in shape_str
    assert "admin@office.org" not in shape_str

    generated = fake(sh, 10, seed=123)
    for job in generated:
        # Check all string fields for forbidden patterns
        for value in job.values():
            if isinstance(value, str):
                assert "user@example.com" not in value
                assert "secret-key-123" not in value
                assert "admin@office.org" not in value


def test_save_and_load_shape(office, tmp_path) -> None:
    # office is a Settings object provided by pytest fixture
    # Create a shape
    jobs = [
        {"kind": "upgrade", "status": "queued", "tier": "hard", "title": "a", "goal": "b"},
        {"kind": "watch", "status": "running", "tier": "fast", "title": "c", "goal": "d"},
    ]
    sh = shape(jobs)
    # Save
    save_shape(office, sh)
    # Load
    loaded = load_shape(office)
    assert loaded == sh
    # Ensure file exists in agency root
    from office_os.agency.store import agency_root
    shape_path = agency_root(office) / "fixture-shape.json"
    assert shape_path.exists()
    # Clean up (optional, but good practice)
    shape_path.unlink()
