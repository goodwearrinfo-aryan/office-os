"""Scoreboard that learns which free NIM model does best per job kind.

Stores results in a JSON file with atomic writes. Keeps last 50 results per
(kind, model) pair. Scores combine success rate, quality, and speed.
"""
from __future__ import annotations

import json
import os
import random
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


class ScoreboardError(RuntimeError):
    """Raised when scoreboard operations fail."""


class Scoreboard:
    """Learns model performance per job kind from recorded results."""

    def __init__(self, path: str | Path, clock: Optional[callable] = None) -> None:
        """Create a scoreboard backed by `path`.

        Args:
            path: JSON file path for persistent storage.
            clock: Callable returning current time (default: time.time).
        """
        self._path = Path(path)
        self._clock = clock or time.time
        self._data: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        self._load()

    def _load(self) -> None:
        """Load data from JSON file. Empty if missing or corrupt."""
        if not self._path.exists():
            self._data = {}
            return
        try:
            with self._path.open("r", encoding="utf-8") as f:
                self._data = json.load(f)
        except (json.JSONDecodeError, OSError):
            self._data = {}

    def _save(self) -> None:
        """Atomically write data to JSON file."""
        tmp = self._path.with_suffix(".tmp")
        try:
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(self._data, f, separators=(",", ":"))
            tmp.replace(self._path)
        except OSError as e:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            raise ScoreboardError(f"failed to save scoreboard: {e}") from e

    def record(
        self,
        kind: str,
        model: str,
        ok: bool,
        secs: float,
        quality: Optional[float] = None,
    ) -> None:
        """Record a result for a (kind, model) pair.

        Args:
            kind: Job kind identifier.
            model: Model name.
            ok: Whether the job succeeded.
            secs: Seconds the job took.
            quality: Optional quality score 0.0-1.0.
        """
        if kind not in self._data:
            self._data[kind] = {}
        if model not in self._data[kind]:
            self._data[kind][model] = []

        entry = {
            "ok": bool(ok),
            "secs": float(secs),
            "quality": quality,
            "ts": self._clock(),
        }
        self._data[kind][model].append(entry)

        # Keep only last 50
        if len(self._data[kind][model]) > 50:
            self._data[kind][model] = self._data[kind][model][-50:]

        self._save()

    def _results(self, kind: str, model: str) -> List[Dict[str, Any]]:
        """Get results for a pair, empty list if none."""
        return self._data.get(kind, {}).get(model, [])

    def score(self, kind: str, model: str) -> float:
        """Compute score 0-1 for a (kind, model) pair.

        Combines success rate, average quality (when available), and speed.
        Prior of 0.5 when no results.
        """
        results = self._results(kind, model)
        if not results:
            return 0.5

        n = len(results)
        ok_count = sum(1 for r in results if r["ok"])
        ok_rate = ok_count / n

        # Average quality over results that have it
        qualities = [r["quality"] for r in results if r["quality"] is not None]
        avg_quality = sum(qualities) / len(qualities) if qualities else 0.5

        # Speed: inverse of average seconds, normalized
        # Assume 0.1s is very fast (score ~1), 30s is slow (score ~0)
        avg_secs = sum(r["secs"] for r in results) / n
        speed_score = max(0.0, min(1.0, 1.0 - (avg_secs / 30.0)))

        # Weighted combination: 50% success, 30% quality, 20% speed
        return 0.5 * ok_rate + 0.3 * avg_quality + 0.2 * speed_score

    def pick(
        self,
        kind: str,
        models: List[str],
        explore: float = 0.1,
        rnd: Optional[callable] = None,
        benched: Optional[Set[str]] = None,
    ) -> str:
        """Pick the best model for a kind, with exploration.

        Args:
            kind: Job kind.
            models: Candidate model names.
            explore: Probability to pick least-tried model instead of best.
            rnd: Random function returning 0-1 (default: random.random).
            benched: Set of model names to never pick.

        Returns:
            Selected model name.

        Raises:
            ScoreboardError: If no pickable models.
        """
        rnd = rnd or random.random
        benched = benched or set()

        candidates = [m for m in models if m not in benched]
        if not candidates:
            raise ScoreboardError("no pickable models (all benched)")

        # Score each candidate
        scored = [(m, self.score(kind, m)) for m in candidates]
        scored.sort(key=lambda x: x[1], reverse=True)
        best_model = scored[0][0]

        # Exploration: pick least-tried model
        if rnd() < explore:
            tried = [(m, len(self._results(kind, m))) for m in candidates]
            tried.sort(key=lambda x: x[1])
            return tried[0][0]

        return best_model

    def table(self) -> List[Dict[str, Any]]:
        """Return dashboard rows sorted by kind then score descending.

        Each row: {kind, model, runs, ok_rate, avg_secs, score}
        """
        rows: List[Dict[str, Any]] = []
        for kind, models in self._data.items():
            for model, results in models.items():
                if not results:
                    continue
                n = len(results)
                ok_count = sum(1 for r in results if r["ok"])
                ok_rate = ok_count / n
                avg_secs = sum(r["secs"] for r in results) / n
                sc = self.score(kind, model)
                rows.append({
                    "kind": kind,
                    "model": model,
                    "runs": n,
                    "ok_rate": ok_rate,
                    "avg_secs": avg_secs,
                    "score": sc,
                })
        rows.sort(key=lambda r: (r["kind"], -r["score"]))
        return rows
