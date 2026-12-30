from __future__ import annotations

import pytest

from office_os.agency.pm_drift import (
    PmDriftError,
    DriftResult,
    read,
    check,
    line,
)


def test_read_parses_csv(office, tmp_path):
    csv_data = "day,trades,pnl,win_rate,avg_edge\n2024-01-01,10,1000,60.0,0.05\n2024-01-02,8,500,50.0,0.03"
    rows = read(csv_data)
    assert len(rows) == 2
    assert rows[0] == {"day": "2024-01-01", "trades": 10, "pnl": 1000, "win_rate": 60.0, "avg_edge": 0.05}
    assert rows[1] == {"day": "2024-01-02", "trades": 8, "pnl": 500, "win_rate": 50.0, "avg_edge": 0.03}


def test_read_parses_json(office, tmp_path):
    json_data = '[{"day": "2024-01-01", "trades": 10, "pnl": 1000, "win_rate": 60.0, "avg_edge": 0.05}]'
    rows = read(json_data)
    assert len(rows) == 1
    assert rows[0] == {"day": "2024-01-01", "trades": 10, "pnl": 1000, "win_rate": 60.0, "avg_edge": 0.05}


def test_check_flags_win_rate_drop(office, tmp_path):
    rows = []
    for i in range(14):
        rows.append({"day": f"2024-01-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 60.0, "avg_edge": 0.05})
    for i in range(7):
        rows.append({"day": f"2024-02-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 40.0, "avg_edge": 0.05})
    result = check(rows, window=14)
    assert result.win_rate_drop is True
    assert result.win_rate_before == 60.0
    assert result.win_rate_after == 40.0


def test_check_flags_avg_edge_negative(office, tmp_path):
    rows = []
    for i in range(14):
        rows.append({"day": f"2024-01-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 60.0, "avg_edge": 0.05})
    for i in range(7):
        rows.append({"day": f"2024-02-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 60.0, "avg_edge": -0.05})
    result = check(rows, window=14)
    assert result.avg_edge_negative is True
    assert result.avg_edge_before == 0.05
    assert result.avg_edge_after == -0.05


def test_check_flags_trades_half(office, tmp_path):
    rows = []
    for i in range(14):
        rows.append({"day": f"2024-01-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 60.0, "avg_edge": 0.05})
    for i in range(7):
        rows.append({"day": f"2024-02-{i+1:02d}", "trades": 4, "pnl": 100, "win_rate": 60.0, "avg_edge": 0.05})
    result = check(rows, window=14)
    assert result.trades_half is True
    assert result.trades_before == 10.0
    assert result.trades_after == 4.0


def test_check_flags_losing_streak(office, tmp_path):
    rows = []
    for i in range(14):
        rows.append({"day": f"2024-01-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 60.0, "avg_edge": 0.05})
    for i in range(5):
        rows.append({"day": f"2024-02-{i+1:02d}", "trades": 10, "pnl": -100, "win_rate": 0.0, "avg_edge": -0.1})
    for i in range(2):
        rows.append({"day": f"2024-02-{i+6:02d}", "trades": 10, "pnl": 100, "win_rate": 50.0, "avg_edge": 0.05})
    result = check(rows, window=14)
    assert result.losing_streak is True
    assert result.streak_days == 5


def test_line_plain_morning(office, tmp_path):
    result = DriftResult(
        win_rate_drop=True,
        win_rate_before=60.0,
        win_rate_after=40.0,
        avg_edge_negative=True,
        avg_edge_before=0.05,
        avg_edge_after=-0.05,
        trades_half=True,
        trades_before=10.0,
        trades_after=4.0,
        losing_streak=True,
        streak_days=5,
    )
    out = line(result)
    assert out == "drift: win_rate 60.0→40.0; avg_edge 0.050→-0.050; trades/day 10.0→4.0; losing_streak 5d"


def test_read_empty_rows(office, tmp_path):
    assert read("") == []
    assert read("[]") == []


def test_read_malformed_row(office, tmp_path):
    csv_data = "day,trades,pnl,win_rate,avg_edge\n2024-01-01,abc,100,60.0,0.05"
    with pytest.raises(PmDriftError):
        read(csv_data)


def test_check_window_7_on_14_day_data(office, tmp_path):
    rows = []
    for i in range(7):
        rows.append({"day": f"2024-01-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 60.0, "avg_edge": 0.05})
    for i in range(7):
        rows.append({"day": f"2024-02-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 50.0, "avg_edge": 0.05})
    result = check(rows, window=7)
    assert result.win_rate_before == 60.0
    assert result.win_rate_after == 50.0
    assert result.win_rate_drop is False


def test_check_window_1(office, tmp_path):
    rows = []
    for i in range(8):
        rows.append({"day": f"2024-01-{i+1:02d}", "trades": 10, "pnl": 100, "win_rate": 60.0, "avg_edge": 0.05})
    result = check(rows, window=1)
    assert result.win_rate_before == 60.0
    assert result.win_rate_after == 60.0


def test_line_no_flags(office, tmp_path):
    result = DriftResult()
    assert line(result) == ""


def test_line_multiple_flags(office, tmp_path):
    result = DriftResult(
        win_rate_drop=True,
        win_rate_before=60.0,
        win_rate_after=40.0,
        avg_edge_negative=False,
        avg_edge_before=0.05,
        avg_edge_after=0.03,
        trades_half=True,
        trades_before=10.0,
        trades_after=4.0,
        losing_streak=False,
        streak_days=0,
    )
    out = line(result)
    assert out == "drift: win_rate 60.0→40.0; trades/day 10.0→4.0"
