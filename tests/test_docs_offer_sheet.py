"""Tests for the printable offer page at docs/site/offer.html."""

from __future__ import annotations

import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "docs" / "site" / "offer.html"

SECTIONS = (
    "who it is for",
    "what an agency gets",
    "what a first pilot looks like",
    "what office does not do",
    "how to start",
)

BANNED_WORDS = (
    "testimonial",
    "review",
    "guarantee",
    "crew",
    "satva",
    "infyom",
    "risonai",
    "ai garage",
    "aryan",
)

FORBIDDEN_TAGS = (
    "form",
    "script",
    "input",
    "iframe",
    "button",
    "link",
    "img",
    "object",
    "embed",
    "base",
)

EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
MAX_WORDS = 700


class _Page(HTMLParser):
    """Small HTML collector: tags, attributes, headings and body text."""

    SKIP = ("head", "style")

    def __init__(self) -> None:
        """Start with empty collections."""
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict]] = []
        self.headings: list[str] = []
        self.chunks: list[str] = []
        self._skip = 0
        self._heading: list[str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        """Record the tag and its attributes."""
        self.tags.append((tag, dict(attrs)))
        if tag in self.SKIP:
            self._skip += 1
        if tag == "h2":
            self._heading = []

    def handle_endtag(self, tag: str) -> None:
        """Close a heading and leave skipped regions."""
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag == "h2" and self._heading is not None:
            self.headings.append(_flat("".join(self._heading)).lower())
            self._heading = None

    def handle_data(self, data: str) -> None:
        """Keep visible text, and heading text."""
        if self._heading is not None:
            self._heading.append(data)
        if not self._skip:
            self.chunks.append(data)

    def body_text(self) -> str:
        """Return the visible page text as one flat string."""
        return _flat("".join(self.chunks))

    def tag_names(self) -> list[str]:
        """Return every tag name seen on the page."""
        return [tag for tag, _ in self.tags]


def _flat(text: str) -> str:
    """Collapse whitespace in a string."""
    return " ".join(text.split())


def parse_page(path: Path | None = None) -> _Page:
    """Parse the offer page and return the collector."""
    source = (path or PAGE).read_text(encoding="utf-8")
    page = _Page()
    page.feed(source)
    page.close()
    return page


def copy_page(tmp_path: Path) -> _Page:
    """Copy the offer page into tmp_path and parse the copy."""
    target = tmp_path / "offer.html"
    shutil.copyfile(PAGE, target)
    return parse_page(target)


def test_page_parses_as_html(office, tmp_path):
    """The page parses and has html, head and body."""
    del office
    page = copy_page(tmp_path)
    names = page.tag_names()
    assert "html" in names
    assert "head" in names
    assert "body" in names
    assert page.body_text()


def test_page_has_the_five_sections(office, tmp_path):
    """The page carries all five offer sections as headings."""
    del office
    headings = copy_page(tmp_path).headings
    for section in SECTIONS:
        assert section in headings


def test_page_shows_the_settled_pilot_price(office, tmp_path):
    """The price Aryan settled is on the page, and the placeholder is gone."""
    del office
    body = copy_page(tmp_path).body_text()
    assert "[PRICE]" not in body
    assert "free two-week pilot" in body and "15,000 a month" in body


def test_page_keeps_the_contact_placeholder(office, tmp_path):
    """[CONTACT] is visible on the page."""
    del office
    assert "[CONTACT]" in copy_page(tmp_path).body_text()


def test_page_has_no_form_script_or_input(office, tmp_path):
    """No form, script, input or other active tag is on the page."""
    del office
    names = copy_page(tmp_path).tag_names()
    for tag in FORBIDDEN_TAGS:
        assert tag not in names


def test_page_has_no_links_to_other_sites(office, tmp_path):
    """No tag points at another site or another file."""
    del office
    page = copy_page(tmp_path)
    for _tag, attrs in page.tags:
        for key, value in attrs.items():
            if key in ("href", "src", "srcset", "data", "action", "poster"):
                assert value is None or value == ""


def test_page_is_self_contained(office, tmp_path):
    """The page needs no outside font, image or stylesheet."""
    del office
    source = PAGE.read_text(encoding="utf-8")
    lowered = source.lower()
    assert "@import" not in lowered
    assert "url(" not in lowered
    assert "<style>" in lowered


def test_page_avoids_banned_words(office, tmp_path):
    """No banned word or named agency or person appears."""
    del office
    text = copy_page(tmp_path).body_text().lower()
    for word in BANNED_WORDS:
        assert word not in text


def test_page_says_office_not_crew(office, tmp_path):
    """The page names Office and never uses the other word."""
    del office
    text = copy_page(tmp_path).body_text().lower()
    assert "office" in text
    assert "crew" not in text


def test_page_has_no_personal_data(office, tmp_path):
    """The page carries no email address or phone number."""
    del office
    text = copy_page(tmp_path).body_text()
    assert EMAIL.search(text) is None
    assert PHONE.search(text) is None


def test_page_is_printable_on_one_a4_sheet(office, tmp_path):
    """The page sets an A4 page and stays short enough to print."""
    del office
    source = PAGE.read_text(encoding="utf-8").lower()
    assert "@page" in source
    assert "a4" in source
    words = copy_page(tmp_path).body_text().split()
    assert 0 < len(words) <= MAX_WORDS


def test_page_mentions_paise_and_the_yes_rule(office, tmp_path):
    """The page keeps the paise and owner's-yes wording."""
    del office
    text = copy_page(tmp_path).body_text().lower()
    assert "paise" in text
    assert "yes" in text
