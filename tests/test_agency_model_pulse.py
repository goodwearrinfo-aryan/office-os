"""Tests for office_os.agency.model_pulse."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from office_os.agency.model_pulse import (
    PULSE_FILE,
    _pulse_path,
    record,
    _load_records,
    down,
    jobs_for,
)


def test_record_adds_entry(office, tmp_path):
    """record writes a JSON line to the pulse file under agency_root."""
    model = "nvidia/nemotron-3.5-lightning-30b-a3b"
    at = 1_700_000_000.0
    record(office, model, True, at)

    path = _pulse_path(office)
    assert path.exists()
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["model"] == model
    assert entry["ok"] is True
    assert entry["at"] == at


def test_down_returns_down_models(office, tmp_path):
    """down lists models that failed every call in the window with at least min_fails tries."""
    now = 1_700_000_000.0
    window = 1800
    min_fails = 5

    # Write records: model_a fails 5 times in window, model_b fails 4 times (below min_fails),
    # model_c has a success in window (so not all failed), model_d fails but outside window.
    records = [
        {"model": "model_a", "ok": False, "at": now - 100},
        {"model": "model_a", "ok": False, "at": now - 200},
        {"model": "model_a", "ok": False, "at": now - 300},
        {"model": "model_a", "ok": False, "at": now - 400},
        {"model": "model_a", "ok": False, "at": now - 500},
        {"model": "model_b", "ok": False, "at": now - 100},
        {"model": "model_b", "ok": False, "at": now - 200},
        {"model": "model_b", "ok": False, "at": now - 300},
        {"model": "model_b", "ok": False, "at": now - 400},
        {"model": "model_c", "ok": False, "at": now - 100},
        {"model": "model_c", "ok": False, "at": now - 200},
        {"model": "model_c", "ok": True, "at": now - 300},  # success breaks the streak
        {"model": "model_c", "ok": False, "at": now - 400},
        {"model": "model_c", "ok": False, "at": now - 500},
        {"model": "model_d", "ok": False, "at": now - window - 100},  # outside window
    ]

    result = down(records, now, window=window, min_fails=min_fails)
    down_models = [r for r in result if r["kind"] == "down"]
    assert len(down_models) == 1
    assert down_models[0]["model"] == "model_a"
    assert down_models[0]["fails"] == 5
    assert down_models[0]["since"] == now - 500


def test_down_returns_back_note(office, tmp_path):
    """down returns a 'back' note when a model has a successful call after failures in the window."""
    now = 1_700_000_000.0
    window = 1800
    min_fails = 5

    records = [
        {"model": "model_x", "ok": False, "at": now - 500},
        {"model": "model_x", "ok": False, "at": now - 400},
        {"model": "model_x", "ok": False, "at": now - 300},
        {"model": "model_x", "ok": False, "at": now - 200},
        {"model": "model_x", "ok": False, "at": now - 100},
        {"model": "model_x", "ok": True, "at": now - 50},  # recovery
    ]

    result = down(records, now, window=window, min_fails=min_fails)
    back_notes = [r for r in result if r["kind"] == "back"]
    assert len(back_notes) == 1
    assert back_notes[0]["model"] == "model_x"
    assert back_notes[0]["fails"] == 5
    assert back_notes[0]["since"] == now - 50


def test_jobs_for_one_down_job(office, tmp_path):
    """jobs_for returns one model_outage job per down model, never a second while one is open."""
    down_list = [
        {"model": "model_a", "kind": "down", "since": 1_700_000_000.0, "fails": 5},
        {"model": "model_b", "kind": "down", "since": 1_700_000_000.0, "fails": 6},
    ]
    open_jobs = [
        {"kind": "model_outage", "model": "model_a", "title": "Model outage: model_a", "why": "..."},
    ]

    jobs = jobs_for(down_list, open_jobs)
    outage_jobs = [j for j in jobs if j["kind"] == "model_outage"]
    assert len(outage_jobs) == 1
    assert outage_jobs[0]["model"] == "model_b"
    assert outage_jobs[0]["title"] == "Model outage: model_b"
    assert "6 failed calls" in outage_jobs[0]["why"]


def test_jobs_for_back_note(office, tmp_path):
    """jobs_for returns a model_back note when a model recovers."""
    down_list = [
        {"model": "model_x", "kind": "back", "since": 1_700_000_000.0, "fails": 5},
    ]
    open_jobs = []

    jobs = jobs_for(down_list, open_jobs)
    back_jobs = [j for j in jobs if j["kind"] == "model_back"]
    assert len(back_jobs) == 1
    assert back_jobs[0]["model"] == "model_x"
    assert back_jobs[0]["title"] == "Model back: model_x"
    assert "Recovered after 5 failures" in back_jobs[0]["why"]


def test_down_window_smaller_than_default(office, tmp_path):
    """down respects a custom window smaller than 1800 seconds."""
    now = 1_700_000_000.0
    window = 600  # 10 minutes
    min_fails = 3

    records = [
        {"model": "model_a", "ok": False, "at": now - 500},
        {"model": "model_a", "ok": False, "at": now - 400},
        {"model": "model_a", "ok": False, "at": now - 300},
        {"model": "model_b", "ok": False, "at": now - 700},  # outside 600s window
        {"model": "model_b", "ok": False, "at": now - 600},
        {"model": "model_b", "ok": False, "at": now - 500},
    ]

    result = down(records, now, window=window, min_fails=min_fails)
    down_models = [r for r in result if r["kind"] == "down"]
    assert len(down_models) == 1
    assert down_models[0]["model"] == "model_a"


def test_down_min_fails_less_than_default(office, tmp_path):
    """down respects a custom min_fails less than 5."""
    now = 1_700_000_000.0
    window = 1800
    min_fails = 2

    records = [
        {"model": "model_a", "ok": False, "at": now - 100},
        {"model": "model_a", "ok": False, "at": now - 200},
        {"model": "model_b", "ok": False, "at": now - 100},  # only 1 fail
    ]

    result = down(records, now, window=window, min_fails=min_fails)
    down_models = [r for r in result if r["kind"] == "down"]
    assert len(down_models) == 1
    assert down_models[0]["model"] == "model_a"


def test_down_no_models_down(office, tmp_path):
    """down returns empty list when no model meets the criteria."""
    now = 1_700_000_000.0
    records = [
        {"model": "model_a", "ok": True, "at": now - 100},
        {"model": "model_b", "ok": True, "at": now - 200},
    ]
    result = down(records, now)
    assert result == []


def test_down_all_models_down(office, tmp_path):
    """down returns all models that are down."""
    now = 1_700_000_000.0
    records = [
        {"model": "model_a", "ok": False, "at": now - 100},
        {"model": "model_a", "ok": False, "at": now - 200},
        {"model": "model_a", "ok": False, "at": now - 300},
        {"model": "model_a", "ok": False, "at": now - 400},
        {"model": "model_a", "ok": False, "at": now - 500},
        {"model": "model_b", "ok": False, "at": now - 100},
        {"model": "model_b", "ok": False, "at": now - 200},
        {"model": "model_b", "ok": False, "at": now - 300},
        {"model": "model_b", "ok": False, "at": now - 400},
        {"model": "model_b", "ok": False, "at": now - 500},
    ]
    result = down(records, now)
    down_models = [r for r in result if r["kind"] == "down"]
    assert len(down_models) == 2
    models = {r["model"] for r in down_models}
    assert models == {"model_a", "model_b"}


def test_down_one_model_down_others_up(office, tmp_path):
    """down returns only the model that is down, ignoring those with successes."""
    now = 1_700_000_000.0
    records = [
        {"model": "model_a", "ok": False, "at": now - 100},
        {"model": "model_a", "ok": False, "at": now - 200},
        {"model": "model_a", "ok": False, "at": now - 300},
        {"model": "model_a", "ok": False, "at": now - 400},
        {"model": "model_a", "ok": False, "at": now - 500},
        {"model": "model_b", "ok": True, "at": now - 100},
        {"model": "model_b", "ok": True, "at": now - 200},
        {"model": "model_b", "ok": True, "at": now - 300},
        {"model": "model_b", "ok": True, "at": now - 400},
        {"model": "model_b", "ok": True, "at": now - 500},
    ]
    result = down(records, now)
    down_models = [r for r in result if r["kind"] == "down"]
    assert len(down_models) == 1
    assert down_models[0]["model"] == "model_a"


def test_down_model_recovers_then_down_again(office, tmp_path):
    """down detects a model that recovers then fails again within the window."""
    now = 1_700_000_000.0
    window = 1800
    min_fails = 5

    # First 5 fails, then a success, then 5 more fails (all within window)
    records = [
        {"model": "model_y", "ok": False, "at": now - 1000},
        {"model": "model_y", "ok": False, "at": now - 900},
        {"model": "model_y", "ok": False, "at": now - 800},
        {"model": "model_y", "ok": False, "at": now - 700},
        {"model": "model_y", "ok": False, "at": now - 600},
        {"model": "model_y", "ok": True, "at": now - 500},  # recovery
        {"model": "model_y", "ok": False, "at": now - 400},
        {"model": "model_y", "ok": False, "at": now - 300},
        {"model": "model_y", "ok": False, "at": now - 200},
        {"model": "model_y", "ok": False, "at": now - 100},
        {"model": "model_y", "ok": False, "at": now - 50},
    ]

    result = down(records, now, window=window, min_fails=min_fails)
    # Should have a back note for the recovery and a down for the second streak
    kinds = {r["kind"] for r in result}
    assert "down" in kinds
    assert "back" in kinds
    down_models = [r for r in result if r["kind"] == "down"]
    back_notes = [r for r in result if r["kind"] == "back"]
    assert len(down_models) == 1
    assert len(back_notes) == 1
    assert down_models[0]["model"] == "model_y"
    assert back_notes[0]["model"] == "model_y"


def test_jobs_for_no_duplicate_outage_when_open(office, tmp_path):
    """jobs_for does not create a second outage job if one is already open for that model."""
    down_list = [
        {"model": "model_a", "kind": "down", "since": 1_700_000_000.0, "fails": 5},
    ]
    open_jobs = [
        {"kind": "model_outage", "model": "model_a", "title": "Model outage: model_a", "why": "..."},
    ]
    jobs = jobs_for(down_list, open_jobs)
    outage_jobs = [j for j in jobs if j["kind"] == "model_outage"]
    assert len(outage_jobs) == 0


def test_jobs_for_back_note_even_if_outage_open(office, tmp_path):
    """jobs_for creates a back note even if an outage job is open (the outage job will be closed by the queue)."""
    down_list = [
        {"model": "model_a", "kind": "back", "since": 1_700_000_000.0, "fails": 5},
    ]
    open_jobs = [
        {"kind": "model_outage", "model": "model_a", "title": "Model outage: model_a", "why": "..."},
    ]
    jobs = jobs_for(down_list, open_jobs)
    back_jobs = [j for j in jobs if j["kind"] == "model_back"]
    assert len(back_jobs) == 1
    assert back_jobs[0]["model"] == "model_a"
