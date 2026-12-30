"""`office_os dost doctor`: is everything Dost needs in place, and what to do next.

Each check is ok, warn or fail, with one line on what to do. It only reads:
Dost's own database, the settings in the environment, the check-in state file,
the LaunchAgent folder and whether the browser can be imported.
"""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from . import dost
from .config import Settings

OK, WARN, FAIL = "ok", "warn", "fail"
PLIST = "com.office-os.dost-checkin.plist"


def _c(name: str, level: str, detail: str, fix: str = "") -> Dict[str, str]:
    return {"name": name, "level": level, "detail": detail, "fix": fix}


def run(settings: Settings, now: Optional[float] = None, env: Optional[Mapping[str, str]] = None,
        home: Optional[Path] = None) -> Dict[str, Any]:
    now = time.time() if now is None else float(now)
    env = os.environ if env is None else env
    home = home or Path(env.get("HOME") or "~").expanduser()
    checks: List[Dict[str, str]] = []

    try:
        b = dost.board(settings, done_limit=0)
        open_n = sum(len(b[k]) for k in ("ready", "working", "waiting", "stopped", "suggested"))
        checks.append(_c("dost_db", OK, f"{dost.db_path(settings)}: {open_n} open task(s), {len(b['ready'])} ready for you"))
    except (OSError, sqlite3.Error) as exc:
        checks.append(_c("dost_db", FAIL, f"can't open {dost.db_path(settings)}: {exc}",
                         "check that Office OS's state folder exists and is writable"))
        return {"ok": False, "checks": checks}

    from . import think
    try:
        cfg = think.load_config(env)
        if cfg.enabled:
            checks.append(_c("nim_key", OK, "NVIDIA NIM key found; chat and brief rewording can use Nemotron"))
        else:
            checks.append(_c("nim_key", WARN, "no NVIDIA NIM key: chat answers only what code handles",
                             "set NVIDIA_API_KEY (or OFFICE_NIM_KEY_FILE) where Office runs"))
    except think.ThinkError as exc:
        checks.append(_c("nim_key", FAIL, str(exc), "fix the NIM settings in the environment"))

    from . import dost_brief
    try:
        tz = dost_brief.owner_tz(env)
        checks.append(_c("time_zone", OK, f"OFFICE_DOST_TZ={env.get('OFFICE_DOST_TZ')}") if tz else
                      _c("time_zone", WARN, "OFFICE_DOST_TZ isn't set; using this machine's time zone",
                         "set OFFICE_DOST_TZ=Asia/Kolkata so reminders and the brief follow your clock"))
    except dost.DostError as exc:
        checks.append(_c("time_zone", FAIL, str(exc), "use a name like Asia/Kolkata"))
    try:
        q = dost_brief.quiet_hours(env)
        checks.append(_c("quiet_hours", OK, "none" if q is None else f"{q[0]}:00 to {q[1]}:00"))
    except dost.DostError as exc:
        checks.append(_c("quiet_hours", FAIL, str(exc), "set OFFICE_DOST_QUIET like 22-9, or off"))

    plist = home / "Library" / "LaunchAgents" / PLIST
    state = dost_brief._load_seen(settings)
    last = state.get("last_check")
    if last and now - float(last) < 6 * 3600:
        checks.append(_c("timer", OK, f"last check-in {int((now - float(last)) // 60)} minutes ago"))
    elif env.get("SPACE_ID"):
        checks.append(_c("timer", WARN, "no check-in in the last 6 hours on the Space",
                         "restart the Space: Dost's timer starts with it"))
    elif plist.is_file():
        checks.append(_c("timer", WARN, f"{plist} is there, but no check-in in the last 6 hours",
                         f"launchctl load {plist}"))
    else:
        checks.append(_c("timer", WARN, "nothing runs reminders, schedules, the brief or check-ins yet",
                         f"python3 -m office_os dost checkin-plist > {plist} && launchctl load {plist}"))

    pending = dost.outbox(settings, True, 500)
    if pending and (len(pending) > 20 or now - pending[0]["ts"] > 86400):
        checks.append(_c("outbox", WARN, f"{len(pending)} message(s) waiting, the oldest from "
                                         f"{int((now - pending[0]['ts']) // 3600)} hours ago",
                         "nothing is delivering Dost's messages: point Dost's chat at dost_outbox and "
                         "dost_outbox_ack"))
    else:
        checks.append(_c("outbox", OK, f"{len(pending)} message(s) waiting"))

    has_browser = importlib.util.find_spec("office_os.browser") is not None
    has_pw = importlib.util.find_spec("playwright") is not None
    hosts = (env.get("OFFICE_BROWSER_ALLOWED_HOSTS") or "").strip()
    if not has_browser:
        checks.append(_c("browser", WARN, "Office's browser isn't in this install", "merge the browser PR"))
    elif not has_pw and env.get("SPACE_ID"):
        checks.append(_c("browser", OK, "browser jobs run on the Mac, not on the Space"))
    elif not has_pw:
        checks.append(_c("browser", WARN, "Playwright isn't installed, so browser jobs can't start",
                         "pip install 'office-os[browser]' && playwright install chromium"))
    elif not hosts:
        checks.append(_c("browser", WARN, "no sites allowed yet, so the browser opens nothing",
                         "set OFFICE_BROWSER_ALLOWED_HOSTS to the sites Dost may use"))
    else:
        checks.append(_c("browser", OK, f"allowed sites: {hosts}"))

    try:
        from . import dost_routines
        failing = [r["name"] for r in dost_routines.routines(settings, env={})["scheduled"]
                   if str(r.get("last_result", "")).startswith("failed")]
        checks.append(_c("schedules", WARN, "last run failed: " + ", ".join(failing[:5]),
                         "python3 -m office_os dost routines") if failing else
                      _c("schedules", OK, "no scheduled task failed its last run"))
    except dost.DostError as exc:
        checks.append(_c("schedules", WARN, str(exc)))

    return {"ok": not any(c["level"] == FAIL for c in checks), "checks": checks}


def render(result: Dict[str, Any]) -> str:
    mark = {OK: "ok  ", WARN: "warn", FAIL: "FAIL"}
    lines = [f"{mark[c['level']]} {c['name']:12s} {c['detail']}" + (f"\n     -> {c['fix']}" if c["fix"] and
                                                                       c["level"] != OK else "")
             for c in result["checks"]]
    return "\n".join(lines) + "\n"
