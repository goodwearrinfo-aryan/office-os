"""The office's brain: model calls to NVIDIA NIM, with daily caps and a token log.

There is no local model. Every call goes to NIM's OpenAI-style endpoint, at one
of three levels:

* ``fast``   Nemotron 3.5 Lightning (30B, 3B active): tags, routes, short replies
* ``medium`` Nemotron 3.5 Super (120B, 12B active): summaries, short fixes, images
* ``deep``   Kimi K3.1 Pro: plans, code changes, hard debugging

Plain code does everything that isn't a model call; only real thinking reaches
``deep``. Three things keep token use low and visible:

1. Each level has a cap on calls per day and on how long a prompt may be, and
   all levels share a daily token cap. A call past a cap is refused before
   anything is sent.
2. Every call adds one line to ``think.jsonl`` in Office OS's state folder:
   time, level, model, tokens in and out, how long it took and whether it
   worked. The prompt and the answer are never written there.
3. ``think_checked`` starts at the cheapest level you name and climbs one level
   only when your check says the answer won't do.

The key comes from ``NVIDIA_API_KEY`` or a file named by ``OFFICE_NIM_KEY_FILE``.
It is sent only to the NIM endpoint and never logged or printed.

Settings (environment):
  OFFICE_NIM_BASE_URL          default https://integrate.api.nvidia.com/v1
  OFFICE_THINK_MODEL_FAST      default nvidia/nemotron-3.5-lightning-30b-a3b
  OFFICE_THINK_MODEL_MEDIUM    default nvidia/nemotron-3.5-super-vl-120b-a12b
  OFFICE_THINK_MODEL_DEEP      default moonshotai/kimi-k3.1-pro
  OFFICE_THINK_CAP_FAST        calls a day, default 500
  OFFICE_THINK_CAP_MEDIUM      calls a day, default 150
  OFFICE_THINK_CAP_DEEP        calls a day, default 40
  OFFICE_THINK_TOKENS_PER_DAY  tokens in + out, all levels, default 2000000
  OFFICE_THINK_TIMEOUT         seconds per call, default 120
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple

from .config import Settings

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
LEVELS = ("fast", "medium", "deep")

# Model names as NVIDIA lists them on build.nvidia.com (Dec 2026). The Kimi name
# is the likely API form of the catalog's "kimi-k3.1-pro"; `think-models` shows
# the names the endpoint really serves.
DEFAULT_MODELS = {
    "fast": "nvidia/nemotron-3.5-lightning-30b-a3b",
    "medium": "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "deep": "moonshotai/kimi-k3.1-pro",
}
DEFAULT_CAPS = {"fast": 500, "medium": 150, "deep": 40}
MAX_OUTPUT = {"fast": 512, "medium": 1500, "deep": 4096}
# Short context is the cheapest saving there is: send a summary and the lines
# that matter, not whole files or chat histories.
MAX_PROMPT_CHARS = {"fast": 8_000, "medium": 32_000, "deep": 200_000}
DEFAULT_TOKENS_PER_DAY = 2_000_000
DEFAULT_TIMEOUT = 120.0

Opener = Callable[..., Any]


class ThinkError(RuntimeError):
    """The call was refused or failed. The message never holds the key."""


@dataclass(frozen=True)
class ThinkConfig:
    base_url: str
    models: Dict[str, str]
    caps: Dict[str, int]
    tokens_per_day: int
    timeout: float
    key: Optional[str]

    @property
    def enabled(self) -> bool:
        return bool(self.key)


def _int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ThinkError(f"{name} must be a whole number") from exc
    if value < 0:
        raise ThinkError(f"{name} can't be negative")
    return value


def _read_key(env: Mapping[str, str]) -> Optional[str]:
    key = (env.get("NVIDIA_API_KEY") or "").strip()
    if key:
        return key
    path = env.get("OFFICE_NIM_KEY_FILE")
    if path:
        try:
            return Path(path).expanduser().read_text().strip() or None
        except OSError:
            return None
    return None


def load_config(env: Optional[Mapping[str, str]] = None) -> ThinkConfig:
    env = os.environ if env is None else env
    base = (env.get("OFFICE_NIM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    if not base.startswith("https://") and not base.startswith("http://127.0.0.1") \
            and not base.startswith("http://localhost"):
        raise ThinkError("OFFICE_NIM_BASE_URL must be https (or a local proxy on 127.0.0.1)")
    models = {lvl: env.get(f"OFFICE_THINK_MODEL_{lvl.upper()}") or DEFAULT_MODELS[lvl]
              for lvl in LEVELS}
    caps = {lvl: _int(env, f"OFFICE_THINK_CAP_{lvl.upper()}", DEFAULT_CAPS[lvl]) for lvl in LEVELS}
    timeout = float(env.get("OFFICE_THINK_TIMEOUT") or DEFAULT_TIMEOUT)
    return ThinkConfig(base_url=base, models=models, caps=caps,
                       tokens_per_day=_int(env, "OFFICE_THINK_TOKENS_PER_DAY", DEFAULT_TOKENS_PER_DAY),
                       timeout=timeout, key=_read_key(env))


# --- the token log -----------------------------------------------------------

def ledger_path(settings: Settings) -> Path:
    return settings.state / "think.jsonl"


def _today(now: Optional[float] = None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(now if now is not None else time.time()))


def _append(settings: Settings, row: Dict[str, Any]) -> None:
    path = ledger_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(row, sort_keys=True) + "\n"
    fd = os.open(str(path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, line.encode())
    finally:
        os.close(fd)


def _rows(settings: Settings) -> Iterable[Dict[str, Any]]:
    path = ledger_path(settings)
    if not path.is_file():
        return
    with path.open() as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue


def usage(settings: Settings, day: Optional[str] = None,
          cfg: Optional[ThinkConfig] = None) -> Dict[str, Any]:
    """Calls and tokens for one day (default today), by level, with what's left."""
    cfg = cfg or load_config()
    day = day or _today()
    by_level = {lvl: {"calls": 0, "failed": 0, "tokens_in": 0, "tokens_out": 0} for lvl in LEVELS}
    for row in _rows(settings):
        if row.get("day") != day or row.get("level") not in by_level:
            continue
        b = by_level[row["level"]]
        b["calls"] += 1
        if not row.get("ok"):
            b["failed"] += 1
        b["tokens_in"] += int(row.get("tokens_in") or 0)
        b["tokens_out"] += int(row.get("tokens_out") or 0)
    total = sum(b["tokens_in"] + b["tokens_out"] for b in by_level.values())
    for lvl, b in by_level.items():
        b["cap"] = cfg.caps[lvl]
        b["left"] = max(cfg.caps[lvl] - b["calls"], 0)
        b["model"] = cfg.models[lvl]
    return {"day": day, "levels": by_level, "tokens": total,
            "tokens_cap": cfg.tokens_per_day, "tokens_left": max(cfg.tokens_per_day - total, 0),
            "enabled": cfg.enabled}


