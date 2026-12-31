"""A module under office_os/agency that nothing in office_os or deploy names is dead weight.
The list below holds the ones known on Dec 31 2026, each with why. This is a check run by hand
(OFFICE_CHECK_UNUSED=1 pytest tests/test_no_new_unused_modules.py), not on every build: each
worker job adds a new module that is joined later, so in the build loop it failed every build."""
import os
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("OFFICE_CHECK_UNUSED") != "1",
                                reason="a check run by hand when joining modules, not in every build")

ROOT = Path(__file__).resolve().parents[1]
AGENCY = ROOT / "office_os" / "agency"

ON_PURPOSE = {
    "standing_approvals": "kept off until the owner switches it on",
    "night_shift": "kept off by the owner's rule",
    "approval_advisor": "suggest-only, waits for the Approvals screen",
    "repo_fix": "joins the morning trading check after its first real report",
    "news_digest": "joins the daily LinkedIn draft seed",
    "docs_report": "a command-line tool, run by hand",
}
NOT_JOINED_YET = set("""
agency_billing approvals_batch budget_split build_alerts build_cache build_lessons check_streak client_portal
client_reports competitor_watch costmeter dash_extras debate demo_stories demo_workspace fix_advisor folder_inbox
gepa_nightly injection job_controls job_schedule lintstep listing_check listing_writer memory_search model_pulse
onboarding order_profit overview owner_mind prompt_limit question_box queue_stats reel_scripts rehearsal request_form
restore_drill returns_risk review_gate runplan safety_page scope_writer settlements shop_test skillcheck standup
stock_planner testfirst toolbox voice_cmds weekly_demo
""".split())


def _unused():
    texts = {}
    for base in ("office_os", "deploy"):
        for f in (ROOT / base).rglob("*"):
            if f.is_file() and f.suffix in (".py", ".js", ".html", ".sh", ".toml", ".yml", ".json"):
                texts[f] = f.read_text(encoding="utf-8", errors="replace")
    out = set()
    for f in AGENCY.glob("*.py"):
        name = f.stem
        if name == "__init__":
            continue
        word = re.compile(r"\b" + re.escape(name) + r"\b")
        if not any(word.search(t) for p, t in texts.items() if p != f):
            out.add(name)
    return out


def test_no_new_module_goes_unused():
    known = set(ON_PURPOSE) | NOT_JOINED_YET
    new = sorted(_unused() - known)
    assert new == [], f"nothing in Office uses {new}: join it, or list it here with why"


def test_the_list_shrinks_as_modules_are_joined():
    joined = sorted((set(ON_PURPOSE) | NOT_JOINED_YET) - _unused())
    assert joined == [], f"{joined} are used now: take them off this test's lists"
