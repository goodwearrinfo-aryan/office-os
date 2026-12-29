"""Tests for the shop test harness."""

import pytest
from office_os.agency.shop_test import plan, run


def test_plan_returns_expected_steps():
    """The plan function should return the correct list of steps."""
    steps = plan("http://example.com")
    assert steps == ["home", "product", "size", "cart", "checkout"]


def test_run_validates_steps_and_calls_browser():
    """The run function should validate steps and call the browser for each."""
    def mock_browser(step):
        # Capture the step to verify later
        mock_browser.called_steps.append(step)

    mock_browser.called_steps = []
    steps = ["home", "product", "size", "cart", "checkout"]
    run(steps, mock_browser)

    # Verify all steps were called in order
    assert mock_browser.called_steps == steps


def test_run_raises_on_invalid_step():
    """The run function should raise AssertionError for invalid steps."""
    def mock_browser(step):
        pass

    with pytest.raises(AssertionError, match="Invalid step"):
        run(["home", "invalid"], mock_browser)


def test_run_raises_on_missing_step():
    """The run function should raise AssertionError for missing steps."""
    def mock_browser(step):
        pass

    with pytest.raises(AssertionError, match="Missing step"):
        run(["home", "product"], mock_browser)  # missing 'size', 'cart', 'checkout'


def test_run_raises_on_unknown_steps():
    """The run function should raise AssertionError if steps are not in expected set."""
    def mock_browser(step):
        pass

    with pytest.raises(AssertionError, match="Invalid step"):
        run(["home", "checkout", "unknown"], mock_browser)


def test_run_with_empty_steps():
    """The run function should raise AssertionError if no steps are provided."""
    def mock_browser(step):
        pass

    with pytest.raises(AssertionError, match="Missing step"):
        run([], mock_browser)
