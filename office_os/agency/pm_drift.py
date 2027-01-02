from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from io import StringIO
from typing import Any


class PmDriftError(RuntimeError):
    """Raised when paper-trading data cannot be parsed."""


@dataclass
class DriftResult:
    win_rate_drop: bool = False
    win_rate_before: float = 0.0
    win_rate_after: float = 0.0
    avg_edge_negative: bool = False
    avg_edge_before: float = 0.0
    avg_edge_after: float = 0.0
    trades_half: bool = False
    trades_before: float = 0.0
    trades_after: float = 0.0
    losing_streak: bool = False
    streak_days: int = 0


def read(rows: str) -> list[dict[str, Any]]:
    """Parse CSV or JSON string into list of daily result dicts."""
    rows = rows.strip()
    if not rows:
        return []
    # Try JSON first
    if rows.startswith("[") or rows.startswith("{"):
        try:
            data = json.loads(rows)
            if not isinstance(data, list):
                raise PmDriftError("JSON root must be a list")
            return _validate_rows(data)
        except json.JSONDecodeError as e:
            raise PmDriftError(f"Invalid JSON: {e}") from e
    # Otherwise treat as CSV
    try:
        f = StringIO(rows)
        reader = csv.DictReader(f)
        data = list(reader)
        # Convert types
        converted = []
        for row in data:
            converted.append({
                "day": row["day"],
                "trades": int(row["trades"]),
                "pnl": int(row["pnl"]),
                "win_rate": float(row["win_rate"]),
                "avg_edge": float(row["avg_edge"]),
            })
        return _validate_rows(converted)
    except (KeyError, ValueError, csv.Error) as e:
        raise PmDriftError(f"Invalid CSV: {e}") from e


def _validate_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    required = {"day", "trades", "pnl", "win_rate", "avg_edge"}
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise PmDriftError(f"Row {i} is not an object")
        missing = required - row.keys()
        if missing:
            raise PmDriftError(f"Row {i} missing fields: {missing}")
    return rows


def check(rows: list[dict[str, Any]], window: int = 14) -> DriftResult:
    """Compare last 7 days with the `window` days before."""
    if len(rows) < window + 7:
        raise PmDriftError(f"Need at least {window + 7} rows, got {len(rows)}")

    before_rows = rows[-(window + 7):-7]
    after_rows = rows[-7:]

    def avg(key: str, rows_: list[dict[str, Any]]) -> float:
        if not rows_:
            return 0.0
        return sum(r[key] for r in rows_) / len(rows_)

    win_rate_before = avg("win_rate", before_rows)
    win_rate_after = avg("win_rate", after_rows)
    avg_edge_before = avg("avg_edge", before_rows)
    avg_edge_after = avg("avg_edge", after_rows)
    trades_before = avg("trades", before_rows)
    trades_after = avg("trades", after_rows)

    result = DriftResult(
        win_rate_before=win_rate_before,
        win_rate_after=win_rate_after,
        avg_edge_before=avg_edge_before,
        avg_edge_after=avg_edge_after,
        trades_before=trades_before,
        trades_after=trades_after,
    )

    # Win rate drop > 10 points
    if win_rate_before - win_rate_after > 10.0:
        result.win_rate_drop = True

    # Average edge turned negative
    if avg_edge_after < 0.0:
        result.avg_edge_negative = True

    # Trades per day fell by half
    if trades_after <= trades_before / 2.0:
        result.trades_half = True

    # Losing streak of 5 days in the last 7 days
    streak = 0
    max_streak = 0
    for r in after_rows:
        if r["win_rate"] == 0.0:
            streak += 1
            if streak > max_streak:
                max_streak = streak
        else:
            streak = 0
    if max_streak >= 5:
        result.losing_streak = True
        result.streak_days = max_streak

    return result


def line(result: DriftResult) -> str:
    """Format a single plain morning line."""
    parts = []
    if result.win_rate_drop:
        parts.append(f"win_rate {result.win_rate_before:.1f}→{result.win_rate_after:.1f}")
    if result.avg_edge_negative:
        parts.append(f"avg_edge {result.avg_edge_before:.3f}→{result.avg_edge_after:.3f}")
    if result.trades_half:
        parts.append(f"trades/day {result.trades_before:.1f}→{result.trades_after:.1f}")
    if result.losing_streak:
        parts.append(f"losing_streak {result.streak_days}d")
    if not parts:
        return ""
    return "drift: " + "; ".join(parts)
