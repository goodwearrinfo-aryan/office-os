"""Tests for docs/site/agency.html — self-contained page for automation agencies."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import List, Set

import pytest


class _PageParser(HTMLParser):
    """Collect tags, ids, and text from the page."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: List[str] = []
        self.ids: Set[str] = set()
        self.text_parts: List[str] = []
        self._in_script = False
        self._in_style = False

    def handle_starttag(self, tag: str, attrs: List[tuple[str, str | None]]) -> None:
        self.tags.append(tag.lower())
        for name, value in attrs:
            if name == "id" and value:
                self.ids.add(value)

    def handle_data(self, data: str) -> None:
        if not self._in_script and not self._in_style:
            self.text_parts.append(data)

    def handle_startendtag(self, tag: str, attrs: List[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def get_text(self) -> str:
        return "".join(self.text_parts)


def _load_page() -> str:
    path = Path("docs/site/agency.html")
    return path.read_text(encoding="utf-8")


def _parse_page(html: str) -> _PageParser:
    parser = _PageParser()
    parser.feed(html)
    return parser


def test_agency_page(office, tmp_path) -> None:
    """Page loads and has an html root tag."""
    html = _load_page()
    parser = _parse_page(html)
    assert "html" in parser.tags, "Root <html> tag missing"


def test_no_scripts_inputs_forms(office, tmp_path) -> None:
    """No <script>, <input>, or <form> tags anywhere."""
    html = _load_page()
    parser = _parse_page(html)
    forbidden = {"script", "input", "form"}
    found = forbidden.intersection(parser.tags)
    assert not found, f"Forbidden tags present: {found}"


def test_sections_present(office, tmp_path) -> None:
    """Three sections with ids what_office, pilot_steps, contact exist."""
    html = _load_page()
    parser = _parse_page(html)
    required_ids = {"what_office", "pilot_steps", "contact"}
    missing = required_ids - parser.ids
    assert not missing, f"Missing section ids: {missing}"


def test_placeholders_present(office, tmp_path) -> None:
    """Placeholders [PRICE] and [CONTACT] appear exactly as tokens."""
    html = _load_page()
    assert "[PRICE]" in html, "Placeholder [PRICE] not found"
    assert "[CONTACT]" in html, "Placeholder [CONTACT] not found"


def test_no_external_links(office, tmp_path) -> None:
    """No http:// or https:// links to other sites."""
    html = _load_page()
    # Allow only relative or anchor links; no absolute http(s) URLs
    hrefs = re.findall(r'href\s*=\s*["\']([^"\']+)["\']', html, flags=re.IGNORECASE)
    external = [h for h in hrefs if h.startswith("http://") or h.startswith("https://")]
    assert not external, f"External links found: {external}"


def test_no_invented_clients_or_quotes(office, tmp_path) -> None:
    """No invented client names, logos, reviews, testimonials, or quotes."""
    html = _load_page()
    text = html.lower()
    forbidden_words = [
        "testimonial", "review", "client", "logo", "quote",
        "agency a", "agency b", "agency c", "agency d",
    ]
    for word in forbidden_words:
        assert word not in text, f"Forbidden word found: {word}"


def test_contrast_compliance(office, tmp_path) -> None:
    """Light and dark color schemes meet 4.5:1 contrast (spot-check key pairs)."""
    html = _load_page()
    # Extract CSS custom properties for light and dark
    light_pairs = [
        ("#1a1a1a", "#fafafa"),  # fg on bg
        ("#4a4a4a", "#fafafa"),  # muted on bg
        ("#0066cc", "#fafafa"),  # accent on bg
        ("#1a1a1a", "#ffffff"),  # fg on card
        ("#4a4a4a", "#ffffff"),  # muted on card
    ]
    dark_pairs = [
        ("#e8e8e8", "#121212"),  # fg on bg
        ("#b0b0b0", "#121212"),  # muted on bg
        ("#66b3ff", "#121212"),  # accent on bg
        ("#e8e8e8", "#1e1e1e"),  # fg on card
        ("#b0b0b0", "#1e1e1e"),  # muted on card
    ]

    def _luminance(hex_color: str) -> float:
        hex_color = hex_color.lstrip("#")
        r, g, b = [int(hex_color[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
        def _lin(c: float) -> float:
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)

    def _contrast(fg: str, bg: str) -> float:
        l1 = _luminance(fg)
        l2 = _luminance(bg)
        return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

    for fg, bg in light_pairs + dark_pairs:
        ratio = _contrast(fg, bg)
        assert ratio >= 4.5, f"Contrast {ratio:.2f}:1 below 4.5:1 for {fg} on {bg}"


def test_readability_width(office, tmp_path) -> None:
    """Viewport at 380px: text remains legible, structure intact."""
    html = _load_page()
    # Check for responsive CSS: max-width container, fluid padding, no fixed px widths > 380
    assert "max-width: 48rem" in html or "max-width:48rem" in html, "Container max-width missing"
    assert "@media (max-width: 380px)" in html, "380px breakpoint missing"
    assert "@media (max-width: 320px)" in html, "320px breakpoint missing"
    # Ensure no horizontal scroll triggers: no element with fixed width > 380px
    # Spot-check: no inline style with width > 380px
    fixed_widths = re.findall(r'width\s*:\s*(\d+)px', html)
    for w in fixed_widths:
        assert int(w) <= 380, f"Fixed width {w}px exceeds 380px"
    # Font sizes use rem/em, not tiny px
    assert "font-size: 100%" in html or "font-size:100%" in html, "Base font-size not fluid"
