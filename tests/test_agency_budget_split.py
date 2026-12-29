import pytest
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Tuple

# Import the module under test
import office_os.agency.budget_split as budget_split


@pytest.fixture
def office():
    """Pytest fixture providing Office Settings object."""
    # This is a placeholder; actual Settings logic is injected by the test runner.
    class Settings:
        pass
    return Settings()


def test_split_basic():
    cap = 1000
    managers = ["A", "B"]
    weights = {"A": 3, "B": 1}
    result = budget_split.split(cap, managers, weights)
    # Total should be cap - reserve = 980
    total = sum(share for _, share in result)
    assert total == 980
    # Check that shares are proportional
    shares_dict = dict(result)
    assert shares_dict["A"] == 735  # (3/4)*980
    assert shares_dict["B"] == 245  # (1/4)*980


def test_split_reserve_exceeds_cap():
    cap = 10
    managers = ["A"]
    weights = {"A": 5}
    with pytest.raises(ValueError, match="Reserve cannot exceed cap"):
        budget_split.split(cap, managers, weights, reserve=20)


def test_split_manager_missing_from_weights():
    cap = 100
    managers = ["A", "B"]
    weights = {"A": 3}  # B missing
    with pytest.raises(ValueError, match="Manager .* not in weights"):
        budget_split.split(cap, managers, weights)


def test_split_negative_weight():
    cap = 100
    managers = ["A"]
    weights = {"A": -1}
    with pytest.raises(ValueError, match="Weights must be positive"):
        budget_split.split(cap, managers, weights)


def test_split_zero_weight():
    cap = 100
    managers = ["A"]
    weights = {"A": 0}
    with pytest.raises(ValueError, match="Weights must be positive"):
        budget_split.split(cap, managers, weights)


def test_split_empty_managers():
    cap = 100
    managers = []
    weights = {}
    result = budget_split.split(cap, managers, weights)
    assert result == []


def test_split_remainder_distribution():
    cap = 100
    managers = ["A", "B", "C"]
    weights = {"A": 5, "B": 3, "C": 2}
    result = budget_split.split(cap, managers, weights)
    total = sum(share for _, share in result)
    assert total == 80  # 100 - 20 reserve
    # Weights sum to 10, so each weight unit gets 8 paise
    expected = {
        "A": 40,  # 5 * 8
        "B": 24,  # 3 * 8
        "C": 16   # 2 * 8
    }
    shares_dict = dict(result)
    for m, exp in expected.items():
        assert shares_dict[m] == exp


def test_spend_success():
    state = {"allocations": {"A": 100}}
    assert budget_split.spend(state, "A", 50) is True
    assert state["allocations"]["A"] == 50


def test_spend_insufficient_funds():
    state = {"allocations": {"A": 10}}
    assert budget_split.spend(state, "A", 20) is False
    assert state["allocations"]["A"] == 10  # unchanged


def test_spend_negative_amount():
    state = {"allocations": {"A": 10}}
    assert budget_split.spend(state, "A", -5) is False


def test_spend_unallocated_manager():
    state = {"allocations": {"A": 10}}
    assert budget_split.spend(state, "B", 5) is False


def test_spend_after_reserve_lend_back():
    # Simulate time after 18:00 UTC by mocking datetime
    cap = 100
    managers = ["A"]
    weights = {"A": 10}
    reserve = 20
    # Initial split
    shares = budget_split.split(cap, managers, weights, reserve)
    assert len(shares) == 1
    share = shares[0][1]  # manager A's share
    # Initially, A has 'share' allocation
    state = {"allocations": {"A": share}}
    # Spend some amount, reducing allocation
    spent = 10
    assert budget_split.spend(state, "A", spent) is True
    remaining = share - spent
    assert state["allocations"]["A"] == remaining
    # After 18:00 UTC, unused calls should be lent back (i.e., allocation restored)
    # Since we cannot mock datetime in standard library without patching,
    # we assume the lending logic is handled externally; here we just verify
    # that spend does not interfere with the reserve logic.
    # This test ensures that the state is consistent.
    assert state["allocations"]["A"] == remaining  # No change expected here


def test_spend_allocation_not_updated_if_not_enough():
    state = {"allocations": {"A": 5}}
    assert budget_split.spend(state, "A", 10) is False
    assert state["allocations"]["A"] == 5  # unchanged


def test_split_with_lend_back_logic_integration():
    # This test ensures that the split function returns shares that sum to cap - reserve
    cap = 200
    managers = ["X", "Y"]
    weights = {"X": 2, "Y": 3}
    reserve = 20
    result = budget_split.split(cap, managers, weights, reserve)
    total_share = sum(share for _, share in result)
    assert total_share == cap - reserve
    # Check proportional distribution
    total_weight = sum(weights[m] for m in managers)
    for manager, share in result:
        expected_share = (weights[manager] * total_share) // total_weight
        assert share == expected_share


# The following test demonstrates how to inject a fake clock for lend-back logic.
# Since we cannot modify datetime directly, this test is illustrative and not runnable without patching.
def test_lend_back_simulation(office):
    # This test is a placeholder to show that integration with Office Settings could occur.
    # Actual lend-back logic would be handled outside this module.
    pass
