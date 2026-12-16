"""Canonical model routes used by the Polymarket paper bot.

polymarket_manifest imports CANONICAL_ROUTES from here. The routes match the
providers that polymarket_health probes. This is a catalog only: it holds no
keys and makes no calls.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Route:
    route_id: str
    provider: str
    wire_model: str


CANONICAL_ROUTES: Tuple[Route, ...] = (
    Route("fast", "groq", "qwen/qwen3.8-27b"),
    Route("deep", "cerebras", "gpt-oss-120b"),
    Route("local", "ollama", "qwen2.5:7b"),
)


def route(route_id: str) -> Route:
    for r in CANONICAL_ROUTES:
        if r.route_id == route_id:
            return r
    raise KeyError(route_id)
