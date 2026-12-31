"""Tests for office_os.agency.news_digest."""

import pytest
from datetime import datetime, timedelta, timezone

from office_os.agency.news_digest import (
    MAX_SUMMARY,
    MAX_AGE_HOURS,
    KIND_CAPS,
    PROMPT,
    RESEARCH_PROMPT,
    _clean,
    _to_iso,
    parse,
    _age_hours,
    _similar,
    pick,
    as_job,
)


# Fixed clock for tests
NOW = datetime(2024, 1, 15, 12, 0, 0, tzinfo=timezone.utc)


def _item(title, url, hours_ago, summary="Summary text", published=None):
    """Create a feed item dict with a given age."""
    if published is None:
        published = (NOW - timedelta(hours=hours_ago)).isoformat()
    return {
        "title": title,
        "url": url,
        "summary": summary,
        "published": published,
    }


def test_parse_rss_feed():
    rss = """<?xml version="1.0"?>
<rss version="2.0">
<channel>
<title>Test Feed</title>
<item>
<title>Item One</title>
<link>https://example.com/1</link>
<description>Description one</description>
<pubDate>Mon, 15 Jan 2024 10:00:00 GMT</pubDate>
</item>
</channel>
</rss>"""
    items = parse(rss)
    assert len(items) == 1
    item = items[0]
    assert item["title"] == "Item One"
    assert item["url"] == "https://example.com/1"
    assert item["summary"] == "Description one"
    assert item["published"] == "2024-01-15T10:00:00+00:00"


def test_parse_atom_feed():
    atom = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>Test Feed</title>
<entry>
<title>Atom Item</title>
<link href="https://example.com/atom"/>
<summary>Atom summary</summary>
<published>2024-01-15T10:00:00Z</published>
</entry>
</feed>"""
    items = parse(atom)
    assert len(items) == 1
    item = items[0]
    assert item["title"] == "Atom Item"
    assert item["url"] == "https://example.com/atom"
    assert item["summary"] == "Atom summary"
    assert item["published"] == "2024-01-15T10:00:00+00:00"


def test_old_items_dropped():
    items = [
        _item("Fresh", "https://a.com/1", 10),
        _item("Old", "https://a.com/2", 40),
    ]
    kept = pick(items, NOW, "news", 10)
    assert len(kept) == 1
    assert kept[0]["title"] == "Fresh"


def test_duplicates_dropped():
    items = [
        _item("First", "https://a.com/1", 1),
        _item("First again", "https://a.com/1", 2),  # same url
        _item("Second", "https://a.com/2", 1),
        _item("Second similar", "https://a.com/3", 1),  # near-identical title
    ]
    kept = pick(items, NOW, "news", 10)
    assert len(kept) == 2
    urls = {i["url"] for i in kept}
    assert urls == {"https://a.com/1", "https://a.com/2"}


def test_news_limit():
    items = [_item(f"Item {i}", f"https://a.com/{i}", 1) for i in range(5)]
    kept = pick(items, NOW, "news", 10)
    assert len(kept) == KIND_CAPS["news"]


def test_research_limit():
    items = [_item(f"Item {i}", f"https://a.com/{i}", 1) for i in range(5)]
    kept = pick(items, NOW, "research", 10)
    assert len(kept) == KIND_CAPS["research"]


def test_summary_capped_1500():
    long_text = "word " * 400  # 2000 chars
    items = [_item("Long", "https://a.com/long", 1, summary=long_text)]
    kept = pick(items, NOW, "news", 10)
    assert len(kept[0]["summary"]) <= MAX_SUMMARY


def test_published_iso_or_empty():
    # Item with valid date
    item = _item("Valid", "https://a.com/1", 1)
    assert item["published"].endswith("+00:00")
    # Item with no date
    item_no_date = _item("No date", "https://a.com/2", 1, published="")
    assert item_no_date["published"] == ""


def test_job_facts_only():
    item = _item("Title", "https://a.com/1", 1, summary="Summary")
    job = as_job(item, "news")
    assert job["facts"] == {
        "title": "Title",
        "url": "https://a.com/1",
        "summary": "Summary",
    }
    # Ensure no extra keys
    assert set(job["facts"].keys()) == {"title", "url", "summary"}


def test_job_prompt_rules():
    item = _item("Title", "https://a.com/1", 1, summary="Summary")
    job_news = as_job(item, "news")
    job_research = as_job(item, "research")
    for job in (job_news, job_research):
        prompt = job["prompt"]
        # Word count bounds are enforced by the writer, but prompt states them
        assert "60 to 150 words" in prompt
        assert "no emoji" in prompt
        assert "no hashtags" in prompt
        assert "no em dashes" in prompt
        assert "source with its url at the end" in prompt
        assert "Add no fact that is not in the facts" in prompt
        assert "This is a draft; Office will not post it." in prompt
    # Research prompt mentions non-expert
    assert "non-expert" in job_research["prompt"]
    assert "non-expert" not in job_news["prompt"]


def test_no_post_when_empty():
    items = [_item("Old", "https://a.com/1", 40)]
    kept = pick(items, NOW, "news", 10)
    assert kept == []
    # as_job with None returns None
    assert as_job(None, "news") is None
