"""Tests for office_os.agency.fixtures: shape analysis and fake data generation."""
from __future__ import annotations

import pytest

from office_os.agency.fixtures import (
    shape,
    fake,
    save_shape,
    load_shape,
)


def test_empty_jobs_gives_empty_shape_and_fake():
    """Empty job list produces empty shape; fake with n=0 returns empty list."""
    sh = shape([])
    assert sh == {
        "fields": {},
        "kinds": {},
        "statuses": {},
        "tiers": {},
        "sizes": {},
        "refs": [],
    }
    assert fake(sh, 0) == []
    assert fake(sh, 1) == []


def test_kinds_share_preserved_in_fake():
    """Fake output respects kind shares from shape (100 jobs, kind A count ~100)."""
    jobs = [{"kind": "A", "title": "x"}]
    sh = shape(jobs)
    out = fake(sh, 100, seed=42)
    assert len(out) == 100
    kinds = [j["kind"] for j in out]
    assert kinds.count("A") == 100


def test_statuses_share_preserved_and_reproducible():
    """Fake output respects status shares; same seed gives identical output."""
    jobs = [{"status": "done", "title": "x"}]
    sh = shape(jobs)
    out1 = fake(sh, 5, seed=1)
    out2 = fake(sh, 5, seed=1)
    assert len(out1) == 5
    statuses = [j["status"] for j in out1]
    assert statuses.count("done") == 5
    assert out1 == out2


def test_tiers_share_preserved_and_reproducible():
    """Fake output respects tier shares; same seed gives identical output."""
    jobs = [{"tier": "t1", "title": "x"}]
    sh = shape(jobs)
    out1 = fake(sh, 3, seed=2)
    out2 = fake(sh, 3, seed=2)
    assert len(out1) == 3
    tiers = [j["tier"] for j in out1]
    assert tiers.count("t1") == 3
    assert out1 == out2


def test_sizes_respected_and_reproducible():
    """Fake string fields respect min/max length from shape; same seed reproducible."""
    jobs = [{"field": "ab"}]  # length 2
    sh = shape(jobs)
    out1 = fake(sh, 2, seed=3)
    out2 = fake(sh, 2, seed=3)
    assert len(out1) == 2
    for job in out1:
        assert 1 <= len(job["field"]) <= 2
    assert out1 == out2


def test_refs_format_and_no_secrets():
    """Fake refs follow build:fake-<n>:v1 pattern; no email or key-like strings appear."""
    jobs = [{"ref": "build:fake-1:v1", "title": "x"}]
    sh = shape(jobs)
    out = fake(sh, 1, seed=4)
    assert len(out) == 1
    assert out[0]["ref"] == "build:fake-1:v1"
    # Ensure no email or key-like strings in any field values
    for job in out:
        for val in job.values():
            if isinstance(val, str):
                assert "@" not in val
                # key-like: alphanumeric string of length >= 8 that looks like a token
                assert not (val.isalnum() and len(val) >= 8)


def test_shape_excludes_values_fake_excludes_secrets():
    """Shape stores only field names/types; fake never reproduces input values like emails or keys."""
    jobs = [{"title": "a@b.com", "key": "abc123", "kind": "upgrade"}]
    sh = shape(jobs)
    # Shape has field names and types, not the values
    assert "title" in sh["fields"]
    assert "key" in sh["fields"]
    assert sh["fields"]["title"] == "str"
    assert sh["fields"]["key"] == "str"
    # No value from input appears in shape
    shape_str = str(sh)
    assert "a@b.com" not in shape_str
    assert "abc123" not in shape_str

    out = fake(sh, 1, seed=5)
    assert len(out) == 1
    # Fake output has no email or key-like strings
    for job in out:
        for val in job.values():
            if isinstance(val, str):
                assert "@" not in val
                assert not (val.isalnum() and len(val) >= 8)


def test_save_and_load_shape_roundtrip(office, tmp_path):
    """save_shape writes fixture-shape.json; load_shape reads it back identically."""
    jobs = [{"name": "a", "type": "str", "kind": "upgrade"}]
    sh = shape(jobs)
    save_shape(office, sh)
    loaded = load_shape(office)
    assert loaded == sh


def test_single_job_all_fields_correct_shares_and_reproducible():
    """Single job with multiple fields produces correct shares and reproducible output."""
    jobs = [{
        "kind": "upgrade",
        "status": "queued",
        "tier": "hard",
        "title": "Build the thing",
        "ref": "build:real-1:v1",
        "inputs": {"goal": "test"},
        "output": "",
        "error": "",
        "model": "",
        "worker": "",
    }]
    sh = shape(jobs)
    out1 = fake(sh, 10, seed=99)
    out2 = fake(sh, 10, seed=99)
    assert len(out1) == 10
    assert out1 == out2
    # Check shares: all 10 should have same kind/status/tier as the single input job
    for job in out1:
        assert job["kind"] == "upgrade"
        assert job["status"] == "queued"
        assert job["tier"] == "hard"
        assert job["ref"].startswith("build:fake-")
        assert job["ref"].endswith(":v1")
