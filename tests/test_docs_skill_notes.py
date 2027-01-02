"""The how-to notes in docs/skills reach a build worker whole, and outside work keeps its licence."""
from __future__ import annotations

from itertools import combinations
from pathlib import Path

import pytest

from office_os.agency import smart

ROOT = Path(__file__).resolve().parents[1]
NOTES = {s["name"]: s for s in smart.load_skills(ROOT)}


@pytest.mark.parametrize("pair", list(combinations(sorted(NOTES), 2)), ids="+".join)
def test_any_two_notes_fit_in_a_prompt_uncut(pair):
    part = smart.skills_part([NOTES[n] for n in pair])
    for name in pair:
        assert NOTES[name]["text"] in part


def test_a_module_job_gets_the_office_rules_and_the_ecc_lines():
    picked = smart.pick_skills(list(NOTES.values()), "Write office_os/agency/demo.py with tests.",
                               ["office_os/agency/demo.py", "tests/test_agency_demo.py"])
    assert [s["name"] for s in picked] == ["pytest-office", "agency-module"]
    part = smart.skills_part(picked)
    assert "never a dict" in part and "standard library only" in part
    assert part.count("From ECC") == 2


def test_the_ecc_licence_is_kept_and_is_not_a_note():
    text = (ROOT / "docs" / "skills" / "THIRD_PARTY.md").read_text(encoding="utf-8")
    assert "Copyright (c) 2026 Affaan Mustafa" in text
    assert "The above copyright notice and this permission notice shall be included in all" in text
    assert "THIRD_PARTY" not in NOTES
