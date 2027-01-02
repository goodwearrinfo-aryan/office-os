import pytest
from office_os.dost_practice_panel import panel_html


def test_escaping_script() -> None:
    """HTML special characters in version are escaped."""
    data = {"version": "<script>alert(1)</script>", "rounds": []}
    html_out = panel_html(data)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "<script>" not in html_out


def test_empty_state() -> None:
    """Empty dict yields the empty-state message."""
    html_out = panel_html({})
    assert html_out == '<section id="dost-practice">No practice rounds yet.</section>'


def test_five_rounds() -> None:
    """At most five rounds are shown; kept wording is correct; missing fields become dashes."""
    rounds = [
        {"when": "2024-01-01", "what": "guide", "score_before": 10, "score_after": 12, "kept": True},
        {"when": "2024-01-02", "what": "examples", "score_before": 12, "score_after": 11, "kept": False},
        {"when": "2024-01-03", "what": "level", "score_before": 11, "score_after": 13, "kept": True},
        {"when": "2024-01-04", "what": "guide", "score_before": 13, "score_after": 14, "kept": True},
        {"when": "2024-01-05", "what": "examples", "score_before": 14, "score_after": 15, "kept": False},
        {"when": "2024-01-06", "what": "level", "score_before": 15, "score_after": 16, "kept": True},  # 6th, should be omitted
    ]
    data = {"version": 3, "rounds": rounds}
    html_out = panel_html(data)

    # Count round lines (each starts with two spaces)
    round_lines = [line for line in html_out.splitlines() if line.startswith("  ")]
    assert len(round_lines) == 5

    # Check kept wording
    assert "kept" in round_lines[0]
    assert "not kept" in round_lines[1]
    # Missing field becomes dash
    incomplete = {"when": "t", "what": "x"}  # no scores, no kept
    html_out2 = panel_html({"rounds": [incomplete]})
    assert "before: -" in html_out2
    assert "after: -" in html_out2
    assert "— -" in html_out2  # kept field missing becomes dash


def test_newest_line() -> None:
    """Newest round's before and after scores appear in a single line."""
    rounds = [
        {"when": "2024-01-02", "what": "b", "score_before": 5, "score_after": 7, "kept": True},
        {"when": "2024-01-01", "what": "a", "score_before": 3, "score_after": 4, "kept": False},
    ]
    data = {"rounds": rounds}
    html_out = panel_html(data)
    lines = html_out.splitlines()
    # The line before </section> should be the newest line
    newest_line = lines[-2]
    assert newest_line == "Newest — before: 5 — after: 7"
