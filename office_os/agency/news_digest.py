import xml.etree.ElementTree as ET
import re
import hashlib
from datetime import datetime, timezone
from html import unescape


def parse(feed_xml: str) -> list[dict]:
    """Parse RSS 2.0 or Atom feed XML into list of items with title, url, summary, published."""
    root = ET.fromstring(feed_xml)
    items = []

    if root.tag == 'rss' or root.tag.endswith('}rss'):
        for item_elem in root.findall('.//item'):
            title = _get_text(item_elem, 'title')
            url = _get_text(item_elem, 'link')
            summary = _get_text(item_elem, 'description') or _get_text(item_elem, 'content:encoded')
            published = _get_text(item_elem, 'pubDate')
            items.append({
                'title': title,
                'url': url,
                'summary': _clean_summary(summary),
                'published': _parse_date(published)
            })
    else:
        ns = '{http://www.w3.org/2005/Atom}'
        for entry in root.findall(f'.//{ns}entry'):
            title = _get_text(entry, f'{ns}title')
            url = ''
            for link in entry.findall(f'{ns}link'):
                if link.get('rel') in (None, 'alternate'):
                    url = link.get('href', '')
                    break
            summary = _get_text(entry, f'{ns}summary') or _get_text(entry, f'{ns}content')
            published = _get_text(entry, f'{ns}published') or _get_text(entry, f'{ns}updated')
            items.append({
                'title': title,
                'url': url,
                'summary': _clean_summary(summary),
                'published': _parse_date(published)
            })
    return items


def _get_text(elem, tag: str) -> str:
    child = elem.find(tag)
    if child is not None and child.text:
        return unescape(child.text.strip())
    return ''


def _clean_summary(text: str) -> str:
    """Remove HTML tags, unescape entities, normalize whitespace, limit to 1500 chars."""
    if not text:
        return ''
    clean = re.sub(r'<[^>]+>', '', text)
    clean = unescape(clean)
    clean = ' '.join(clean.split())
    return clean[:1500]


def _parse_date(date_str: str) -> str:
    """Parse date string to UTC ISO format, return '' on failure."""
    if not date_str:
        return ''
    formats = [
        '%a, %d %b %Y %H:%M:%S %z',
        '%a, %d %b %Y %H:%M:%S %Z',
        '%Y-%m-%dT%H:%M:%S%z',
        '%Y-%m-%dT%H:%M:%SZ',
        '%Y-%m-%dT%H:%M:%S.%f%z',
        '%Y-%m-%dT%H:%M:%S.%fZ',
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(date_str.strip(), fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat()
        except ValueError:
            continue
    return ''


def pick(items: list[dict], now: datetime, kind: str, most: int) -> list[dict]:
    """Keep items from last 36 hours, drop duplicates by url and near-identical title, return at most most, newest first."""
    if not items:
        return []

    cutoff = now.timestamp() - 36 * 3600
    recent = []
    for item in items:
        pub = item.get('published', '')
        if pub:
            try:
                dt = datetime.fromisoformat(pub.replace('Z', '+00:00'))
                if dt.timestamp() >= cutoff:
                    recent.append(item)
            except ValueError:
                pass

    seen_urls = set()
    deduped = []
    for item in recent:
        url = item.get('url', '')
        if url and url not in seen_urls:
            seen_urls.add(url)
            deduped.append(item)
        elif not url:
            deduped.append(item)

    seen_titles = set()
    final = []
    for item in deduped:
        title_key = item.get('title', '').lower().strip()[:50]
        if title_key and title_key not in seen_titles:
            seen_titles.add(title_key)
            final.append(item)
        elif not title_key:
            final.append(item)

    final.sort(key=lambda x: x.get('published', ''), reverse=True)

    if kind == 'news':
        limit = min(most, 2)
    elif kind == 'research':
        limit = min(most, 1)
    else:
        limit = most

    return final[:limit]


def as_job(item: dict, kind: str) -> dict:
    """Create a job dict for LinkedIn post generation."""
    url = item.get('url', '')
    url_hash = hashlib.sha256(url.encode()).hexdigest()[:10]
    ref = f'growth:linkedin-{kind}:{url_hash}'

    facts = {
        'title': item.get('title', ''),
        'url': url,
        'summary': item.get('summary', '')
    }

    if kind == 'news':
        prompt = (
            "Write one LinkedIn post of 60 to 150 words in plain English, in your own words. "
            "Do not copy any sentence longer than 8 words from the source. "
            "Explain the item simply. Name the source with its URL at the end. "
            "Add no fact that is not in the facts below. "
            "Use no emoji, hashtags, or em dashes."
        )
    else:
        prompt = (
            "Write one LinkedIn post of 60 to 150 words in plain English, in your own words. "
            "Do not copy any sentence longer than 8 words from the source. "
            "Explain the research paper for a non-expert. Name the source with its URL at the end. "
            "Add no fact that is not in the facts below. "
            "Use no emoji, hashtags, or em dashes."
        )

    return {
        'ref': ref,
        'title': item.get('title', ''),
        'prompt': prompt,
        'facts': facts
    }
