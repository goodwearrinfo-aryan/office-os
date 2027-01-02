"""The thinking brain: NVIDIA NIM's OpenAI-style chat API, kept on a budget.

Two tiers, picked per call:
  fast  Nemotron, for short, simple calls (classify, extract, draft a reply)
  hard  GLM Flash, for planning, long documents and anything the fast tier fails

Calls are counted per UTC day in <state>/agency/nim-usage.jsonl, which also logs
the tokens each call used. OFFICE_NIM_DAILY_CALLS caps them; the default, "free",
is as many as NVIDIA's free rate limit allows in a day (OFFICE_NIM_RPM a minute,
36 by default, under NVIDIA's 40). A "too many requests" answer slows every worker,
for longer each time it repeats, and an answer that says the free credits or quota
are used up stops all calls until the next UTC day. Nothing here can buy credits.
Past the cap a call raises BudgetExceeded instead of running.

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
# Office never spends money on models: the brain only talks to NVIDIA's free NIM API, or to a
# NIM container on this machine. Any other address (a paid OpenAI-style service, say) is refused
# and the free endpoint is used instead.
FREE_HOSTS = ("integrate.api.nvidia.com",)
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def free_endpoint(url: str):
    """Return (endpoint to use, refused host or ""). Only NVIDIA's NIM API, over https, or a
    NIM on this machine is allowed."""
    from urllib.parse import urlparse
    try:
        u = urlparse((url or "").strip())
    except ValueError:
        return ENDPOINT, (url or "")[:80]
    host = (u.hostname or "").lower()
    if u.scheme == "https" and (host in FREE_HOSTS or host.endswith(".api.nvidia.com")):
        return url.strip(), ""
    if u.scheme in ("http", "https") and host in LOCAL_HOSTS:
        return url.strip(), ""
    return ENDPOINT, host or (url or "")[:80]
# Checked Dec 24 2026 against NVIDIA's catalog pages; the old Nemotron Super 49B
# id now answers 410 (retired). If a model answers 404 or 410, the next one in
# its tier's list is tried, so a retirement doesn't stop the office.
DEFAULT_FAST = "nvidia/nemotron-3.5-lightning-30b-a3b"
DEFAULT_FAST_FALLBACKS = ("nvidia/nemotron-3.5-bolt-e4b", "nvidia/nemotron-3-super-120b-a12b")
# Dec 25 2026: hard work moved from Kimi K3.1 Pro (it never finished a plan in time) to
# GLM 5.3 Flash. NVIDIA's hosted catalog lists it as z-ai/glm-5.3-flash; its NIM container
# serves it as zai-org/glm-5.3-flash, so both are tried before Nemotron.
DEFAULT_HARD = "z-ai/glm-5.3-flash"
DEFAULT_HARD_FALLBACKS = ("zai-org/glm-5.3-flash", "nvidia/nemotron-3-ultra-550b-a55b")
# When NIM's model list is known (see Brain.refresh_models), backups that aren't on it are
# skipped, and these kinds of models, in this order, are added from what it does serve.
HARD_PREFERENCES = ("glm", "nemotron-3-ultra", "nemotron-3-super", "deepseek", "qwen3", "kimi", "gpt-oss",
                    "llama-4", "nemotron-super", "llama-3.3")
FAST_PREFERENCES = ("nemotron-3.5", "nemotron-3-nano", "nemotron-nano", "qwen3", "llama-3.1-8b", "gemma")
SKIP_KINDS = ("embed", "rerank", "vision", "-vl", "guard", "safety", "reward", "parse", "ocr", "retriever",
              "clip", "whisper", "tts", "asr", "nv-embed", "detector", "translate", "calibration", "ising")
MODELS_TTL = 12 * 3600
NAMES = {"z-ai/glm-5.3-flash": "GLM Flash", "zai-org/glm-5.3-flash": "GLM Flash",
         "moonshotai/kimi-k3.1-pro": "Kimi", "nvidia/nemotron-3-ultra-550b-a55b": "Nemotron Ultra"}


def short_name(model: str) -> str:
    """A model's everyday name for the dashboard, e.g. GLM Flash or Nemotron."""
    if model in NAMES:
        return NAMES[model]
    if "nemotron" in model:
        return "Nemotron"
    return model.split("/")[-1] or model
