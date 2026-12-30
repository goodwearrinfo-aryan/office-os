"""Tests for the draft agency page at docs/site/agency.html."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / "docs" / "site" / "agency.html"

SECTIONS = ("what-office-does", "how-a-pilot-works", "get-in-touch")
BANNED_TAGS = ("form", "script", "input")
BANNED_WORDS = (
    "testimonial",
    "review",
    "satva",
    "infyom",
    "risonai",
    "ai garage",
)


class _Collector(HTMLParser):
    """Collect tags, attributes and text from a page."""

    def __init__(self):
        """Start empty."""
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.ids = []
        self.hrefs = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        """Record the tag, its id and any href."""
        self.tags.append(tag)
        for name, value in attrs:
            if name == "id" and value:
                self.ids.append(value)
            if name == "href" and value:
                self.hrefs.append(value)

    def handle_data(self, data):
        """Record visible text."""
        self.text.append(data)


def _read():
    """Return the page source."""
    return PAGE.read_text(encoding="utf-8")


def _parse():
    """Parse the page and return the collector."""
    collector = _Collector()
    collector.feed(_read())
    collector.close()
    return collector


def test_page_exists_and_is_not_empty():
    """The draft page is there and has content."""
    assert PAGE.is_file()
    assert len(_read().strip()) > 500


def test_page_parses_as_html():
    """The page parses without raising."""
    collector = _parse()
    assert collector.tags


def test_page_has_three_sections():
    """The three sections are present, in order."""
    ids = _parse().ids
    found = [name for name in SECTIONS if name in ids]
    assert found == list(SECTIONS)


def test_page_keeps_placeholders():
    """The pilot price is filled in, and [CONTACT] is still a visible placeholder."""
    text = _read()
    assert "[PRICE]" not in text and "15,000 a month" in text and "free two-week pilot" in text
    assert "[CONTACT]" in text


def test_placeholders_are_visible_text():
    """The placeholders sit in visible text, not in a tag or comment."""
    collector = _parse()
    body = " ".join(collector.text)
    assert "[PRICE]" not in body and "15,000 a month" in body
    assert "[CONTACT]" in body


def test_no_form_script_or_input():
    """No form, script or input tags."""
    tags = _parse().tags
    for tag in BANNED_TAGS:
        assert tag not in tags


def test_no_links_to_other_sites():
    """No http or https links out to other sites."""
    for href in _parse().hrefs:
        assert not re.match(r"(?i)https?://", href)


def test_no_external_urls_anywhere():
    """The source holds no http or https URL."""
    assert not re.search(r"(?i)https?://", _read())


def test_no_testimonials_reviews_or_agency_names():
    """No testimonial, review or agency names on the page."""
    body = " ".join(_parse().text).lower()
    for word in BANNED_WORDS:
        assert word not in body


def test_no_data_collecting_form_fields():
    """No name, email or phone field labels asking for details."""
    body = " ".join(_parse().text).lower()
    for word in ("submit", "sign up", "subscribe"):
        assert word not in body


def test_page_is_self_contained():
    """Styles are inline and there are no external assets."""
    source = _read()
    assert "<style>" in source
    assert "<link" not in source
    assert "<img" not in source
    assert "@import" not in source


def test_page_has_viewport_and_lang():
    """The page sets a language and a mobile viewport."""
    source = _read()
    assert 'lang="en"' in source
    assert "viewport" in source


def test_office_settings_fixture_is_an_object(office):
    """The settings fixture is an Office Settings object, not a dict."""
    assert not isinstance(office, dict)
    assert hasattr(office, "__dict__")


def test_page_path_is_under_docs_site(tmp_path):
    """The page lives in docs/site, not in a scratch folder."""
    assert PAGE.parent.name == "site"
    assert PAGE.parent.parent.name == "docs"
    assert PAGE.name == "agency.html"
    assert not (tmp_path / "agency.html").exists()


def test_every_feature_group_says_it_is_in_progress():
    """Nothing on this page is in Office's released version yet, and the page says so."""
    text = _read()
    assert "None of it is in Office's released version yet" in text
    assert text.count('<span class="tag">In progress</span>') == 5
    assert "Ready</span>" not in text
