import pytest
from office_os.agency.safety_page import SafetyPage


def test_status_all_green(office, tmp_path):
    parts = {
        "kill_switch": "green",
        "spend_lock": "green",
        "auto_merge": "green",
        "daily_call_cap": "green",
        "backup_age": "green",
        "last_secret_scan": "green",
    }
    page = SafetyPage(parts)
    expected = (
        "kill switch: green\n"
        "spend lock: green\n"
        "auto merge: green\n"
        "daily call cap: green\n"
        "backup age: green\n"
        "last secret scan: green"
    )
    assert page.status() == expected


def test_status_mixed(office, tmp_path):
    parts = {
        "kill_switch": "red",
        "spend_lock": "amber",
        "auto_merge": "green",
        "daily_call_cap": "unknown",
        "backup_age": "amber",
        "last_secret_scan": "green",
    }
    page = SafetyPage(parts)
    expected = (
        "kill switch: red\n"
        "spend lock: amber\n"
        "auto merge: green\n"
        "daily call cap: unknown\n"
        "backup age: amber\n"
        "last secret scan: green"
    )
    assert page.status() == expected


def test_status_missing(office, tmp_path):
    page = SafetyPage({})
    expected = (
        "kill switch: unknown\n"
        "spend lock: unknown\n"
        "auto merge: unknown\n"
        "daily call cap: unknown\n"
        "backup age: unknown\n"
        "last secret scan: unknown"
    )
    assert page.status() == expected


def test_status_empty(office, tmp_path):
    page = SafetyPage({})
    expected = (
        "kill switch: unknown\n"
        "spend lock: unknown\n"
        "auto merge: unknown\n"
        "daily call cap: unknown\n"
        "backup age: unknown\n"
        "last secret scan: unknown"
    )
    assert page.status() == expected


def test_status_all_unknown(office, tmp_path):
    page = SafetyPage({})
    expected = (
        "kill switch: unknown\n"
        "spend lock: unknown\n"
        "auto merge: unknown\n"
        "daily call cap: unknown\n"
        "backup age: unknown\n"
        "last secret scan: unknown"
    )
    assert page.status() == expected


def test_status_mixed_with_unknown(office, tmp_path):
    parts = {
        "kill_switch": "green",
        "spend_lock": "red",
        "auto_merge": "yellow",
        "daily_call_cap": "unknown",
        "backup_age": "green",
        "last_secret_scan": "amber",
    }
    page = SafetyPage(parts)
    expected = (
        "kill switch: green\n"
        "spend lock: red\n"
        "auto merge: yellow\n"
        "daily call cap: unknown\n"
        "backup age: green\n"
        "last secret scan: amber"
    )
    assert page.status() == expected
