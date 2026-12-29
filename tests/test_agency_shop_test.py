import pytest

from office_os.agency.shop_test import (
    _ENV_FLAG,
    _STEP_PATHS,
    _STEP_NAMES,
    _enabled,
    plan,
    run,
)


class FakeBrowser:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.visited = []

    def visit(self, url):
        self.visited.append(url)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_enabled_flag_off_by_default(monkeypatch):
    monkeypatch.delenv(_ENV_FLAG, raising=False)
    assert _enabled() is False


def test_enabled_flag_on(monkeypatch):
    monkeypatch.setenv(_ENV_FLAG, "on")
    assert _enabled() is True


def test_plan_off_returns_empty_steps(monkeypatch):
    monkeypatch.delenv(_ENV_FLAG, raising=False)
    result = plan("https://shop.example")
    assert result["enabled"] is False
    assert result["store_url"] == "https://shop.example"
    assert result["steps"] == []


def test_plan_on_lists_steps(monkeypatch):
    monkeypatch.setenv(_ENV_FLAG, "on")
    result = plan("https://shop.example/")
    assert result["enabled"] is True
    assert [s["step"] for s in result["steps"]] == _STEP_NAMES
    assert [s["url"] for s in result["steps"]] == [
        "https://shop.example" + path for path in _STEP_PATHS
    ]


def test_run_off_does_nothing(monkeypatch):
    monkeypatch.delenv(_ENV_FLAG, raising=False)
    browser = FakeBrowser([True])
    result = run(["https://shop.example"], browser)
    assert result["enabled"] is False
    assert result["first_broken"] is None
    assert result["results"] == []
    assert browser.visited == []


def test_run_success_reaches_checkout(monkeypatch):
    monkeypatch.setenv(_ENV_FLAG, "on")
    steps = plan("https://shop.example")["steps"]
    browser = FakeBrowser([True, True, True, True, True])
    result = run(steps, browser)
    assert result["enabled"] is True
    assert result["first_broken"] is None
    assert [r["ok"] for r in result["results"]] == [True] * 5
    assert browser.visited == [s["url"] for s in steps]
    assert result["approval_request"]["status"] == "pending_owner_yes"


def test_run_reports_first_broken_step(monkeypatch):
    monkeypatch.setenv(_ENV_FLAG, "on")
    steps = plan("https://shop.example")["steps"]
    browser = FakeBrowser([True, True, False, True, True])
    result = run(steps, browser)
    assert result["first_broken"] == "size"
    assert [r["step"] for r in result["results"]] == ["home", "product", "size"]
    assert browser.visited == [s["url"] for s in steps[:3]]
    assert result["approval_request"]["status"] == "pending_owner_yes"


def test_run_treats_browser_exception_as_broken(monkeypatch):
    monkeypatch.setenv(_ENV_FLAG, "on")
    steps = plan("https://shop.example")["steps"]
    browser = FakeBrowser([True, RuntimeError("boom")])
    result = run(steps, browser)
    assert result["first_broken"] == "product"
    assert result["results"][1]["ok"] is False


def test_run_accepts_plain_string_steps(monkeypatch):
    monkeypatch.setenv(_ENV_FLAG, "on")
    browser = FakeBrowser([True, False])
    result = run(["https://shop.example/a", "https://shop.example/b"], browser)
    assert result["first_broken"] == "https://shop.example/b"
    assert result["results"][0]["ok"] is True
    assert result["results"][1]["ok"] is False