GONE = (404, 410)
# Busy, slow or cut off by NVIDIA's gateway (which ends calls at about 5 minutes with 504):
# the next model in the tier is tried, each with its own time limit.
BUSY = (408, 429, 500, 502, 503, 504)
DEFAULT_DAILY_CALLS = "free"   # as many as the free rate limit allows in a day
QUOTA_WORDS = ("credit", "quota", "billing", "exhaust", "insufficient", "payment")
# NVIDIA's free API allows about 40 requests a minute per key. Every worker in this process
# shares one gate kept a little under that, so running many workers at once never trips it.
DEFAULT_RPM = 36
COOL_429 = 20  # seconds every worker waits after NVIDIA says "too many requests"
COOL_MAX = 300  # repeated "too many requests" doubles the wait, up to this


class RateGate:
    """At most `rpm` calls in any 60 seconds, shared by every worker thread in this process."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        import threading
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()
        self.sent: List[float] = []
        self.quiet_until = 0.0
        self.waited = 0.0  # seconds spent waiting in all, for the dashboard
        self.strikes = 0   # "too many requests" in a row

    def wait(self, rpm: int) -> float:
        """Block until one more call fits. Returns the seconds waited."""
        waited = 0.0
        while True:
            with self.lock:
                now = self.clock()
                self.sent = [t for t in self.sent if now - t < 60]
                pause = max(self.quiet_until - now, 0.0)
                if not pause and len(self.sent) < max(1, rpm):
                    self.sent.append(now)
                    self.waited += waited
                    return waited
                if not pause:
                    pause = 60 - (now - self.sent[0]) + 0.05
            pause = min(max(pause, 0.05), 60.0)
            self.sleep(pause)
            waited += pause

    def cool(self, secs: float = COOL_429) -> float:
        """Everyone waits; each "too many requests" in a row doubles the wait, up to COOL_MAX."""
        with self.lock:
            wait = min(secs * (2 ** self.strikes), COOL_MAX)
            self.strikes += 1
            self.quiet_until = max(self.quiet_until, self.clock() + wait)
            return wait

    def ok(self) -> None:
        with self.lock:
            self.strikes = 0

    def in_last_minute(self) -> int:
        with self.lock:
            now = self.clock()
            return sum(1 for t in self.sent if now - t < 60)


GATE = RateGate()
TIMEOUT = 60

Transport = Callable[[str, Dict[str, str], Dict[str, Any]], Dict[str, Any]]


class BrainError(RuntimeError):
    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.code = code


def redact(text: str, secret: str) -> str:
    """Take a key out of any text before it can reach a log, a page or an error."""
    text = str(text)
    if secret:
        text = text.replace(secret, "[key hidden]")
    import re
    return re.sub(r"nvapi-[A-Za-z0-9_\-]{6,}", "[key hidden]", text)


class BudgetExceeded(BrainError):
    pass


TIMED_OUT = 408
# Settings some models refuse with a 400; the call is then made again without them.
OPTIONAL_KEYS = ("chat_template_kwargs", "reasoning_effort", "stream_options")


def read_stream(lines, deadline: float, clock: Callable[[], float] = time.time) -> Dict[str, Any]:
    """Join a server-sent-events chat stream into one ordinary answer.

    A thinking model can stay quiet for minutes before its first word; a stream
    keeps the line busy, so only a gap longer than the socket timeout, or the
    whole call passing `deadline`, stops it. The answer is returned as soon as
    the model says it has finished. If the deadline passes after the model has
    started writing its answer, the words so far are kept (finish_reason "time")
    rather than thrown away; if it passes while the model is still only
    thinking, the call times out."""
    content, thought, usage, finish = [], [], {}, ""
    for raw in lines:
        if clock() > deadline:
            if "".join(content).strip():
                finish = "time"
                break
            words = len("".join(thought).split())
            if words:
                raise BrainError(f"the model was still thinking when the limit passed ({words} words of "
                                 "thinking, no answer yet)", TIMED_OUT)
            raise BrainError("the model took longer than allowed", TIMED_OUT)
        line = raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else str(raw).strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            event = json.loads(data)
        except ValueError:
            continue
        usage = event.get("usage") or usage
        for ch in event.get("choices") or []:
            delta = ch.get("delta") or {}
            content.append(str(delta.get("content") or ""))
            thought.append(str(delta.get("reasoning_content") or delta.get("reasoning") or ""))
            finish = ch.get("finish_reason") or finish
        if finish:
            break  # done: don't wait on the server to close the line
    return {"choices": [{"message": {"content": "".join(content), "reasoning_content": "".join(thought)},
                         "finish_reason": finish}], "usage": usage}


def _http(url: str, headers: Dict[str, str], body: Dict[str, Any], timeout: float = TIMEOUT,
          total: Optional[float] = None) -> Dict[str, Any]:
    """POST one chat call. `timeout` is how long the socket may wait for the next bytes;
    `total` is how long a streamed call may take in all. A timeout says which one ran out
    and after how long, so a cut-off can be told apart from a slow model."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    started = time.time()

    def too_slow() -> BrainError:
        took = time.time() - started
        if total and took >= total - 1:
            return BrainError(f"the model took longer than allowed ({total:.0f} s limit)", TIMED_OUT)
        return BrainError(f"NIM sent nothing for {timeout:.0f} s, {took:.0f} s into the call", TIMED_OUT)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if body.get("stream"):
                data = read_stream(resp, started + (total or timeout))
                ch = data["choices"][0]
                if not ch["finish_reason"] and not (ch["message"]["content"] or ch["message"]["reasoning_content"]):
                    raise BrainError(f"NIM closed the stream without an answer, "
                                     f"{time.time() - started:.0f} s into the call", 502)
                return data
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        err = BrainError(f"NIM answered {exc.code}", exc.code)
        if exc.code in (402, 403, 429):  # look for "out of credits" in the answer, but never keep its text
            try:
                said = exc.read(600).decode("utf-8", "replace").lower()
            except Exception:
                said = ""
            err.quota = exc.code == 402 or any(w in said for w in QUOTA_WORDS)  # type: ignore[attr-defined]
        raise err
    except BrainError:
        raise
    except ValueError:
        # e.g. a header that can't hold the key; never echo the header itself
        raise BrainError("NVIDIA_API_KEY has a character that can't be sent; check it for spaces or line breaks")
    except TimeoutError:
        raise too_slow()
    except (urllib.error.URLError, OSError) as exc:
        if "timed out" in str(exc).lower():
            raise too_slow()
        took = time.time() - started
        raise BrainError(f"couldn't reach NIM: {type(exc).__name__}, {took:.0f} s into the call")


