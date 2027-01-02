import pytest
from datetime import datetime, timezone
from office_os.agency.news_digest import parse, pick, as_job


RSS_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
<title>Test Feed</title>
<link>http://example.com</link>
<description>Test</description>
<item>
<title>Item 1</title>
<link>http://example.com/1</link>
<description>Summary 1</description>
<pubDate>Mon, 01 Jan 2024 12:00:00 +0000</pubDate>
</item>
<item>
<title>Item 2</title>
<link>http://example.com/2</link>
<description>Summary 2</description>
<pubDate>Tue, 02 Jan 2024 12:00:00 +0000</pubDate>
</item>
</channel>
</rss>
"""

ATOM_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>Test Feed</title>
<link href="http://example.com"/>
<updated>2024-01-01T12:00:00Z</updated>
<entry>
<title>Item 1</title>
<link href="http://example.com/1" rel="alternate"/>
<summary>Summary 1</summary>
<published>2024-01-01T12:00:00Z</published>
</entry>
<entry>
<title>Item 2</title>
<link href="http://example.com/2" rel="alternate"/>
<summary>Summary 2</summary>
<published>2024-01-02T12:00:00Z</published>
</entry>
</feed>
"""


def test_parse_rss(office, tmp_path):
    items = parse(RSS_FEED)
    assert len(items) == 2
    assert items[0]['title'] == 'Item 1'
    assert items[0]['url'] == 'http://example.com/1'
    assert items[0]['summary'] == 'Summary 1'
    assert items[0]['published'] == '2024-01-01T12:00:00+00:00'
    assert items[1]['title'] == 'Item 2'
    assert items[1]['url'] == 'http://example.com/2'
    assert items[1]['summary'] == 'Summary 2'
    assert items[1]['published'] == '2024-01-02T12:00:00+00:00'


def test_parse_atom(office, tmp_path):
    items = parse(ATOM_FEED)
    assert len(items) == 2
    assert items[0]['title'] == 'Item 1'
    assert items[0]['url'] == 'http://example.com/1'
    assert items[0]['summary'] == 'Summary 1'
    assert items[0]['published'] == '2024-01-01T12:00:00+00:00'
    assert items[1]['title'] == 'Item 2'
    assert items[1]['url'] == 'http://example.com/2'
    assert items[1]['summary'] == 'Summary 2'
    assert items[1]['published'] == '2024-01-02T12:00:00+00:00'


def test_pick_drops_old(office, tmp_path):
    now = datetime(2024, 1, 3, 12, 0, 0, tzinfo=timezone.utc)
    items = parse(RSS_FEED)
    picked = pick(items, now, 'news', 5)
    # Item 1 is 48h old, item 2 is 24h old -> only item 2 remains
    assert len(picked) == 1
    assert picked[0]['title'] == 'Item 2'


def test_pick_drops_dupes(office, tmp_path):
    now = datetime(2024, 1, 3, 12, 0, 0, tzinfo=timezone.utc)
    items = [
        {'title': 'Same Title', 'url': 'http://example.com/1', 'summary': 's1', 'published': '2024-01-02T12:00:00+00:00'},
        {'title': 'Same Title', 'url': 'http://example.com/2', 'summary': 's2', 'published': '2024-01-02T12:00:00+00:00'},
        {'title': 'Different Title', 'url': 'http://example.com/1', 'summary': 's3', 'published': '2024-01-02T12:00:00+00:00'},
    ]
    picked = pick(items, now, 'news', 5)
    # First two have same title (first 50 chars), third has same url as first
    # Only the first should remain
    assert len(picked) == 1
    assert picked[0]['title'] == 'Same Title'
    assert picked[0]['url'] == 'http://example.com/1'


def test_pick_limits(office, tmp_path):
    now = datetime(2024, 1, 3, 12, 0, 0, tzinfo=timezone.utc)
    items = [
        {'title': 'A', 'url': 'http://example.com/a', 'summary': 's', 'published': '2024-01-02T12:00:00+00:00'},
        {'title': 'B', 'url': 'http://example.com/b', 'summary': 's', 'published': '2024-01-02T11:00:00+00:00'},
        {'title': 'C', 'url': 'http://example.com/c', 'summary': 's', 'published': '2024-01-02T10:00:00+00:00'},
    ]
    # news kind caps at 2
    picked_news = pick(items, now, 'news', 5)
    assert len(picked_news) == 2
    # research kind caps at 1
    picked_research = pick(items, now, 'research', 5)
    assert len(picked_research) == 1
    # most parameter further limits
    picked_most = pick(items, now, 'news', 1)
    assert len(picked_most) == 1
    # newest first
    assert picked_news[0]['title'] == 'A'
    assert picked_news[1]['title'] == 'B'


def test_as_job_news(office, tmp_path):
    item = {
        'title': 'Test Title',
        'url': 'http://example.com/test',
        'summary': 'Test summary',
        'published': '2024-01-01T12:00:00+00:00'
    }
    job = as_job(item, 'news')
    assert job['ref'].startswith('growth:linkedin-news:')
    assert len(job['ref'].split(':')[-1]) == 10
    assert job['title'] == 'Test Title'
    assert job['facts'] == {'title': 'Test Title', 'url': 'http://example.com/test', 'summary': 'Test summary'}
    prompt = job['prompt']
    assert '60 to 150 words' in prompt
    assert 'plain English' in prompt
    assert 'own words' in prompt
    assert '8 words' in prompt
    assert 'Name the source with its URL at the end' in prompt
    assert 'Add no fact that is not in the facts' in prompt
    assert 'no emoji, hashtags, or em dashes' in prompt
    # Ensure banned characters not in prompt
    assert '😀' not in prompt
    assert '#' not in prompt
    assert '—' not in prompt


def test_as_job_research(office, tmp_path):
    item = {
        'title': 'Research Paper',
        'url': 'http://example.com/paper',
        'summary': 'Paper summary',
        'published': '2024-01-01T12:00:00+00:00'
    }
    job = as_job(item, 'research')
    assert job['ref'].startswith('growth:linkedin-research:')
    prompt = job['prompt']
    assert 'Explain the research paper for a non-expert' in prompt
    assert 'Name the source with its URL at the end' in prompt


def test_edge_no_items(office, tmp_path):
    now = datetime(2024, 1, 3, 12, 0, 0, tzinfo=timezone.utc)
    items = [
        {'title': 'Old', 'url': 'http://example.com/old', 'summary': 's', 'published': '2024-01-01T12:00:00+00:00'}
    ]
    picked = pick(items, now, 'news', 5)
    assert picked == []
    # When pick returns empty, no post that day (caller handles this)
    # We just verify pick returns empty list.
