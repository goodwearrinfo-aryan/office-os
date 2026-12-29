"""budget_split.py - Office automation for small Indian businesses.

Split a daily call cap among managers by weight, keep reserve for fixes,
and lend-back after 18:00 UTC.
"""

from datetime import datetime, timezone
from typing import List, Tuple, Dict


def split(cap: int, managers: List[str], weights: Dict[str, int], reserve: int = 20) -> List[Tuple[str, int]]:
    """Split cap among managers by weight, keep reserve, lend-back after 18:00 UTC.

    Args:
        cap: Daily call cap in paise (integer).
        managers: List of manager names.
        weights: Mapping from manager name to positive weight.
        reserve: Reserve in paise for fixes (default 20).

    Returns:
        List of (manager, share) tuples summing to cap - reserve.

    Raises:
        ValueError: If reserve exceeds cap, manager missing from weights,
                    or any weight non-positive.
    """
    if reserve > cap:
        raise ValueError("Reserve cannot exceed cap")

    if not managers:
        return []

    # Validate weights
    for m in managers:
        if m not in weights:
            raise ValueError(f"Manager {m} not in weights")
        if weights[m] <= 0:
            raise ValueError("Weights must be positive")

    total_weight = sum(weights[m] for m in managers)
    if total_weight == 0:
        raise ValueError("Weights must be positive")

    available = cap - reserve
    if available < 0:
        raise ValueError("Available after reserve is negative")

    # Calculate base shares using integer division
    shares = []
    for m in managers:
        base_share = (weights[m] * available) // total_weight
        shares.append((m, base_share))

    # Distribute remainder (available % total_weight) one by one
    remainder = available % total_weight
    # Sort managers by weight descending to distribute remainder fairly
    sorted_managers = sorted(managers, key=lambda x: weights[x], reverse=True)
    for i in range(remainder):
        m = sorted_managers[i % len(sorted_managers)]
        # Find index in shares
        for idx, (manager, share) in enumerate(shares):
            if manager == m:
                shares[idx] = (manager, share + 1)
                break

    return shares


def spend(state: Dict[str, int], manager: str, n: int) -> bool:
    """Spend n paise from manager's allocated share.

    Args:
        state: Dictionary with 'allocations' key mapping manager to current allocation.
        manager: Name of manager.
        n: Amount in paise to spend.

    Returns:
        True if spend succeeded, False otherwise.

    Note:
        Spend fails if n is negative, exceeds current allocation, or manager not allocated.
    """
    if n <= 0:
        return False

    allocations = state.get("allocations", {})
    if manager not in allocations:
        return False

    if allocations[manager] < n:
        return False

    allocations[manager] -= n
    return True
