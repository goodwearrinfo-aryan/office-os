"""Tests for DM drafts in the agency module.

The tests use the `office` fixture for settings and `tmp_path` for any file needs.
They inject a simple model that returns a fixed string for drafts.
"""
import pytest

from office_os.agency.dm_drafts import DM_Drafts


def test_classify_order_status():
    dm = DM_Drafts(lambda m, o, a: None, True)
    assert dm.classify("I want to change my order") == "order status"


def test_classify_size_help():
    dm = DM_Drafts(lambda m, o, a: None, True)
    assert dm.classify("How do I change my shirt size?") == "size help"


def test_classify_return_refund():
    dm = DM_Drafts(lambda m, o, a: None, True)
    assert dm.classify("I want to return this and get a refund") == "return or refund"


def test_classify_complaint():
    dm = DM_Drafts(lambda m, o, a: None, True)
    assert dm.classify("This product is defective") == "complaint"


def test_classify_other():
    dm = DM_Drafts(lambda m, o, a: None, True)
    assert dm.classify("Can you recommend a product?") == "other"


def test_draft_order_status():
    dm = DM_Drafts(lambda m, o, a: "Your order is being processed", True)
    result = dm.draft("What's the status of my order?", None, False)
    assert result == "Your order is being processed"


def test_draft_size_help():
    dm = DM_Drafts(lambda m, o, a: "Your shirt size is adjustable", True)
    result = dm.draft("How do I measure for a hat?", None, True)
    assert result == "Your shirt size is adjustable"


def test_draft_other():
    dm = DM_Drafts(lambda m, o, a: None, True)
    result = dm.draft("Can you recommend a product?", None, True)
    assert result is None


def test_draft_disabled():
    dm = DM_Drafts(lambda m, o, a: None, False)
    result = dm.draft("What's the status of my order?", None, False)
    assert result is None


def test_draft_none_order():
    dm = DM_Drafts(lambda m, o, a: None, True)
    result = dm.draft("What's the status?", None, True)
    assert result is None


def test_draft_disabled_explicit():
    dm = DM_Drafts(lambda m, o, a: None, False)
    result = dm.draft("This is abusive", None, True)
    assert result is None


def test_draft_abuse():
    dm = DM_Drafts(lambda m, o, a: None, True)
    result = dm.draft("This is abusive", None, True)
    assert result is None


def test_classify_empty_message():
    dm = DM_Drafts(lambda m, o, a: None, True)
    assert dm.classify("") == "other"


def test_classify_unclear_message():
    dm = DM_Drafts(lambda m, o, a: None, True)
    assert dm.classify("I need help with something") == "other"
