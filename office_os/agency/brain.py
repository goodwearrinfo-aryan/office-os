"""The thinking brain: NVIDIA NIM's OpenAI-style chat API, kept on a budget.

Two tiers, picked per call:
  fast  Nemotron, for short, simple calls (classify, extract, draft a reply)
  hard  Kimi, for planning, long documents and anything the fast tier fails

Spend is capped: at most OFFICE_NIM_DAILY_CALLS calls per UTC day (default
200), counted in <state>/agency/nim-usage.jsonl, which also logs the tokens
each call used. Past the cap a call raises BudgetExceeded instead of running.

The key comes only from the NVIDIA_API_KEY environment variable and is never
logged. Model names come from OFFICE_NIM_FAST_MODEL and OFFICE_NIM_HARD_MODEL
so a catalog rename is a config change, not a code change.

This is a small client for the agency suite. Once office-os has its own NIM
brain module (step 1 of the low-token design), this one should call it.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .store import agency_root

ENDPOINT = "https://integrate.api.nvidia.com/v1/chat/completions"
DEFAULT_FAST = "nvidia/llama-3.3-nemotron-super-49b-v1.5"
DEFAULT_HARD = "moonshotai/kimi-k3.1-pro"
DEFAULT_DAILY_CALLS = 200
TIMEOUT = 60

Transport = Callable[[str, Dict[str, str], Dict[str, Any]], Dict[str, Any]]


class BrainError(RuntimeError):
    pass


class BudgetExceeded(BrainError):
    pass


def _http(url: str, headers: Dict[str, str], body: Dict[str, Any]) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise BrainError(f"NIM answered {exc.code}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise BrainError(f"couldn't reach NIM: {exc}")


class Brain:
    def __init__(self, settings, env: Optional[Dict[str, str]] = None,
                 transport: Optional[Transport] = None, clock: Callable[[], float] = time.time):
        env = dict(os.environ if env is None else env)
        self.key = env.get("NVIDIA_API_KEY", "")
        self.models = {"fast": env.get("OFFICE_NIM_FAST_MODEL", DEFAULT_FAST),
                       "hard": env.get("OFFICE_NIM_HARD_MODEL", DEFAULT_HARD)}
        try:
            self.cap = int(env.get("OFFICE_NIM_DAILY_CALLS", DEFAULT_DAILY_CALLS))
        except ValueError:
            self.cap = DEFAULT_DAILY_CALLS
        self.endpoint = env.get("OFFICE_NIM_ENDPOINT", ENDPOINT)
        self.transport = transport or _http
        self.clock = clock
        self.log = Path(agency_root(settings)) / "nim-usage.jsonl"

    def _day(self, ts: float) -> str:
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")

    def usage_today(self) -> Dict[str, int]:
        today, calls, tokens = self._day(self.clock()), 0, 0
        try:
            lines = self.log.read_text().splitlines()
        except OSError:
            return {"calls": 0, "tokens": 0, "cap": self.cap}
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("day") == today:
                calls += 1
                tokens += int(row.get("tokens", 0))
        return {"calls": calls, "tokens": tokens, "cap": self.cap}

    def _record(self, tier: str, model: str, usage: Dict[str, Any], ok: bool, purpose: str) -> None:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        now = self.clock()
        row = {"ts": now, "day": self._day(now), "tier": tier, "model": model, "ok": ok,
               "purpose": purpose[:80], "tokens": int(usage.get("total_tokens", 0) or 0),
               "prompt": int(usage.get("prompt_tokens", 0) or 0),
               "completion": int(usage.get("completion_tokens", 0) or 0)}
        with open(self.log, "a") as fh:
            fh.write(json.dumps(row) + "\n")

    def chat(self, messages: List[Dict[str, str]], tier: str = "fast", purpose: str = "",
             max_tokens: int = 600, temperature: float = 0.2, as_json: bool = False) -> str:
        if tier not in self.models:
            raise BrainError("tier must be fast or hard")
        if not self.key:
            raise BrainError("NVIDIA_API_KEY isn't set")
        if self.usage_today()["calls"] >= self.cap:
            raise BudgetExceeded(f"today's cap of {self.cap} NIM calls is used up")
        model = self.models[tier]
        body: Dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens,
                                "temperature": temperature}
        if as_json:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                   "Accept": "application/json"}
        try:
            data = self.transport(self.endpoint, headers, body)
        except BrainError:
            self._record(tier, model, {}, False, purpose)
            raise
        self._record(tier, model, data.get("usage") or {}, True, purpose)
        try:
            return str(data["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError):
            raise BrainError("NIM sent no answer")

    def chat_json(self, messages: List[Dict[str, str]], tier: str = "fast", purpose: str = "",
                  max_tokens: int = 600) -> Dict[str, Any]:
        """Ask for JSON; if the fast tier's answer doesn't parse, try the hard tier once."""
        tiers = [tier] if tier == "hard" else [tier, "hard"]
        last = ""
        for t in tiers:
            last = self.chat(messages, t, purpose, max_tokens, as_json=True)
            parsed = parse_json(last)
            if parsed is not None:
                return parsed
        raise BrainError(f"the brain's answer wasn't JSON: {last[:120]!r}")


def parse_json(text: str) -> Optional[Dict[str, Any]]:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):] if "{" in text else text
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


class ScriptedBrain:
    """A stand-in brain for tests and dry runs: answers from a list, in order."""

    def __init__(self, answers: List[Any]):
        self.answers = list(answers)
        self.calls: List[Dict[str, Any]] = []

    def chat(self, messages, tier="fast", purpose="", max_tokens=600, temperature=0.2,
             as_json=False) -> str:
        self.calls.append({"messages": messages, "tier": tier, "purpose": purpose})
        if not self.answers:
            raise BrainError("scripted brain has no answers left")
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, str) else json.dumps(a)

    def chat_json(self, messages, tier="fast", purpose="", max_tokens=600) -> Dict[str, Any]:
        parsed = parse_json(self.chat(messages, tier, purpose, max_tokens, as_json=True))
        if parsed is None:
            raise BrainError("scripted answer wasn't JSON")
        return parsed
