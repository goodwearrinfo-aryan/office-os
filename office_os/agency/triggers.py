"""Triggers: start a pipeline on a schedule or when a webhook is called, like n8n's.

A trigger holds a pipeline (the same JSON the visual editor exports) and when to start it:

  schedule  "every 30m", "every 2h", "daily 09:00", "weekdays 18:30", "weekly mon,thu 10:00"
            (times in the owner's time zone, OFFICE_TZ_OFFSET, default +05:30)
  webhook   a secret token, shown once; a call with that token starts a run with the call's
            JSON as the run's input

A started run is an ordinary pipeline run: it still stops at every approval step, and a
tool that writes still can't run without a yes before it. A schedule that was missed while
Office was asleep runs once when it wakes, not once for every missed time. Webhook tokens
are kept only as hashes, compared in constant time, and each trigger takes at most
OFFICE_HOOKS_PER_HOUR calls an hour (default 60).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from .pipelines import PipelineError, validate
from .store import Store, agency_root

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MIN_EVERY = 5 * 60
MAX_BODY = 64 * 1024


class TriggerError(ValueError):
    pass


def _store(settings) -> Store:
    return Store(agency_root(settings), "triggers")


def _tz(env: Optional[Dict[str, str]] = None) -> timezone:
    raw = (os.environ if env is None else env).get("OFFICE_TZ_OFFSET", "+05:30").strip()
    m = re.match(r"^([+-])(\d{1,2}):?(\d{2})$", raw)
    if not m:
        return timezone(timedelta(hours=5, minutes=30))
    mins = int(m.group(2)) * 60 + int(m.group(3))
    return timezone(timedelta(minutes=mins if m.group(1) == "+" else -mins))


def parse_schedule(text: str) -> Dict[str, Any]:
    """Read a schedule in plain words. Raises TriggerError with what to write instead."""
    s = " ".join(str(text or "").lower().split())
    m = re.match(r"^every (\d+)\s*(m|min|mins|minutes|h|hr|hrs|hours)$", s)
    if m:
        secs = int(m.group(1)) * (60 if m.group(2).startswith("m") else 3600)
        if secs < MIN_EVERY:
            raise TriggerError("the shortest schedule is every 5 minutes")
        return {"every": secs}
    m = re.match(r"^(daily|weekdays|weekends|weekly ([a-z,]+)) (\d{1,2}):(\d{2})$", s)
    if m:
        hh, mm = int(m.group(3)), int(m.group(4))
        if hh > 23 or mm > 59:
            raise TriggerError("the time should be like 09:00 or 18:30")
        if m.group(1) == "daily":
            days = list(range(7))
        elif m.group(1) == "weekdays":
            days = list(range(5))
        elif m.group(1) == "weekends":
            days = [5, 6]
        else:
            names = [d.strip()[:3] for d in m.group(2).split(",") if d.strip()]
            if not names or any(d not in DAYS for d in names):
                raise TriggerError("name days like mon,thu")
            days = sorted({DAYS.index(d) for d in names})
        return {"days": days, "at": f"{hh:02d}:{mm:02d}"}
    raise TriggerError('write a schedule like "every 30m", "daily 09:00", "weekdays 18:30" or '
                       '"weekly mon,thu 10:00"')


def next_time(rule: Dict[str, Any], after: float, env: Optional[Dict[str, str]] = None) -> float:
    """The first start time strictly after `after` (a Unix time)."""
    if "every" in rule:
        return after + rule["every"]
    tz = _tz(env)
    local = datetime.fromtimestamp(after, tz)
    hh, mm = (int(x) for x in rule["at"].split(":"))
    for add in range(0, 8):
        day = (local + timedelta(days=add)).replace(hour=hh, minute=mm, second=0, microsecond=0)
        if day.weekday() in rule["days"] and day.timestamp() > after:
            return day.timestamp()
    raise TriggerError("no start time found in the next week")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def add(settings, name: str, spec: Dict[str, Any], tools: Dict[str, Any], schedule: str = "",
        webhook: bool = False, inputs: Optional[Dict[str, Any]] = None,
        now: Optional[float] = None, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Add a trigger. With `webhook`, the returned trigger carries its token once, under "token";
    only its hash is kept."""
    name = str(name or "").strip()[:80]
    if not name:
        raise TriggerError("give the trigger a name")
    if bool(schedule) == bool(webhook):
        raise TriggerError("a trigger is either a schedule or a webhook")
    try:
        validate(spec, tools)
    except PipelineError as exc:
        raise TriggerError(f"the pipeline isn't valid: {exc}")
    now = time.time() if now is None else now
    item: Dict[str, Any] = {"name": name, "spec": spec, "inputs": dict(inputs or {}), "on": True,
                            "runs": [], "calls": []}
    token = ""
    if schedule:
        rule = parse_schedule(schedule)
        item.update(kind="schedule", schedule=schedule, rule=rule, next_at=next_time(rule, now, env))
    else:
        token = secrets.token_urlsafe(24)
        item.update(kind="webhook", token_hash=_hash(token))
    saved = _store(settings).add(item)
    return dict(saved, token=token) if token else saved