# --- the call ----------------------------------------------------------------

def _post(cfg: ThinkConfig, path: str, body: Dict[str, Any], opener: Opener) -> Dict[str, Any]:
    req = urllib.request.Request(
        cfg.base_url + path, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "Authorization": f"Bearer {cfg.key}"})
    try:
        with opener(req, timeout=cfg.timeout) as resp:
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raise ThinkError(f"NIM answered HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise ThinkError(f"couldn't reach NIM: {getattr(exc, 'reason', exc)}") from None
    except ValueError:
        raise ThinkError("NIM sent back something that isn't JSON") from None


_BACKEND: Optional[Callable[[List[Dict[str, str]], str, int], Tuple[str, str]]] = None


def use_backend(fn: Optional[Callable[[List[Dict[str, str]], str, int], Tuple[str, str]]]) -> None:
    """Let another NIM client make the calls: fn(messages, level, max_tokens) -> (text, model).
    It raises ThinkError when the call fails. None goes back to this module's own client."""
    global _BACKEND
    _BACKEND = fn


def think(settings: Settings, prompt: str, level: str = "fast", system: str = "",
          max_tokens: Optional[int] = None, caller: str = "office-os",
          cfg: Optional[ThinkConfig] = None,
          opener: Opener = urllib.request.urlopen) -> Dict[str, Any]:
    """One model call at one level. Returns {"text", "level", "model", "tokens_in", "tokens_out"}.

    Refused (ThinkError) before anything is sent when the key is missing, the
    level is unknown, the prompt is too long for the level, or a daily cap is
    used up. The reasoning a model returns is dropped, never stored or resent.
    """
    cfg = cfg or load_config()
    if level not in LEVELS:
        raise ThinkError(f"level must be one of {', '.join(LEVELS)}")
    if not cfg.enabled and _BACKEND is None:
        raise ThinkError("no NIM key: set NVIDIA_API_KEY or OFFICE_NIM_KEY_FILE")
    text = (prompt or "").strip()
    if not text:
        raise ThinkError("the prompt is empty")
    if len(text) + len(system) > MAX_PROMPT_CHARS[level]:
        raise ThinkError(f"the prompt is longer than {MAX_PROMPT_CHARS[level]} characters for "
                         f"{level}; send a summary and the lines that matter")
    today = usage(settings, cfg=cfg)
    if today["levels"][level]["left"] <= 0:
        raise ThinkError(f"today's cap of {cfg.caps[level]} {level} calls is used up")
    if today["tokens_left"] <= 0:
        raise ThinkError(f"today's cap of {cfg.tokens_per_day} tokens is used up")

    limit = min(max_tokens or MAX_OUTPUT[level], MAX_OUTPUT[level])
    messages: List[Dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": text})
    body = {"model": cfg.models[level], "messages": messages, "max_tokens": limit, "stream": False}

    started = time.time()
    row: Dict[str, Any] = {"ts": round(started, 3), "day": _today(started), "level": level,
                           "model": cfg.models[level], "caller": caller[:40]}
    try:
        if _BACKEND is not None:
            # another client makes the call (on the Space: the workers' own NIM client, with its
            # model fallbacks and rate limit); caps, the prompt limit and the log still apply here
            answer, model = _BACKEND(messages, level, limit)
            answer = (answer or "").strip()
            row.update(model=model, ok=bool(answer), tokens_in=0, tokens_out=0, finish="stop")
            if not answer:
                row["error"] = "empty answer"
                raise ThinkError("the model sent back an empty answer")
            return {"text": answer, "level": level, "model": model, "tokens_in": 0, "tokens_out": 0,
                    "finish": "stop"}
        data = _post(cfg, "/chat/completions", body, opener)
        choice = (data.get("choices") or [{}])[0]
        answer = ((choice.get("message") or {}).get("content") or "").strip()
        use = data.get("usage") or {}
        row.update(ok=bool(answer), tokens_in=int(use.get("prompt_tokens") or 0),
                   tokens_out=int(use.get("completion_tokens") or 0),
                   finish=choice.get("finish_reason"))
        if not answer:
            row["error"] = "empty answer"
            raise ThinkError("the model sent back an empty answer")
        return {"text": answer, "level": level, "model": cfg.models[level],
                "tokens_in": row["tokens_in"], "tokens_out": row["tokens_out"],
                "finish": row["finish"]}
    except ThinkError as exc:
        row.setdefault("ok", False)
        row.setdefault("error", str(exc)[:120])
        raise
    finally:
        row["ms"] = int((time.time() - started) * 1000)
        _append(settings, row)


def think_checked(settings: Settings, prompt: str, check: Callable[[str], bool],
                  start: str = "fast", top: str = "deep", system: str = "",
                  caller: str = "office-os", cfg: Optional[ThinkConfig] = None,
                  opener: Opener = urllib.request.urlopen) -> Dict[str, Any]:
    """Try the cheapest level first; climb one level only when `check` fails.

    `check` is plain code (valid JSON, a known word, tests pass). One try per
    level. Returns the first answer that passes, with "tries"; raises
    ThinkError when none does.
    """
    if start not in LEVELS or top not in LEVELS or LEVELS.index(start) > LEVELS.index(top):
        raise ThinkError("start and top must be levels, with start no higher than top")
    tries: List[str] = []
    last_error = "no answer passed the check"
    for level in LEVELS[LEVELS.index(start):LEVELS.index(top) + 1]:
        tries.append(level)
        try:
            result = think(settings, prompt, level=level, system=system, caller=caller,
                           cfg=cfg, opener=opener)
        except ThinkError as exc:
            last_error = str(exc)
            if "cap" in last_error or "no NIM key" in last_error:
                break
            continue
        if check(result["text"]):
            result["tries"] = tries
            return result
    raise ThinkError(f"{last_error} (tried {', '.join(tries)})")


def models(cfg: Optional[ThinkConfig] = None,
           opener: Opener = urllib.request.urlopen) -> List[str]:
    """The model names the NIM endpoint serves, to confirm the configured ones."""
    cfg = cfg or load_config()
    if not cfg.enabled:
        raise ThinkError("no NIM key: set NVIDIA_API_KEY or OFFICE_NIM_KEY_FILE")
    req = urllib.request.Request(cfg.base_url + "/models", method="GET",
                                 headers={"Authorization": f"Bearer {cfg.key}",
                                          "Accept": "application/json"})
    try:
        with opener(req, timeout=cfg.timeout) as resp:
            data = json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raise ThinkError(f"NIM answered HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise ThinkError(f"couldn't reach NIM: {getattr(exc, 'reason', exc)}") from None
    except ValueError:
        raise ThinkError("NIM sent back something that isn't JSON") from None
    return sorted(m.get("id", "") for m in data.get("data") or [] if m.get("id"))
