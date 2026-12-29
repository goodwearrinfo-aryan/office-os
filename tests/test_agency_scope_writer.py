"""Tests for office_os agency scope writer."""

import pytest
from typing import List, Tuple, Callable

# Import the scope function from the module under test
from office_os.agency.scope_writer import scope


def test_scope_calls_ask_and_returns_result():
    """Test that scope forwards request to ask and returns its result."""
    # Arrange: a fake ask function that returns predetermined data
    def fake_ask(request: str) -> Tuple[List[int], List[int], List[str], List[str]]:
        return [1, 2], [3], ["step1", "step2"], ["client1", "client2"]

    # Act
    result = scope("any request", fake_ask)

    # Assert
    assert result == ([1, 2], [3], ["step1", "step2"], ["client1", "client2"])


def test_scope_with_empty_lists():
    """Test that scope handles empty lists correctly."""
    def fake_ask(_: str) -> Tuple[List[int], List[int], List[str], List[str]]:
        return [], [], [], []

    result = scope("empty request", fake_ask)

    assert result == ([], [], [], [])


def test_scope_with_single_item():
    """Test that scope handles single-item lists correctly."""
    def fake_ask(_: str) -> Tuple[List[int], List[int], List[str], List[str]]:
        return [42], [100], ["only step"], ["only client"]

    result = scope("single item", fake_ask)

    assert result == ([42], [100], ["only step"], ["only client"])


def test_scope_with_multiple_items():
    """Test that scope handles multiple items in each list correctly."""
    def fake_ask(_: str) -> Tuple[List[int], List[int], List[str], List[str]]:
        return [1, 2, 3], [4, 5], ["a", "b"], ["x", "y", "z"]

    result = scope("multiple items", fake_ask)

    assert result == ([1, 2, 3], [4, 5], ["a", "b"], ["x", "y", "z"])


# Note: No other tests are needed because the scope function is a thin wrapper
# around the injected ask callable. The actual model behavior is tested elsewhere.
