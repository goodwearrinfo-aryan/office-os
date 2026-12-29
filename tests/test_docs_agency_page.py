import re
import pytest

def test_html_parses(office):
    """Validate that the HTML page parses and contains required sections."""
    # Import the HTML file as a string (assumes it is at docs/site/agency.html)
    with open("docs/site/agency.html", "r", encoding="utf-8") as f:
        html = f.read()

    # Basic HTML parsing check – ensure there is a <html> tag and a <body>
    assert re.search(r"<html[^>]*>", html, re.IGNORECASE)
    assert re.search(r"<body[^>]*>", html, re.IGNORECASE)

    # Ensure required sections exist (by heading text)
    assert re.search(r"<h2>What Office Does</h2>", html, re.IGNORECASE)
    assert re.search(r"<h2>How a Pilot Works – Three Plain Steps</h2>", html, re.IGNORECASE)
    assert re.search(r"<h2>Get in Touch</h2>", html, re.IGNORECASE)

    # Ensure placeholders are present
    assert "[PRICE]" in html
    assert "[CONTACT]" in html

    # Ensure no disallowed tags
    assert "<form" not in html.lower()
    assert "<script" not in html.lower()
    assert "<input" not in html.lower()

    # Ensure no external links (http or https)
    assert not re.search(r"https?://", html)

    # Ensure no forbidden words
    forbidden_words = ["testimonial", "review", "client", "client's", "client names"]
    for word in forbidden_words:
        assert not re.search(rf"\b{word}\b", html, re.IGNORECASE)

def test_price_and_contact_placeholders(office):
    """Check that placeholders remain untouched and are visible."""
    with open("docs/site/agency.html", "r", encoding="utf-8") as f:
        html = f.read()

    # Placeholders should be exactly as expected
    assert "[PRICE]" in html
    assert "[CONTACT]" in html

    # Ensure they are styled as placeholders (class "placeholder")
    assert re.search(r'<span class=["\']placeholder["\']>\[PRICE\]</span>', html, re.IGNORECASE)
    assert re.search(r'<span class=["\']placeholder["\']>\[CONTACT\]</span>', html, re.IGNORECASE)

def test_section_counts(office):
    """Verify that exactly three sections are present."""
    with open("docs/site/agency.html", "r", encoding="utf-8") as f:
        html = f.read()

    # Count occurrences of the section header <div class="section">
    section_matches = re.findall(r'<div class=["\']section["\']', html)
    assert len(section_matches) == 3, f"Expected 3 sections, found {len(section_matches)}"

    # Verify each section has a heading (h2) that matches expected text
    expected_titles = [
        "What Office Does",
        "How a Pilot Works – Three Plain Steps",
        "Get in Touch"
    ]
    for title in expected_titles:
        assert re.search(rf"<h2>{re.escape(title)}</h2>", html, re.IGNORECASE)

def test_no_form_or_input(office):
    """Ensure the page contains no form or input elements."""
    with open("docs/site/agency.html", "r", encoding="utf-8") as f:
        html = f.read()

    assert "<form" not in html.lower()
    assert "<input" not in html.lower()

def test_no_external_links(office):
    """Ensure there are no http/https links to other sites."""
    with open("docs/site/agency.html", "r", encoding="utf-8") as f:
        html = f.read()

    # Find all href attributes
    hrefs = re.findall(r'href=["\']([^"\']+)["\']', html)
    for href in hrefs:
        assert not href.startswith(("http://", "https://")), f"External link found: {href}"
