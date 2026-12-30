"""Read the open pull requests of a public GitHub repository, so the crew can review them.

Read only: it lists the open PRs and each one's changed files through GitHub's REST API,
with an optional token from GITHUB_TOKEN for a higher rate limit. It never comments,
approves, merges or pushes. A PR's text is someone else's writing, so the models get it
as material to review, and whatever they write stays on the dashboard.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

API = "https://api.github.com"
REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
DIFF_CHARS = 5000   # what one review sees of the changes, at most
FILE_CHARS = 2500   # of each file's patch
MAX_PARTS = 3       # a big PR is reviewed in up to this many parts, so less of it is cut off
Fetch = Callable[[str], Any]


class PRWatchError(RuntimeError):
    pass


def _http(token: str = "") -> Fetch:
    def get(url: str) -> Any:
        if not url.startswith(API + "/"):
            raise PRWatchError("only GitHub's API is read")
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "office-os-crew",
                   "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:  # nosec B310 - fixed https host above
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise PRWatchError(f"GitHub answered {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise PRWatchError(f"couldn't read GitHub ({type(exc).__name__})") from None
    return get


def diff_text(files: List[Dict[str, Any]], limit: int = DIFF_CHARS) -> str:
    """The changed files, biggest first, each with the start of its patch, within `limit`."""
    files = sorted(files, key=lambda f: -(int(f.get("additions", 0)) + int(f.get("deletions", 0))))
    head = "Files: " + ", ".join(f"{f.get('filename')} (+{f.get('additions', 0)}/-{f.get('deletions', 0)})"
                                 for f in files[:30])
    out, used = [head[:1200]], len(head[:1200])
    for f in files:
        patch = (f.get("patch") or "")[:FILE_CHARS]
        if not patch:
            continue
        block = f"\n--- {f.get('filename')}\n{patch}"
        if used + len(block) > limit:
            break
        out.append(block)
        used += len(block)
    return "".join(out)


def diff_parts(files: List[Dict[str, Any]], limit: int = DIFF_CHARS, most: int = MAX_PARTS) -> List[str]:
    """The changes split into up to `most` parts of about `limit` characters, biggest files first.
    Every part starts with the full list of files, so each review knows what else changed."""
    files = sorted(files, key=lambda f: -(int(f.get("additions", 0)) + int(f.get("deletions", 0))))
    head = ("Files: " + ", ".join(f"{f.get('filename')} (+{f.get('additions', 0)}/-{f.get('deletions', 0)})"
                                  for f in files[:30]))[:1200]
    parts: List[str] = []
    cur, used = [head], len(head)
    for f in files:
        patch = (f.get("patch") or "")[:FILE_CHARS]
        if not patch:
            continue
        block = f"\n--- {f.get('filename')}\n{patch}"
        if used + len(block) > limit and len(cur) > 1:
            parts.append("".join(cur))
            if len(parts) >= most:
                return parts
            cur, used = [head], len(head)
        cur.append(block)
        used += len(block)
    parts.append("".join(cur))
    return parts[:most]


def open_prs(repo: str, fetch: Optional[Fetch] = None, token: str = "", most: int = 20) -> List[Dict[str, Any]]:
    """The newest `most` open PRs, each with its number, title, head, a short description and diff."""
    if not REPO_RE.match(repo or ""):
        raise PRWatchError("the repository should look like owner/name")
    get = fetch or _http(token)
    prs = get(f"{API}/repos/{repo}/pulls?state=open&per_page=50&sort=updated&direction=desc") or []
    out = []
    for p in prs[:max(0, most)]:
        n = int(p["number"])
        try:
            files = get(f"{API}/repos/{repo}/pulls/{n}/files?per_page=100") or []
        except PRWatchError:
            files = []
        out.append({"number": n, "title": str(p.get("title", ""))[:200],
                    "head": str((p.get("head") or {}).get("sha", ""))[:12],
                    "base": str((p.get("base") or {}).get("ref", ""))[:100],
                    "draft": bool(p.get("draft")), "about": str(p.get("body") or "")[:800],
                    "diff": diff_text(files), "diffs": diff_parts(files), "files": len(files)})
    return out
