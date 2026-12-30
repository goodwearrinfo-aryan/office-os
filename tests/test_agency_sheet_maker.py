from __future__ import annotations

"""Tests for Office sheet_maker: local .xlsx writing only, no network."""

import re
import zipfile

import pytest

from office_os.agency.sheet_maker import (
    SheetError,
    _col_letter,
    _clean_name,
    sheet_maker,
)


def _read_part(path, part: str) -> str:
    """Read one XML part out of the written zip."""
    with zipfile.ZipFile(path) as zf:
        return zf.read(part).decode("utf-8")


def test_basic_write_and_read(tmp_path):
    """A1 number, B1 float, C1 inline string, D1 formula all read back."""
    path = tmp_path / "out.xlsx"
    sheet_maker(str(path), {"Sheet1": [[1, 2.5, "hello", "=A1+1"]]}, root=str(tmp_path))
    workbook = _read_part(path, "xl/workbook.xml")
    assert "Sheet1" in workbook
    sheet = _read_part(path, "xl/worksheets/sheet1.xml")
    assert '<c r="A1"><v>1</v></c>' in sheet
    assert '<c r="B1"><v>2.5</v></c>' in sheet
    assert '<c r="C1" t="inlineStr"><is><t>hello</t></is></c>' in sheet
    assert '<c r="D1"><f>A1+1</f></c>' in sheet


def test_column_beyond_z(tmp_path):
    """Column 27 is written as AA and its value reads back."""
    path = tmp_path / "wide.xlsx"
    row = ["x"] * 26 + ["end"]
    sheet_maker(str(path), {"S": [row]}, root=str(tmp_path))
    sheet = _read_part(path, "xl/worksheets/sheet1.xml")
    assert '<c r="AA1" t="inlineStr"><is><t>end</t></is></c>' in sheet
    assert _col_letter(27) == "AA"
    assert _col_letter(28) == "AB"


def test_sheet_name_truncation(tmp_path):
    """A sheet name longer than 31 chars is cut to 31 in workbook.xml."""
    path = tmp_path / "names.xlsx"
    long_name = "S" * 40
    sheet_maker(str(path), {long_name: [[1]]}, root=str(tmp_path))
    workbook = _read_part(path, "xl/workbook.xml")
    assert 'name="%s"' % ("S" * 31) in workbook
    assert ("S" * 32) not in workbook


def test_sheet_name_forbidden_chars_stripped(tmp_path):
    """Forbidden characters []:*?/\\ are removed before truncation."""
    path = tmp_path / "clean.xlsx"
    sheet_maker(str(path), {"a[b]:c*?/\\d": [[1]]}, root=str(tmp_path))
    workbook = _read_part(path, "xl/workbook.xml")
    assert 'name="abcd"' in workbook


def test_invalid_path_raises(tmp_path):
    """A path outside the given root raises SheetError."""
    outside = tmp_path.parent / "elsewhere.xlsx"
    with pytest.raises(SheetError):
        sheet_maker(str(outside), {"S": [[1]]}, root=str(tmp_path))


def test_formula_handling(tmp_path):
    """The '=' prefix is stripped and the formula sits in an <f> tag."""
    path = tmp_path / "formula.xlsx"
    sheet_maker(str(path), {"S": [[1], [2], ["=SUM(A1:A2)"]]}, root=str(tmp_path))
    sheet = _read_part(path, "xl/worksheets/sheet1.xml")
    assert '<c r="A3"><f>SUM(A1:A2)</f></c>' in sheet
    assert "<f>=SUM" not in sheet


def test_xml_escapes_special_characters(tmp_path):
    """Ampersands and angle brackets in strings are escaped."""
    path = tmp_path / "esc.xlsx"
    sheet_maker(str(path), {"S": [["a<b&c>d"]]}, root=str(tmp_path))
    sheet = _read_part(path, "xl/worksheets/sheet1.xml")
    assert "<t>a&lt;b&amp;c&gt;d</t>" in sheet
