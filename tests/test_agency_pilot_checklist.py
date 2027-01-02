from __future__ import annotations

import pytest

from office_os.agency.pilot_checklist import PilotChecklist


class _FakeConfig:
    def __init__(self, configured: bool) -> None:
        self._configured = configured

    def is_billing_configured(self) -> bool:
        return self._configured


class _FakePortal:
    def __init__(self, accessible: bool) -> None:
        self._accessible = accessible

    def is_accessible(self) -> bool:
        return self._accessible


class _FakeWorkspace:
    def __init__(self, seeded: bool) -> None:
        self._seeded = seeded

    def is_seeded(self) -> bool:
        return self._seeded


class _FakeApprovals:
    def __init__(self, recorded: bool) -> None:
        self._recorded = recorded

    def are_recorded(self) -> bool:
        return self._recorded


def test_check_all_returns_draft_map(office, tmp_path) -> None:
    checklist = PilotChecklist(
        config=_FakeConfig(True),
        portal=_FakePortal(True),
        workspace=_FakeWorkspace(True),
        approvals=_FakeApprovals(True),
    )
    result = checklist.check_all()
    assert set(result.keys()) == {"billing", "portal", "workspace", "approvals"}
    for value in result.values():
        assert value in ("pass", "fail")


def test_check_billing_returns_false_when_unconfigured(office, tmp_path) -> None:
    checklist = PilotChecklist(config=_FakeConfig(False))
    assert checklist.check_billing() == "fail"


def test_check_portal_returns_true_when_accessible(office, tmp_path) -> None:
    checklist = PilotChecklist(portal=_FakePortal(True))
    assert checklist.check_portal() == "pass"


def test_check_workspace_returns_false_when_empty(office, tmp_path) -> None:
    checklist = PilotChecklist(workspace=_FakeWorkspace(False))
    assert checklist.check_workspace() == "fail"


def test_check_approvals_returns_false_when_not_recorded(office, tmp_path) -> None:
    checklist = PilotChecklist(approvals=_FakeApprovals(False))
    assert checklist.check_approvals() == "fail"


def test_checks_are_independent(office, tmp_path) -> None:
    config = _FakeConfig(True)
    portal = _FakePortal(True)
    workspace = _FakeWorkspace(True)
    approvals = _FakeApprovals(True)

    checklist = PilotChecklist(
        config=config,
        portal=portal,
        workspace=workspace,
        approvals=approvals,
    )

    first = checklist.check_billing()
    second = checklist.check_portal()
    third = checklist.check_workspace()
    fourth = checklist.check_approvals()

    assert first == "pass"
    assert second == "pass"
    assert third == "pass"
    assert fourth == "pass"

    # Call again to ensure no state mutation
    assert checklist.check_billing() == "pass"
    assert checklist.check_portal() == "pass"
    assert checklist.check_workspace() == "pass"
    assert checklist.check_approvals() == "pass"


def test_all_checks_fail_simultaneously(office, tmp_path) -> None:
    checklist = PilotChecklist(
        config=_FakeConfig(False),
        portal=_FakePortal(False),
        workspace=_FakeWorkspace(False),
        approvals=_FakeApprovals(False),
    )
    result = checklist.check_all()
    assert all(v == "fail" for v in result.values())


def test_all_checks_pass_simultaneously(office, tmp_path) -> None:
    checklist = PilotChecklist(
        config=_FakeConfig(True),
        portal=_FakePortal(True),
        workspace=_FakeWorkspace(True),
        approvals=_FakeApprovals(True),
    )
    result = checklist.check_all()
    assert all(v == "pass" for v in result.values())


def test_mixing_pass_and_fail_results(office, tmp_path) -> None:
    checklist = PilotChecklist(
        config=_FakeConfig(True),
        portal=_FakePortal(False),
        workspace=_FakeWorkspace(True),
        approvals=_FakeApprovals(False),
    )
    result = checklist.check_all()
    assert result["billing"] == "pass"
    assert result["portal"] == "fail"
    assert result["workspace"] == "pass"
    assert result["approvals"] == "fail"


def test_none_dependencies_cause_graceful_fail(office, tmp_path) -> None:
    checklist = PilotChecklist(config=None, portal=None, workspace=None, approvals=None)
    assert checklist.check_billing() == "fail"
    assert checklist.check_portal() == "fail"
    assert checklist.check_workspace() == "fail"
    assert checklist.check_approvals() == "fail"
    result = checklist.check_all()
    assert all(v == "fail" for v in result.values())


def test_missing_method_on_dependency_causes_graceful_fail(office, tmp_path) -> None:
    class _BadConfig:
        pass

    class _BadPortal:
        pass

    class _BadWorkspace:
        pass

    class _BadApprovals:
        pass

    checklist = PilotChecklist(
        config=_BadConfig(),
        portal=_BadPortal(),
        workspace=_BadWorkspace(),
        approvals=_BadApprovals(),
    )
    assert checklist.check_billing() == "fail"
    assert checklist.check_portal() == "fail"
    assert checklist.check_workspace() == "fail"
    assert checklist.check_approvals() == "fail"
