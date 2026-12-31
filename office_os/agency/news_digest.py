"""Office news digest: read a feed, pick fresh items, draft a LinkedIn job.

Office only reads feeds and builds draft jobs. Nothing is posted or sent.
"""

import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

MAX_SUMMARY = 1500
MAX_AGE_HOURS = 36
KIND_CAPS = {"news": 2, "research": 1}

PROMPT = (
    "Write one LinkedIn post of 60 to 150 words in plain English, in your own "
    "words. Do not copy any sentence longer than 8 words from the facts. "
    "Explain the item simply. Name the source with its url at the end. "
    "Add no fact that is not in the facts. Use no emoji, no hashtags and "
    "no em dashes. This is a draft; Office will not post it."
)

RESEARCH_PROMPT = (
    "Write one LinkedIn post of 60 to 150 words in plain English, in your own "
    "words. Do not copy any sentence longer than 8 words from the facts. "
    "Explain the research paper for a non-expert, simply. Name the source "
    "with its url at the end. Add no fact that is not in the facts. Use "
    "no emoji, no hashtags and no em dashes. This is a draft; Office will "
    "not post it."
)


def _clean(text):
    """Strip tags and extra spaces from a feed text node."""
    if text is None:
        return ""
    return re.sub(r"\s+", " ", "".join(text.itertext())).strip()


def _to_iso(date_text):
    """Turn a feed date into a UTC ISO string, or '' if unparseable."""
    date_text = (date_text or "").strip()
    if not date_text:
        return ""
    try:
        parsed = datetime.fromisoformat(date_text.replace("Z", "+00:00"))
    except ValueError:
        try:
            from email.utils import parsedate_to_datetime

            parsed = parsedate_to_datetime(date_text)
        except (TypeError, ValueError):
            return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def parse(feed_xml):
    """Parse an RSS 2.0 or Atom feed into items."""
    root = ET.fromstring(feed_xml)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    items = []
    for entry in root.iter("item"):
        items.append(
            {
                "title": _clean(entry.find("title")),
                "url": _clean(entry.find("link")),
                "summary": _clean(entry.find("description"))[:MAX_SUMMARY],
                "published": _to_iso(_clean(entry.find("pubDate"))),
            }
        )
    for entry in root.findall("atom:entry", ns):
        link = entry.find("atom:link", ns)
        url = link.get("href", "") if link is not None else ""
        items.append(
            {
                "title": _clean(entry.find("atom:title", ns)),
                "url": url,
                "summary": _clean(entry.find("atom:summary", ns))[:MAX_SUMMARY],
                "published": _to_iso(_clean(entry.find("atom:published", ns))),
            }
        )
    return items


def _age_hours(item, now):
    """Hours since the item was published, or None if unknown."""
    if not item.get("published"):
        return None
    try:
        published = datetime.fromisoformat(item["published"])
    except ValueError:
        return None
    return (now - published).total_seconds() / 3600.0


def _similar(title_a, title_b):
    """True when two titles are near-identical."""
    words = lambda t: set(re.findall(r"[a-z0-9]+", t.lower()))
    a, b = words(title_a), words(title_b)
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= 0.8


def pick(items, now, kind, most):
    """Keep items from the last 36 hours, deduped, newest first, capped."""
    fresh = []
    for item in items:
        age = _age_hours(item, now)
        if age is None or age < 0 or age >= MAX_AGE_HOURS:
            continue
        fresh.append(item)
    fresh.sort(key=lambda i: i["published"], reverse=True)
    kept = []
    for item in fresh:
        if any(i["url"] == item["url"] for i in kept):
            continue
        if any(_similar(i["title"], item["title"]) for i in kept):
            continue
        # Cap summary at MAX_SUMMARY for safety
        capped = {**item, "summary": item["summary"][:MAX_SUMMARY]}
        kept.append(capped)
    cap = min(most, KIND_CAPS.get(kind, most))
    return kept[:cap]


def as_job(item, kind):
    """Build a draft LinkedIn job from one item."""
    if not item:
        return None
    digest = hashlib.sha256(item["url"].encode("utf-8")).hexdigest()[:10]
    prompt = RESEARCH_PROMPT if kind == "research" else PROMPT
    return {
        "ref": "growth:linkedin-%s:%s" % (kind, digest),
        "title": item["title"],
        "prompt": prompt,
        "facts": {
            "title": item["title"],
            "url": item["url"],
            "summary": item["summary"][:MAX_SUMMARY],
        },
    }
