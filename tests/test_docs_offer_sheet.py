"""Tests for docs/site/offer.html."""

from html.parser import HTMLParser
from pathlib import Path
import pytest


class _OfferHTMLParser(HTMLParser):
    """Parse offer.html and collect structure."""

    def __init__(self) -> None:
        super().__init__()
        self.sections: list[str] = []
        self.headings: list[str] = []
        self.all_text: list[str] = []
        self.script_tags = 0
        self.input_tags = 0
        self.contact_count = 0
        self._in_h2 = False
        self._in_section = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            self.script_tags += 1
        if tag == "input":
            self.input_tags += 1
        if tag == "h2":
            self._in_h2 = True
        if tag == "section":
            self._in_section = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "h2":
            self._in_h2 = False
        if tag == "section":
            self._in_section = False

    def handle_data(self, data: str) -> None:
        stripped = data.strip()
        if stripped:
            self.all_text.append(stripped)
            if self._in_h2:
                self.headings.append(stripped)
            if "[CONTACT]" in stripped:
                self.contact_count += stripped.count("[CONTACT]")
        if self._in_section and self._in_h2 and stripped:
            self.sections.append(stripped)


def _parse_offer_html() -> _OfferHTMLParser:
    """Parse the offer.html file and return the parser with collected data."""
    path = Path(__file__).parent.parent / "docs" / "site" / "offer.html"
    content = path.read_text(encoding="utf-8")
    parser = _OfferHTMLParser()
    parser.feed(content)
    return parser


def test_offer_html_structure() -> None:
    """Page parses as HTML and contains five required sections in order."""
    parser = _parse_offer_html()
    expected_sections = [
        "Who this is for",
        "What an agency gets",
        "First pilot in three steps",
        "What Office does not do",
        "How to start",
    ]
    assert parser.sections == expected_sections


def test_offer_price() -> None:
    """Page includes the exact price text."""
    parser = _parse_offer_html()
    full_text = " ".join(parser.all_text)
    assert "₹15,000 a month" in full_text
    assert "free two-week pilot" in full_text


def test_offer_sections() -> None:
    """All five section headings are present."""
    parser = _parse_offer_html()
    expected_headings = [
        "Who this is for",
        "What an agency gets",
        "First pilot in three steps",
        "What Office does not do",
        "How to start",
    ]
    for heading in expected_headings:
        assert heading in parser.headings


def test_offer_no_scripts() -> None:
    """Page has no <script> or <input> tags."""
    parser = _parse_offer_html()
    assert parser.script_tags == 0
    assert parser.input_tags == 0


def test_offer_contact_placeholder() -> None:
    """[CONTACT] appears exactly once as visible text."""
    parser = _parse_offer_html()
    assert parser.contact_count == 1
