from __future__ import annotations

import json
from pathlib import Path

import pytest

from office_os.agency.bot_perms import (
    BotPermissions,
    NEVER_GRANTABLE,
    GRANTABLE_ACTIONS,
    _load_permissions,
    allowed,
    BotPermissionsError,
)


def test_unknown_bot(office, tmp_path):
    """Unknown bot gets no permissions."""
    perms_file = tmp_path / "bot_permissions.json"
    perms_file.write_text(json.dumps({"permissions": {"bot1": ["read"]}}))

    def fake_agency_root(settings):
        return tmp_path

    assert allowed("unknown", "read", office, agency_root=fake_agency_root) is False


def test_granted_permission(office, tmp_path):
    """Bot with granted permission returns True."""
    perms_file = tmp_path / "bot_permissions.json"
    perms_file.write_text(json.dumps({"permissions": {"bot1": ["read", "build"]}}))

    def fake_agency_root(settings):
        return tmp_path

    assert allowed("bot1", "read", office, agency_root=fake_agency_root) is True
    assert allowed("bot1", "build", office, agency_root=fake_agency_root) is True


def test_never_grantable_read(office, tmp_path):
    """Never-grantable action 'deploy' is refused."""
    perms_file = tmp_path / "bot_permissions.json"
    perms_file.write_text(json.dumps({"permissions": {"bot1": ["read", "deploy"]}}))

    def fake_agency_root(settings):
        return tmp_path

    assert allowed("bot1", "deploy", office, agency_root=fake_agency_root) is False


def test_never_grantable_all(office, tmp_path):
    """Never-grantable action 'message' is refused."""
    perms_file = tmp_path / "bot_permissions.json"
    perms_file.write_text(json.dumps({"permissions": {"bot1": ["read", "message"]}}))

    def fake_agency_root(settings):
        return tmp_path

    assert allowed("bot1", "message", office, agency_root=fake_agency_root) is False


def test_never_grantable_spend(office, tmp_path):
    """Never-grantable action 'spend' is refused."""
    perms_file = tmp_path / "bot_permissions.json"
    perms_file.write_text(json.dumps({"permissions": {"bot1": ["read", "spend"]}}))

    def fake_agency_root(settings):
        return tmp_path

    assert allowed("bot1", "spend", office, agency_root=fake_agency_root) is False


def test_never_grantable_delete(office, tmp_path):
    """Never-grantable action 'delete' is refused."""
    perms_file = tmp_path / "bot_permissions.json"
    perms_file.write_text(json.dumps({"permissions": {"bot1": ["read", "delete"]}}))

    def fake_agency_root(settings):
        return tmp_path

    assert allowed("bot1", "delete", office, agency_root=fake_agency_root) is False


def test_never_grantable_plan(office, tmp_path):
    """Bot without 'plan' permission returns False for plan action."""
    perms_file = tmp_path / "bot_permissions.json"
    perms_file.write_text(json.dumps({"permissions": {"bot1": ["read", "build"]}}))

    def fake_agency_root(settings):
        return tmp_path

    assert allowed("bot1", "plan", office, agency_root=fake_agency_root) is False
