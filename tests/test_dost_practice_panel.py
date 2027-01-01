from __future__ import annotations

import pytest

from office_os.dost_practice_panel import panel_html


def test_escaping_script(office, tmp_path):
    """HTML special characters in data are escaped in output."""
    data = {
        "version": 2,
        "rounds": [
            {
                "when": "2024-01-15T10:00:00",
                "attempt": "<script>alert(1)</script>",
                "before": 50,
                "after": 55,
                "kept": True,
            }
        ],
    }
    html_out = panel_html(data)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "<script>" not in html_out


def test_empty_state(office, tmp_path):
    """Empty dict yields the empty-state message."""
    html_out = panel_html({})
    assert html_out == '<section id="dost-practice">No practice rounds yet.</section>'


def test_five_rounds_limit(office, tmp_path):
    """Only the last five rounds are shown when more exist."""
    rounds = [
        {"when": f"2024-01-{i:02d}T10:00:00", "attempt": f"try{i}", "before": 10, "after": 20, "kept": True}
        for i in range(1, 7)  # six rounds
    ]
    data = {"version": 1, "rounds": rounds}
    html_out = panel_html(data)
    # Should contain rounds 2-6 (last five), not round 1
    assert "try1" not in html_out
    for i in range(2, 7):
        assert f"try{i}" in html_out
    # Count round lines (each round produces one line after "Last 5 rounds:")
    round_lines = [line for line in html_out.split("\n") if "|" in line and "try" in line]
    assert len(round_lines) == 5


def test_kept_not_kept(office, tmp_path):
    """Kept rounds show 'kept', not kept show 'not kept', missing shows dash."""
    data = {
        "version": 3,
        "rounds": [
            {"when": "2024-01-01", "attempt": "a", "before": 10, "after": 20, "kept": True},
            {"when": "2024-01-02", "attempt": "b", "before": 10, "after": 15, "kept": False},
            {"when": "2024-01-03", "attempt": "c", "before": 10, "after": 12},  # missing kept
        ],
    }
    html_out = panel_html(data)
    assert "kept" in html_out
    assert "not kept" in html_out
    # The third round should show dash for kept
    assert "| —" in html_out or "| — |" in html_out or html_out.count("—") >= 1
