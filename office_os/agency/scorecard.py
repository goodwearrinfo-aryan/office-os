"""Scorecard for agency feature checks.

`score` evaluates a feature's nightly runs against the best public version.
`nightly` scores all features and returns those needing another round.

Both functions use only the standard library and raise `AgencyError` for invalid input.
"""
from __future__ import annotations

from typing import Dict, List, Tuple, Any


class AgencyError(RuntimeError):
    """Raised for invalid scorecard inputs."""
    pass


def _compare_numeric(
    a: Any, b: Any, name: str
) -> bool:
    """Return True if a is better than b for a numeric measure."""
    if a is None or b is None:
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a < b
    return False


def score(
    feature: str,
    runs: Dict[str, Any],
    best: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Score a feature against the best public version.

    Args:
        feature: Name of the feature being scored.
        runs: Nightly check results for the feature. Keys:
            - 'secs': seconds (int or None)
            - 'correct': bool (True/False/None)
            - 'needed_help': bool (True/False/None)
        best: Best public version's metrics. Keys:
            - 'secs': seconds (int or None)
            - 'accuracy': float (0.0-1.0, optional)
            - 'unaided': float (0.0-1.0, optional)

    Returns:
        Dict with:
            - 'speed': 'fast' | 'slow' | 'unknown'
            - 'accuracy': float | None
            - 'unaided': float | None
            - 'vs_best': 'ahead' | 'behind' | 'unknown'
            - 'next_round': bool
    """
    # Validate inputs
    if not isinstance(runs, dict) or not isinstance(best, dict):
        raise AgencyError("runs and best must be dicts")

    # Extract and validate numeric measures
    secs_runs = runs.get('secs')
    secs_best = best.get('secs')
    if secs_runs is not None and secs_best is not None:
        if not isinstance(secs_runs, (int, float)) or not isinstance(secs_best, (int, float)):
            raise AgencyError("secs must be int or float")

    # Determine speed
    speed = 'unknown'
    if secs_runs is not None and secs_best is not None:
        if secs_runs < secs_best:
            speed = 'fast'
        elif secs_runs > secs_best:
            speed = 'slow'

    # Accuracy and unaided are only considered if sec is known
    accuracy = None
    unaided = None
    if secs_runs is not None and secs_best is not None:
        accuracy = runs.get('correct')
        unaided = runs.get('needed_help')
        # Normalize to 0.0-1.0 for comparison
        if accuracy is True:
            accuracy = 1.0
        elif accuracy is False:
            accuracy = 0.0
        if unaided is True:
            unaided = 1.0
        elif unaided is False:
            unaided = 0.0

        # Compare against best's accuracy and unaided
        best_accuracy = best.get('accuracy')
        best_unaided = best.get('unaided')
        if best_accuracy is not None:
            if accuracy is not None:
                accuracy = accuracy if accuracy >= best_accuracy else 0.0
        if best_unaided is not None:
            if unaided is not None:
                unaided = unaided if unaided >= best_unaided else 0.0

    # Determine vs_best
    vs_best = 'unknown'
    if secs_runs is not None and secs_best is not None:
        if secs_runs < secs_best:
            vs_best = 'ahead'
        elif secs_runs > secs_best:
            vs_best = 'behind'

    # Determine next_round
    next_round = False
    if secs_runs is not None and secs_best is not None:
        if secs_runs > secs_best:
            next_round = True
    elif secs_runs is not None:
        # Only secs is known and it's slow
        next_round = True

    return {
        'speed': speed,
        'accuracy': accuracy,
        'unaided': unaided,
        'vs_best': vs_best,
        'next_round': next_round,
    }


def nightly(
    results: List[Dict[str, Any]],
    best_by_feature: Dict[str, Dict[str, Any]],
) -> List[str]:
    """
    Score all features and return those needing another round.

    Args:
        results: List of feature results. Each has:
            - 'feature': feature name
            - 'runs': dict with 'secs', 'correct', 'needed_help'
        best_by_feature: Dict mapping feature name to best public metrics.

    Returns:
        List of feature names needing another round.
    """
    next_round_features = []
    for result in results:
        feature = result.get('feature')
        runs = result.get('runs', {})
        best = best_by_feature.get(feature)
        if best is None:
            continue
        score_result = score(feature, runs, best)
        if score_result['next_round']:
            next_round_features.append(feature)
    return next_round_features
