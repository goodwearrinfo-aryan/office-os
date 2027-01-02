"""Tests for office_os/agency/accounting_tab.py — thin wrappers around ledger/reports."""

from __future__ import annotations

import os
import pytest
from pathlib import Path

from office_os.agency.accounting_tab import (
    aging,
    draft_reminders,
    ewaybill_prep,
    einvoice_prep,
    gstr1_prep,
    report,
)
from office_os.agency.accounting import AccountingError


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_report_trial_balance_returns_dict_with_as_of(office, tmp_path):
    """report with name='trial balance' returns a dict containing as_of and rows."""
    result = report(office, name="trial balance", end="2025-03-31")
    assert isinstance(result, dict)
    assert "as_of" in result
    assert "rows" in result
    assert result["as_of"] == "2025-03-31"


def test_report_unknown_raises_accounting_error(office, tmp_path):
    """report with an unknown name raises AccountingError."""
    with pytest.raises(AccountingError):
        report(office, name="income statement")


def test_aging_returns_dict(office, tmp_path):
    """aging(kind='invoice', as_of='') returns a dict."""
    result = aging(office, kind="invoice", as_of="")
    assert isinstance(result, dict)


def test_ewaybill_prep_requires_seller_gstin(office, tmp_path, monkeypatch):
    """ewaybill_prep returns error when OFFICE_SELLER has no GSTIN."""
    monkeypatch.delenv("OFFICE_SELLER", raising=False)
    monkeypatch.delenv("OFFICE_GSTIN", raising=False)
    result = ewaybill_prep(office, number="INV/2025/001", distance_km=100)
    assert "error" in result
    assert "GSTIN" in result["error"]


def test_einvoice_prep_requires_seller_gstin(office, tmp_path, monkeypatch):
    """einvoice_prep returns error when OFFICE_SELLER has no GSTIN."""
    monkeypatch.delenv("OFFICE_SELLER", raising=False)
    monkeypatch.delenv("OFFICE_GSTIN", raising=False)
    result = einvoice_prep(office, number="INV/2025/001")
    assert "error" in result
    assert "GSTIN" in result["error"]


def test_gstr1_prep_requires_gstin(office, tmp_path, monkeypatch):
    """gstr1_prep returns error when GSTIN is not set."""
    monkeypatch.delenv("OFFICE_GSTIN", raising=False)
    result = gstr1_prep(office, month="2025-04")
    assert "error" in result
    assert "GSTIN" in result["error"]
