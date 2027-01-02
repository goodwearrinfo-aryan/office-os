"""Tests for office_os/agency/onboarding.py

Uses the ``office`` fixture from conftest (Office Settings object) and
``tmp_path``.  No network, no sleep, no keys.
"""

import os
import pytest
from pathlib import Path

from office_os.agency.onboarding import plan, run, _slugify


@pytest.fixture
def office():
    """Minimal Office Settings fixture."""
    from office_os.config import Settings
    import tempfile

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        # set the environment variable that the module expects
        os.environ["OFFICE_STATE_DIR"] = str(tmp_path)

        # create the required sub‑directories
        office_tree = tmp_path / "office"
        brain_db = tmp_path / "brain" / "brain.db"
        brain_inbox = tmp_path / "brain" / "inbox"
        reports = tmp_path / "reports"
        mini_root = tmp_path / "ai-office"

        for p in (office_tree, brain_db.parent, brain_inbox.parent, reports.parent, mini_root):
            p.mkdir(parents=True, exist_ok=True)

        settings = Settings(
            state_dir=str(tmp_path),
            office_tree=str(office_tree),
            brain_db=str(brain_db),
            brain_inbox=str(brain_inbox),
            reports=str(reports),
            mini_root=str(mini_root),
        )
        yield settings


def test_plan_returns_structure(office):
    """plan should return a dict with the expected keys as lists."""
    client = {"name": "Acme Consulting"}
    result = plan(client)
    assert isinstance(result, dict)
    assert "tenant_id" in result
    assert "state_folder" in result
    assert "job_lanes" in result
    assert "portal_token" in result
    assert "welcome_checklist" in result
    assert isinstance(result["tenant_id"], list)
    assert isinstance(result["state_folder"], list)
    assert isinstance(result["job_lanes"], list)
    assert isinstance(result["portal_token"], list)
    assert isinstance(result["welcome_checklist"], list)


def test_plan_slugify(office):
    """Tenant id should be a deterministic slug."""
    client = {"name": "Acme Consulting"}
    result = plan(client)
    tenant_id = result["tenant_id"][0]
    assert tenant_id == "acme-consulting"


def test_run_disabled_by_default(capsys, office):
    """run should be a no‑op when OFFICE_ONBOARDING is not on."""
    apply_called = []

    def apply(step):
        apply_called.append(step)
        return True

    plan_result = {
        "tenant_id": ["test-client"],
        "state_folder": ["tenants/test-client"],
        "job_lanes": ["new", "in_progress", "completed"],
        "portal_token": ["token-test-client-draft"],
        "welcome_checklist": ["verify_email", "set_password", "connect_bank"],
    }

    # Ensure the env var is off
    if "OFFICE_ONBOARDING" in os.environ:
        del os.environ["OFFICE_ONBOARDING"]

    result = run(plan_result, apply)
    captured = capsys.readouterr()
    # Should print the disabled message
    assert "Onboarding disabled" in captured.out
    # Should return None, not a summary
    assert result is None


def test_run_steps_on(capsys, monkeypatch, office):
    """run should execute steps when OFFICE_ONBOARDING=on and apply returns True."""
    apply_called = []

    def apply(step):
        apply_called.append(step)
        return True

    # Turn on the switch
    os.environ["OFFICE_ONBOARDING"] = "on"

    plan_result = {
        "tenant_id": ["test-client"],
        "state_folder": ["tenants/test-client"],
        "job_lanes": ["new", "in_progress", "completed"],
        "portal_token": ["token-test-client-draft"],
        "welcome_checklist": ["verify_email", "set_password", "connect_bank"],
    }

    result = run(plan_result, apply)

    # Should have executed all steps
    expected_steps = (
        len(plan_result["tenant_id"])
        + len(plan_result["state_folder"])
        + len(plan_result["job_lanes"])
        + len(plan_result["portal_token"])
        + len(plan_result["welcome_checklist"])
    )
    assert len(apply_called) == expected_steps
    # Should return a summary dict
    assert result is not None
    assert result["tenant_id"] == "test-client"


def test_run_fails_stops_and_reports(capsys, monkeypatch, office):
    """run should stop at the first failing step and report done."""
    steps_done = []

    def apply(step):
        steps_done.append(step)
        # Fail on the third step (index 2)
        if "third" in step or steps_done.count(step) > 1:
            return False
        return True

    os.environ["OFFICE_ONBOARDING"] = "on"

    plan_result = {
        "tenant_id": ["test-client"],
        "state_folder": ["tenants/test-client"],
        "job_lanes": ["new", "in_progress", "completed"],
        "portal_token": ["token-test-client-draft"],
        "welcome_checklist": ["verify_email", "set_password", "connect_bank"],
    }

    # Over‑simplified apply to guarantee failure on a known step
    failing_apply_called = []

    def failing_apply(step):
        failing_apply_called.append(step)
        # Fail on the second step executed
        if len(failing_apply_called) == 2:
            return False
        return True

    result = run(plan_result, failing_apply)

    assert result is None
    # The printout should contain the steps done before the failure
    captured = capsys.readouterr()
    assert "Onboarding stopped" in captured.out


def test_slugify_various_names(office):
    """_slugify should handle various client names."""
    assert _slugify("Acme Corp") == "acme-corp"
    assert _slugify("  Beta-TEST  ") == "beta-test"
    assert _slugify("X") == "x"
    assert _slugify("") == ""
