"""Tests for office_os/agency/scorecard.py."""

import pytest

from office_os.agency.scorecard import score, nightly, AgencyError


def test_score_ahead():
    # feature 'f' runs 10 seconds, correct, no help; best is 15 seconds, 0.9 accuracy, 0.8 unaided
    result = score('f', {'secs': 10, 'correct': True, 'needed_help': False}, {'secs': 15, 'accuracy': 0.9, 'unaided': 0.8})
    assert result['vs_best'] == 'ahead'


def test_score_behind():
    # feature 'f' runs 20 seconds, correct, no help; best is 15 seconds, 0.9 accuracy, 0.8 unaided
    result = score('f', {'secs': 20, 'correct': True, 'needed_help': False}, {'secs': 15, 'accuracy': 0.9, 'unaided': 0.8})
    assert result['vs_best'] == 'behind'


def test_score_unknown():
    # feature 'f' runs None, correct None, needed_help None; best is 15 seconds, 0.9 accuracy, 0.8 unaided
    result = score('f', {'secs': None, 'correct': None, 'needed_help': None}, {'secs': 15, 'accuracy': 0.9, 'unaided': 0.8})
    assert result['vs_best'] == 'unknown'


def test_next_round_true():
    # feature 'f' runs 20 seconds, correct, no help; best is 15 seconds, 0.9 accuracy, 0.8 unaided
    result = score('f', {'secs': 20, 'correct': True, 'needed_help': False}, {'secs': 15, 'accuracy': 0.9, 'unaided': 0.8})
    assert result['next_round'] is True


def test_next_round_false():
    # feature 'f' runs 10 seconds, correct, no help; best is 15 seconds, 0.9 accuracy, 0.8 unaided
    result = score('f', {'secs': 10, 'correct': True, 'needed_help': False}, {'secs': 15, 'accuracy': 0.9, 'unaided': 0.8})
    assert result['next_round'] is False


def test_nightly():
    # nightly with one feature needing another round
    results = [{'feature': 'f', 'runs': {'secs': 20, 'correct': True, 'needed_help': False}}]
    best_by_feature = {'f': {'secs': 15, 'accuracy': 0.9, 'unaided': 0.8}}
    assert nightly(results, best_by_feature) == ['f']

    # nightly with empty results
    results = []
    best_by_feature = {'f': {'secs': 15, 'accuracy': 0.9, 'unaided': 0.8}}
    assert nightly(results, best_by_feature) == []

    # nightly with missing best_by_feature entry
    results = [{'feature': 'f', 'runs': {'secs': 20, 'correct': True, 'needed_help': False}}]
    best_by_feature = {}
    assert nightly(results, best_by_feature) == []


if __name__ == "__main__":
    pytest.main()
