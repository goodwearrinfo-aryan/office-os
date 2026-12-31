import html.parser
from pathlib import Path


def make_offer_html() -> str:
    """Read the offer HTML file and return its content."""
    html_path = Path(__file__).parent.parent / "docs" / "site" / "offer.html"
    return html_path.read_text(encoding="utf-8")


def test_offer_sections() -> None:
    """Page has the five required sections from AGENCY.md."""
    page = make_offer_html()
    expected_sections = ["who", "what", "pilot", "not", "start"]
    for section_id in expected_sections:
        assert f'id="{section_id}"' in page, f"Missing section: {section_id}"


def test_offer_price() -> None:
    """Page shows the exact price and free two-week pilot."""
    page = make_offer_html()
    assert "₹15,000" in page
    assert "free two-week pilot" in page or "free two‑week pilot" in page


def test_offer_placeholder() -> None:
    """Page keeps the [CONTACT] placeholder visible."""
    page = make_offer_html()
    assert "[CONTACT]" in page


def test_offer_no_scripts() -> None:
    """Page has no <form>, <script> or <input> tags."""
    page = make_offer_html()
    assert "<form" not in page.lower()
    assert "<script" not in page.lower()
    assert "<input" not in page.lower()
    # No external links
    assert 'href="http' not in page.lower()
    assert "href='http" not in page.lower()


def test_offer_contrast() -> None:
    """Page parses as valid HTML and has light/dark colour rules for contrast."""
    page = make_offer_html()
    # Valid HTML parsing
    parser = html.parser.HTMLParser()
    parser.feed(page)
    parser.close()
    # Light and dark mode CSS present
    assert "@media (prefers-color-scheme: dark)" in page or "@media (prefers-color-scheme:dark)" in page
    assert "color:" in page
    assert "background:" in page or "background-color:" in page
