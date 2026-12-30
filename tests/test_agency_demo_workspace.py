"""Tests for Office OS agency demo workspace."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from office_os.agency.demo_workspace import (
    _BUSINESS_NAME,
    _OFFERINGS,
    get_business_name,
    list_offerings,
    build,
    get_report,
    _sample_report_data,
)


def test_business_name_is_sample(office, tmp_path):
    """Business name must be clearly sample, no real identifiers."""
    name = get_business_name()
    assert "Mart" not in name
    assert name == "Kirana General Store"


def test_offerings_are_valid(office, tmp_path):
    """All four offerings must be listed."""
    offerings = list_offerings()
    assert set(_OFFERINGS).issubset(set(offerings))


def test_build_creates_folder(office, tmp_path):
    """build() must create the destination folder."""
    dest = tmp_path / "office_demo"
    build(dest)
    assert dest.is_dir()


def test_build_has_business_file(office, tmp_path):
    """build() must create a business.txt file."""
    dest = tmp_path / "office_demo"
    build(dest)
    text = (dest / "business.txt").read_text()
    assert _BUSINESS_NAME in text


def test_one_report_per_offering(office, tmp_path):
    """build() must create exactly one JSON report per offering."""
    dest = tmp_path / "office_demo"
    build(dest)
    offerings = list_offerings()
    for offering in offerings:
        report_path = dest / f"{offering.replace(' ', '_')}.json"
        assert report_path.is_file()
        data = json.loads(report_path.read_text())
        assert data["sample"] is True
        assert data["offering"] == offering


def test_report_has_generated_date(office, tmp_path):
    """Each report must have a generated date key."""
    dest = tmp_path / "office_demo"
    build(dest)
    for offering in list_offerings():
        data = get_report(offering, dest)
        assert "generated" in data
        assert isinstance(data["generated"], str)


def test_report_data_structure(office, tmp_path):
    """Report data must contain the offering key with total and count."""
    dest = tmp_path / "office_demo"
    build(dest)
    for offering in list_offerings():
        data = get_report(offering, dest)
        offering_data = data["data"][offering]
        assert "total" in offering_data
        assert "count" in offering_data
        assert isinstance(offering_data["total"], int)
        assert isinstance(offering_data["count"], int)


def test_no_real_names_in_reports(office, tmp_path):
    """Reports must not contain real person or business names."""
    dest = tmp_path / "office_demo"
    build(dest)
    for offering in list_offerings():
        data = get_report(offering, dest)
        text = json.dumps(data)
        assert "Kirana" not in text
        assert "Mart" not in text