def listing(settings, env: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    tz = _tz(env)
    out = []
    for t in _store(settings).all():
        row = {"id": t["id"], "name": t["name"], "kind": t["kind"], "on": t["on"],
               "pipeline": t["spec"].get("name", ""), "runs": len(t.get("runs", []))}
        if t["kind"] == "schedule":
            row["schedule"] = t["schedule"]
            row["next"] = datetime.fromtimestamp(t["next_at"], tz).strftime("%d %b %Y %H:%M")
        out.append(row)
    return out


def switch(settings, n: Any, on: bool) -> Dict[str, Any]:
    return _store(settings).update(n, lambda t: dict(t, on=bool(on)))


def run_due(settings, start: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]],
            now: Optional[float] = None, env: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """Start every scheduled pipeline whose time has come. `start(spec, inputs)` starts a run
    (Runner.start). A missed time runs once, then the next time is counted from now."""
    now = time.time() if now is None else now
    started = []
    for t in _store(settings).all():
        if t["kind"] != "schedule" or not t["on"] or t["next_at"] > now:
            continue
        nxt = next_time(t["rule"], now, env)
        # move the clock first, so a crash in the run can't start it again and again
        _store(settings).update(t["id"], lambda x: dict(x, next_at=nxt))
        try:
            run = start(t["spec"], dict(t["inputs"], trigger=t["name"], at=now))
            rec = {"at": now, "run": run.get("id"), "status": run.get("status")}
        except Exception as exc:  # the trigger keeps its schedule; the failure is kept
            rec = {"at": now, "error": str(exc)[:200]}
        _store(settings).update(t["id"], lambda x: dict(x, runs=(x.get("runs", []) + [rec])[-50:]))
        started.append(dict(rec, trigger=t["id"]))
    return started


def call_webhook(settings, token: str, body: Any, start: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]],
                 now: Optional[float] = None, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Start the pipeline whose webhook token this is, with the call's JSON as input."""
    now = time.time() if now is None else now
    raw = body if isinstance(body, (bytes, str)) else json.dumps(body)
    if len(raw.encode() if isinstance(raw, str) else raw) > MAX_BODY:
        raise TriggerError("the call's body is larger than 64 KB")
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        raise TriggerError("the call's body isn't JSON")
    h = _hash(str(token or ""))
    match = None
    for t in _store(settings).all():
        if t["kind"] == "webhook" and hmac.compare_digest(t["token_hash"], h):
            match = t
    if match is None or not match["on"]:
        raise TriggerError("no webhook trigger has this token, or it's switched off")
    per_hour = int((os.environ if env is None else env).get("OFFICE_HOOKS_PER_HOUR", "60") or 60)
    recent = [c for c in match.get("calls", []) if c > now - 3600]
    if len(recent) >= per_hour:
        raise TriggerError(f"this webhook already took {per_hour} calls in the last hour")
    _store(settings).update(match["id"], lambda x: dict(x, calls=(recent + [now])[-per_hour:]))
    run = start(match["spec"], dict(match["inputs"], body=data, trigger=match["name"]))
    _store(settings).update(match["id"], lambda x: dict(x, runs=(x.get("runs", []) + [
        {"at": now, "run": run.get("id"), "status": run.get("status")}])[-50:]))
    return {"trigger": match["id"], "run": run.get("id"), "status": run.get("status")}
