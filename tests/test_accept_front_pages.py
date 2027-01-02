"""The front page and the contributor guide, as drafts in docs/front. Fixed; skipped until they're written."""
import re
from pathlib import Path

import pytest

D = Path(__file__).resolve().parents[1] / "docs" / "front"
PRIVATE = re.compile(r"mac mini|tailscale|polymarket|openalice|~/office\b|~/ai-office|hugging ?face|/Users/|\bGST\b|₹|good ?wearr|\bcrew\b", re.I)
HYPE = re.compile(r"open[- ]source|revolution|game.?chang|best[- ]in|world.?s first|stars?\b.{0,20}(please|us\b)|\d[\d,]* (users|companies|customers)", re.I)


def read(name):
    f = D / name
    if not f.exists():
        pytest.skip(f"{name} isn't written yet")
    return f.read_text(encoding="utf-8")


def test_the_first_screen_shows_and_starts():
    t = read("README.md")
    top = t[:1500]
    assert t.startswith("# Office\n") and top.count("\n\n") >= 3
    first = t.split("\n\n")[1]
    assert 5 <= len(first.split()) <= 25 and first.endswith(".") and "agent" in first
    assert "![" in top and "docs/front/office.svg" in top, "the moving picture comes before the first heading"
    assert top.index("office.svg") < t.index("\n## ") and "python3 office.pyz" in t[:2200]


def test_what_a_reader_needs_is_there_and_nothing_private():
    t = read("README.md")
    heads = re.findall(r"^## (.+)$", t, re.M)
    assert heads == ["Try it", "Watch your own agents", "Say yes or no", "What you see", "Free and paid", "What it never does", "Help build it", "Licence"]
    for need in ("[LICENCE LINE]", "[TRY IT LINK]", 'python3 office.pyz watch "Scout" -- python3 my_agent.py', 'python3 office.pyz ask "Scout"', "claude-code", "docs/REFERENCE.md", "CONTRIBUTING.md", "Python 3.9"):
        assert need in t, need
    assert not PRIVATE.search(t) and not HYPE.search(t) and "—" not in t
    assert len(t.split()) <= 650 and max(len(x) for x in t.splitlines()) <= 400


def test_the_contributor_guide():
    t = read("CONTRIBUTING.md")
    for need in ("python3 -m pytest -q", "python3 -m office_os.basic", "docs/basic-office.md", "[CONTRIBUTION TERMS]", "first-issues.md", "one change"):
        assert need in t, need
    assert not PRIVATE.search(t) and not HYPE.search(t) and len(t.split()) <= 600


def test_ten_first_issues_a_newcomer_can_finish():
    t = read("first-issues.md")
    issues = re.split(r"^## ", t, flags=re.M)[1:]
    assert len(issues) == 10 and len({i.splitlines()[0] for i in issues}) == 10
    for i in issues:
        for need in ("**What:**", "**Where:** `office_os/basic/", "**Done when:**"):
            assert need in i, i.splitlines()[0]
        assert len(i.split()) <= 90
    assert not PRIVATE.search(t)
