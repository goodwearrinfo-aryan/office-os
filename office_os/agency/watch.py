"""Keep comparing: re-read the agencies' public pages and say what changed.

`check` fetches each page in comparison.SOURCES and PAGES_FILE, reduces it to
its readable lines, and compares them with the last copy kept in
<state>/agency/watch/. New lines that mention a service word (agent, n8n,
WhatsApp, voice, ERP and so on) are reported as possible new offerings, so the
comparison can be updated. Nothing is posted anywhere; it only reads.

`summary` puts that together with today's score for every piece, as one
markdown page (the daily workflow shows it as its job summary).
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from . import comparison
from .store import agency_root

WORDS = re.compile(r"\b(agent|agents|n8n|whatsapp|voice|call|crm|erp|sap|netsuite|odoo|tally|zoho|quickbooks|"
                   r"xero|invoice|reconcil\w*|automation|workflow|chatbot|rag|llm|approval|human|hosting|"
                   r"integration\w*|dashboard|payroll|gst|ocr|api)\b", re.I)
MAX_PAGE = 2_000_000
Fetch = Callable[[str], str]


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "office-os-watch/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read(MAX_PAGE).decode("utf-8", "replace")


def readable_lines(page: str) -> List[str]:
    """Visible text of a page, one trimmed line per block, scripts and styles left out."""
    page = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", page)
    page = re.sub(r"(?i)<(br|/p|/div|/li|/h[1-6]|/tr|/section)\b[^>]*>", "\n", page)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    out, seen = [], set()
    for line in text.splitlines():
        line = " ".join(line.split())
        if 12 <= len(line) <= 300 and line not in seen:
            seen.add(line)
            out.append(line)
    return out


# {"Agency A": "https://..."}: private, in <state>/agency/, never in this repo.
PAGES_FILE = "compare-pages.json"


def pages(settings) -> Dict[str, str]:
    """The pages to re-read: the ones in the code, then the owner's private list."""
    out = dict(comparison.SOURCES)
    try:
        mine = json.loads((Path(agency_root(settings)) / PAGES_FILE).read_text())
    except (OSError, ValueError):
        return out
    if isinstance(mine, dict):
        out.update({str(k): v for k, v in mine.items() if isinstance(v, str)})
    return out


def check(settings, fetch: Optional[Fetch] = None, now: Optional[float] = None) -> List[Dict]:
    fetch = fetch or _fetch
    folder = Path(agency_root(settings)) / "watch"
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for agency, url in pages(settings).items():
        if not url.startswith("https://"):
            results.append({"agency": agency, "status": "no page to watch"})
            continue
        snap = folder / (hashlib.sha256(url.encode()).hexdigest()[:16] + ".json")
        try:
            lines = readable_lines(fetch(url))
        except Exception as exc:
            results.append({"agency": agency, "url": url, "status": f"couldn't read it ({type(exc).__name__})"})
            continue
        before = json.loads(snap.read_text())["lines"] if snap.is_file() else None
        snap.write_text(json.dumps({"url": url, "at": now or time.time(), "lines": lines}))
        if before is None:
            results.append({"agency": agency, "url": url, "status": "first copy kept", "new": []})
            continue
        old = set(before)
        new = [ln for ln in lines if ln not in old]
        hits = [ln for ln in new if WORDS.search(ln)]
        results.append({"agency": agency, "url": url, "new": hits[:20],
                        "status": f"{len(hits)} new line(s) about services" if hits else "no new services"})
    return results


def scores(passed: Iterable[str]) -> List[Dict]:
    passed = set(passed)
    return [comparison.score(p, passed) for p in comparison.THEIRS]


def summary(piece_scores: List[Dict], watch: List[Dict]) -> str:
    lines = ["# Office compared with the agencies", ""]
    ahead = [s["piece"] for s in piece_scores if s["ahead"]]
    lines.append(f"{len(ahead)} of {len(piece_scores)} pieces are ahead: {', '.join(ahead) or 'none'}.")
    lines.append("")
    for s in piece_scores:
        lines.append(f"- **{s['piece']}**: {s['verdict']}")
        for g in s["gaps"]:
            lines.append(f"  - missing: {g['what']} ({g['who']})")
        for u in s["unproven"]:
            lines.append(f"  - not proven: {u['feature']} (test {u['test']})")
    lines += ["", "## The agencies' pages", ""]
    for w in watch:
        lines.append(f"- **{w['agency']}**: {w['status']}")
        for n in w.get("new", [])[:10]:
            lines.append(f"  - {n}")
    return "\n".join(lines) + "\n"