class Brain:
    def __init__(self, settings, env: Optional[Dict[str, str]] = None,
                 transport: Optional[Transport] = None, clock: Callable[[], float] = time.time):
        env = dict(os.environ if env is None else env)
        self.key = "".join(str(env.get("NVIDIA_API_KEY", "")).split())  # no spaces or line breaks
        self.models = {"fast": env.get("OFFICE_NIM_FAST_MODEL", "").strip() or DEFAULT_FAST,
                       "hard": env.get("OFFICE_NIM_HARD_MODEL", "").strip() or DEFAULT_HARD}
        self.fallbacks = {
            "fast": [m for m in (DEFAULT_FAST,) + DEFAULT_FAST_FALLBACKS if m != self.models["fast"]],
            "hard": [m for m in (DEFAULT_HARD,) + DEFAULT_HARD_FALLBACKS if m != self.models["hard"]]}
        try:
            self.rpm = max(1, int(env.get("OFFICE_NIM_RPM", DEFAULT_RPM)))
        except ValueError:
            self.rpm = DEFAULT_RPM
        raw = str(env.get("OFFICE_NIM_DAILY_CALLS", DEFAULT_DAILY_CALLS)).strip().lower()
        try:
            self.cap = int(raw)
        except ValueError:  # "free", blank or anything else: the free rate limit, all day long
            self.cap = self.rpm * 24 * 60
        self.gate = GATE
        self.endpoint, self.endpoint_refused = free_endpoint(env.get("OFFICE_NIM_ENDPOINT", ENDPOINT))
        # Nemotron 3.5 models think before answering; quick calls don't need it, and with
        # thinking on, a short max_tokens can be spent before any answer is written.
        self.fast_thinking = env.get("OFFICE_NIM_FAST_THINKING", "off").strip().lower() in ("on", "1", "true")
        self.transport = transport or _http
        self._default_transport = transport is None
        # NVIDIA's gateway ends a call at about 5 minutes (504), so each hard model gets
        # 170 seconds and then the next one is tried. Hard models can think for a long time. It streams, so a long think doesn't
        # look like a dead line, and the whole call may take this long before it stops.
        def secs(name: str, default: float) -> float:
            try:
                return max(10.0, float(env.get(name, default)))
            except ValueError:
                return default
        self.timeouts = {"fast": secs("OFFICE_NIM_FAST_TIMEOUT", 60), "hard": secs("OFFICE_NIM_HARD_TIMEOUT", 170)}
        # GLM Flash thinks at "max" effort unless told otherwise. Asking for less is what lets it
        # finish a plan inside the limit; a model that doesn't take the setting gets asked plainly.
        effort = env.get("OFFICE_NIM_HARD_EFFORT", "low").strip().lower()
        self.hard_effort = "" if effort in ("", "off", "none", "default") else effort
        # How long a streamed call may wait for the next bytes. A thinking model can go quiet
        # for minutes, so by default it may stay quiet for the whole call's limit.
        self.idle = {t: min(secs(f"OFFICE_NIM_{t.upper()}_IDLE", self.timeouts[t]), self.timeouts[t])
                     for t in self.timeouts}
        self.last_secs = 0.0
        self.stream_hard = env.get("OFFICE_NIM_STREAM", "on").strip().lower() not in ("off", "0", "false")
        self.clock = clock
        self.log = Path(agency_root(settings)) / "nim-usage.jsonl"
        self.models_file = Path(agency_root(settings)) / "nim-models.json"
        self.benched_file = Path(agency_root(settings)) / "nim-benched.json"
        self.stop_file = Path(agency_root(settings)) / "nim-stop.json"

    # --- which models NIM serves to this key ---
    def served(self) -> List[str]:
        """The model ids NIM listed for this key at the last check, or [] if never checked."""
        try:
            return list(json.loads(self.models_file.read_text()).get("models") or [])
        except (OSError, ValueError):
            return []

    def refresh_models(self, lister: Optional[Callable[[], List[str]]] = None, force: bool = False) -> List[str]:
        """Ask NIM which models this key may call (GET /v1/models; it doesn't count against the
        daily cap), at most every 12 hours unless forced. A failure keeps the last list."""
        try:
            known = json.loads(self.models_file.read_text())
        except (OSError, ValueError):
            known = {}
        if not force and known.get("models") and self.clock() - float(known.get("ts", 0)) < MODELS_TTL:
            return list(known["models"])
        try:
            ids = sorted(set((lister or self._list_models)()))
        except Exception:  # offline or refused: go on with what we had
            return list(known.get("models") or [])
        if ids:
            self.models_file.parent.mkdir(parents=True, exist_ok=True)
            self.models_file.write_text(json.dumps({"ts": self.clock(), "models": ids}))
        return ids

    def _list_models(self) -> List[str]:
        url = self.endpoint.rsplit("/chat/completions", 1)[0] + "/models"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.key}",
                                                   "Accept": "application/json"}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            raise BrainError(f"NIM answered {exc.code} to the model list", exc.code)
        return [str(m.get("id")) for m in data.get("data") or [] if m.get("id")]

    # A model NIM lists but won't serve (404) sits out a day; one that runs out of time twice
    # in a day sits out the rest of it. That keeps workers off models that only waste minutes.
    BENCH_404 = 24 * 3600
    BENCH_SLOW_AFTER = 4  # time-outs in a row, with no answer in between, before a model sits out the day
    BENCH_REFUSED_AFTER = 3  # plain chat calls a model answers 400 to in a day before it sits out the day

    def _benched_read(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.benched_file.read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def benched(self) -> List[str]:
        """Models sitting out now, because NIM answered 404 or they ran out of time too often today."""
        now, today, out = self.clock(), self._day(self.clock()), []
        for m, row in self._benched_read().items():
            if row.get("gone_at") and now - float(row["gone_at"]) < self.BENCH_404:
                out.append(m)
            elif row.get("slow_day") == today and int(row.get("slow", 0)) >= self.BENCH_SLOW_AFTER:
                out.append(m)
            elif row.get("refused_day") == today and int(row.get("refused", 0)) >= self.BENCH_REFUSED_AFTER:
                out.append(m)  # it isn't a chat model, or won't take a plain chat call
        return sorted(out)

    def _answered(self, model: str) -> None:
        """A model that answers is back in good standing: its time-outs in a row start from 0."""
        data = self._benched_read()
        row = data.get(model)
        if not row or not row.get("slow"):
            return
        row["slow"] = 0
        try:
            self.benched_file.write_text(json.dumps(data))
        except OSError:
            pass

    def _bench(self, model: str, code: int) -> None:
        data, today = self._benched_read(), self._day(self.clock())
        row = data.get(model, {})
        if code in GONE:
            row["gone_at"] = self.clock()
        elif code == TIMED_OUT:
            row["slow"] = (int(row.get("slow", 0)) if row.get("slow_day") == today else 0) + 1
            row["slow_day"] = today
        elif code == 400:  # asked plainly and still refused: count it, and bench it after a few
            row["refused"] = (int(row.get("refused", 0)) if row.get("refused_day") == today else 0) + 1
            row["refused_day"] = today
        else:
            return
        data[model] = row
        try:
            self.benched_file.parent.mkdir(parents=True, exist_ok=True)
            self.benched_file.write_text(json.dumps(data))
        except OSError:
            pass

    def chain(self, tier: str) -> List[str]:
        """The models tried for a tier, in order: the chosen one, then the backups NIM serves,
        leaving out benched ones (unless that would leave none)."""
        full = self._chain(tier)
        out = set(self.benched())
        ok = [m for m in full if m not in out]
        if ok:
            return ok
        gone = set(self.gone())  # a model NIM answered 404 for stays out: it can only 404 again
        return [m for m in full if m not in gone] or full

    def gone(self) -> List[str]:
        """Models NIM answered 404 or 410 for in the last day."""
        now = self.clock()
        return sorted(m for m, row in self._benched_read().items()
                      if row.get("gone_at") and now - float(row["gone_at"]) < self.BENCH_404)

    def ready(self, tier: str) -> bool:
        """Whether a model of this tier is still in play today (not slow-benched, not gone)."""
        out = set(self.benched())
        return any(m not in out for m in self._chain(tier))

    def _chain(self, tier: str) -> List[str]:
        first = self.models[tier]
        rest = [m for m in self.fallbacks[tier] if m != first]
        served = set(self.served())
        if not served:
            return [first] + rest
        rest = [m for m in rest if m in served]
        lead = [first] if first in served else []  # a model NIM doesn't list would only answer 404
        prefs = HARD_PREFERENCES if tier == "hard" else FAST_PREFERENCES
        for pat in prefs:
            for m in sorted(served):
                low = m.lower()
                if pat in low and not any(k in low for k in SKIP_KINDS) and m != first and m not in rest:
                    if tier == "hard" and m == self.models["fast"]:
                        continue  # the fast tier's own model is no hard backup
                    rest.append(m)
                    break
            if len(rest) >= 3:
                break
        return (lead + rest) or [first]

    def stopped(self) -> str:
        """What NVIDIA said ran out, if calls are stopped for today; else ""."""
        try:
            row = json.loads(self.stop_file.read_text())
        except (OSError, ValueError):
            return ""
        return str(row.get("why") or "quota") if row.get("day") == self._day(self.clock()) else ""

    def _stop(self, why: str) -> None:
        self.stop_file.parent.mkdir(parents=True, exist_ok=True)
        self.stop_file.write_text(json.dumps({"day": self._day(self.clock()), "why": why}))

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

    def _record(self, tier: str, model: str, usage: Dict[str, Any], ok: bool, purpose: str,
                secs: float = 0.0) -> None:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        now = self.clock()
        row = {"ts": now, "day": self._day(now), "tier": tier, "model": model, "ok": ok,
               "purpose": purpose[:80], "tokens": int(usage.get("total_tokens", 0) or 0),
               "prompt": int(usage.get("prompt_tokens", 0) or 0),
               "completion": int(usage.get("completion_tokens", 0) or 0), "secs": round(max(secs, 0.0), 1)}
        with open(self.log, "a") as fh:
            fh.write(json.dumps(row) + "\n")

    def chat(self, messages: List[Dict[str, str]], tier: str = "fast", purpose: str = "",
             max_tokens: int = 600, temperature: float = 0.2, as_json: bool = False,
             thinking: Optional[bool] = None, limit: Optional[float] = None,
             effort: Optional[str] = None) -> str:
        """One chat call. `thinking=False` asks a hard model to answer without thinking first
        (a quick mode); `limit` sets this call's time limit in seconds; `effort` sets how hard a
        hard model thinks on this call ("low", "medium" or "high")."""
        if tier not in self.models:
            raise BrainError("tier must be fast or hard")
        if not self.key:
            raise BrainError("NVIDIA_API_KEY isn't set")
        if self.usage_today()["calls"] >= self.cap:
            raise BudgetExceeded(f"today's cap of {self.cap} NIM calls is used up")
        stop = self.stopped()
        if stop:
            raise BudgetExceeded(f"NVIDIA said the free {stop} is used up; calls stop until midnight UTC")
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                   "Accept": "application/json"}
        data: Dict[str, Any] = {}
        tried: List[str] = []
        last_code = 0
        for model in self.chain(tier):
            body: Dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max(max_tokens, 32),
                                    "temperature": temperature}
            if as_json:
                body["response_format"] = {"type": "json_object"}
            if tier == "fast" and not self.fast_thinking:
                body["chat_template_kwargs"] = {"enable_thinking": False}
            if tier == "hard" and self.stream_hard:
                body["stream"] = True
                body["stream_options"] = {"include_usage": True}
            if tier == "hard" and thinking is False:
                # quick mode: models that can skip thinking do; GLM can't, so it thinks the least
                body["chat_template_kwargs"] = {"thinking": False, "enable_thinking": False}
                body["reasoning_effort"] = "low"
            elif tier == "hard" and (effort or self.hard_effort):
                body["reasoning_effort"] = effort or self.hard_effort
            started = self.clock()
            try:
                try:
                    data = self._send(headers, body, tier, limit)
                except BrainError as exc:
                    extras = [k for k in OPTIONAL_KEYS if k in body]
                    if exc.code != 400 or not extras:
                        raise
                    for k in extras:  # this model doesn't take the switches: ask plainly
                        body.pop(k)
                    data = self._send(headers, body, tier, limit)
            except BrainError as exc:
                self.last_secs = self.clock() - started
                self._record(tier, model, {}, False, purpose, self.last_secs)
                if self._default_transport or getattr(self, "bench_in_tests", False):
                    self._bench(model, exc.code)
                if getattr(exc, "quota", False):
                    self._stop("credits or quota")
                    raise BudgetExceeded("NVIDIA said the free credits or quota are used up; "
                                         "calls stop until midnight UTC")
                if exc.code in GONE:
                    tried.append(f"{model}: not on NIM ({exc.code})")
                    continue  # retired or renamed: try the next model in this tier
                if exc.code in BUSY:
                    tried.append(f"{model}: {redact(str(exc), self.key)} after {self.last_secs:.0f} s")
                    last_code = exc.code
                    continue  # busy, too slow or cut off: the next model may answer in time
                raise BrainError(redact(str(exc), self.key), exc.code)
            except Exception as exc:  # anything else: say what kind, never what it held
                self._record(tier, model, {}, False, purpose)
                raise BrainError(redact(f"the call to NIM failed: {type(exc).__name__}", self.key))
            self.models[tier] = model  # remember the one that answered
            break
        else:
            if not last_code:
                raise BrainError(f"no {tier} model answered; NVIDIA may have retired them. "
                                 f"Set OFFICE_NIM_{tier.upper()}_MODEL to a current one", 410)
            if len(tried) == 1:
                raise BrainError(tried[0].split(": ", 1)[1], last_code)
            raise BrainError(f"every {tier} model was tried: " + "; ".join(tried), last_code)
        self.last_secs = self.clock() - started
        self._record(tier, model, data.get("usage") or {}, True, purpose, self.last_secs)
        if self._default_transport or getattr(self, "bench_in_tests", False):
            self._answered(model)
        return answer_text(data)

    def _send(self, headers: Dict[str, str], body: Dict[str, Any], tier: str,
              limit: Optional[float] = None) -> Dict[str, Any]:
        if self._default_transport:
            self.gate.wait(self.rpm)
            total = limit if limit else self.timeouts[tier]  # a call may ask for more time, as a build does
            per_read = min(self.idle[tier], total) if body.get("stream") else total
            try:
                data = _http(self.endpoint, headers, body, timeout=per_read, total=total)
            except BrainError as exc:
                if exc.code == 429:
                    self.gate.cool()  # every worker in this process slows down, for longer each time
                raise
            self.gate.ok()
            return data
        return self.transport(self.endpoint, headers, body)

    def worker_models(self, tier: str, most: int = 12) -> List[str]:
        """Every chat model NIM serves to this key that suits a tier, best first: the crew gives
        each one its own worker. Before the first model check, the tier's usual chain."""
        prefs = HARD_PREFERENCES if tier == "hard" else FAST_PREFERENCES
        out_now = set(self.benched())
        if tier == "hard":  # never leave the hard lane empty for a model that is only slow today
            slow_only = {m for m, r in self._benched_read().items() if m in out_now and not r.get("gone_at")}
            hard_left = [m for m in self.served() if m not in out_now and any(p in m.lower() for p in prefs)]
            if slow_only and not hard_left:
                keep = min(slow_only, key=lambda m: int(self._benched_read()[m].get("slow", 0)))
                out_now.discard(keep)
        served = [m for m in self.served() if not any(k in m.lower() for k in SKIP_KINDS) and m not in out_now]
        out: List[str] = []
        first = self.models[tier]
        if (not served or first in served) and first not in out_now:
            out.append(first)
        for pat in prefs:
            for m in sorted(served):
                if pat in m.lower() and m not in out:
                    out.append(m)
        if tier == "fast":  # the rest of what NIM serves still gets work: easy jobs suit any model
            out += [m for m in sorted(served) if m not in out]
        if not served:
            out += [m for m in self.chain(tier) if m not in out]
        return out[:max(1, most)]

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


def answer_text(data: Dict[str, Any]) -> str:
    """The reply's text. Thinking models may leave `content` empty and put the words in
    `reasoning_content` (or `reasoning`); then the end of that is the answer."""
    try:
        msg = data["choices"][0]["message"] or {}
    except (KeyError, IndexError, TypeError):
        raise BrainError("NIM sent no answer")
    content = msg.get("content")
    if isinstance(content, list):  # some servers send parts
        content = "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
    content = str(content or "").strip()
    if "</think>" in content:
        content = content.rsplit("</think>", 1)[1].strip()
    if content:
        return content
    thought = str(msg.get("reasoning_content") or msg.get("reasoning") or "").strip()
    if thought:
        parsed = parse_json(thought)
        if parsed is not None:
            return json.dumps(parsed)
        return thought.splitlines()[-1].strip()
    finish = (data["choices"][0] or {}).get("finish_reason", "")
    raise BrainError("NIM sent an empty answer" + (" (it ran out of tokens)" if finish == "length" else ""))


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
             as_json=False, thinking=None, limit=None, effort=None) -> str:
        self.calls.append({"messages": messages, "tier": tier, "purpose": purpose, "thinking": thinking,
                           "effort": effort})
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
