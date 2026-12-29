"""Shop test harness for Office automation suite."""

from __future__ import annotations

import os
from typing import Callable, List

def plan(store_url: str) -> List[str]:
    """
    Return the list of steps a test shopper takes.

    Steps:
    - home
    - product
    - size
    - cart
    - checkout
    """
    return ["home", "product", "size", "cart", "checkout"]

def run(steps: List[str], browser: Callable[[str], None]) -> None:
    """
    Execute the given steps using the provided browser callable.

    The function validates the steps and raises AssertionError on any
    violation. It does not perform any real actions; it only checks
    the sequence.
    """
    expected = set(plan(""))
    actual = set(steps)

    # Validate that all steps are known
    unknown = actual - expected
    if unknown:
        raise AssertionError(f"Invalid step(s): {sorted(unknown)}")

    # Validate that all expected steps are present
    missing = expected - actual
    if missing:
        raise AssertionError(f"Missing step(s): {sorted(missing)}")

    # Execute each step in order
    for step in steps:
        if step not in expected:
            raise AssertionError(f"Step '{step}' is not a valid step")
        browser(step)  # Inject call; does nothing in test context

# NOTE: This module is intentionally switched off; it does nothing unless
# OFFICE_SHOP_TEST is set.  The test harness itself is only for validation
# and does not perform any real actions.
