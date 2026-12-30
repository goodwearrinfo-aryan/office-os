"""Setup checks: is everything Office OS needs where it expects it?

Each check is ok, warn or fail. `python3 -m office_os doctor` exits 1 when
anything fails. Nothing here writes, except a probe file in each inbox folder
that is created and removed at once to prove the folder is writable.
"""
from __future__ import annotations

import os
import socket
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from . import auth, think
from .api import LOOPBACK, MIN_TOKEN
from .brain import NOT_ALLOWED
from .config import Settings

OK, WARN, FAIL = "ok", "warn", "fail"


def _check(name: str, level: str, detail: str) -> Dict[str, str]:
    return {"name": name, "level": level, "detail": detail}


def _writable(folder: Path) -> bool:
    try:
        with tempfile.NamedTemporaryFile(dir=str(folder), prefix=".office-os-probe-"):
            return True
    except OSError:
        return False


def port_free(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def run(settings: Settings, check_port: bool = True) -> Dict[str, Any]:
    checks: List[Dict[str, str]] = []
    py = sys.version_info
    checks.append(_check("python", OK if py >= (3, 9) else FAIL, f"{py.major}.{py.minor}.{py.micro}"))

    db = settings.brain_db
    try:
        found = db.is_file()
    except PermissionError:
        found = None
    if found is None:
        checks.append(_check("brain_db", FAIL, NOT_ALLOWED.format(db)))
    elif not found:
        checks.append(_check("brain_db", FAIL, f"not found at {db}"))
    else:
        try:
            conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            conn.close()
        except sqlite3.Error as exc:
            checks.append(_check("brain_db", FAIL, f"can't open {db}: {exc}"))
        else:
            missing = {"tasks", "events", "locks"} - tables
            checks.append(_check("brain_db", FAIL if missing else OK,
                                 f"missing tables: {', '.join(sorted(missing))}" if missing else str(db)))
            checks.append(_check("duet", OK if "approvals" in tables else WARN,
                                 "approvals table present" if "approvals" in tables
                                 else "no approvals table; pull the office repo and restart the brain to get Duet"))

    for name, folder in (("brain_inbox", settings.brain_inbox), ("mini_inbox", settings.mini_inbox)):
        if name == "mini_inbox" and not settings.mini_installed:
            checks.append(_check(name, OK, f"no mini worker at {settings.mini_root}; it's optional"))
            continue
        try:
            there = folder.is_dir()
        except PermissionError:
            checks.append(_check(name, FAIL, NOT_ALLOWED.format(folder)))
            continue
        if not there:
            parent_ok = folder.parent.is_dir()
            checks.append(_check(name, WARN if parent_ok else FAIL,
                                 f"{folder} doesn't exist yet" + (" (created on first submit)" if parent_ok else "")))
        else:
            ok = _writable(folder)
            checks.append(_check(name, OK if ok else FAIL, str(folder) if ok else f"{folder} isn't writable"))

    try:
        reports = settings.reports.is_dir()
    except PermissionError:
        reports = False
    checks.append(_check("reports", OK if reports else WARN,
                         str(settings.reports) if reports else f"{settings.reports} not found; no briefs to show"))
    if settings.mini_stop_file.exists():
        checks.append(_check("mini_worker", WARN, "STOP file present, worker is paused"))

    try:
        tc = think.load_config()
        checks.append(_check("think", OK, (
            "NIM key set; " + ", ".join(f"{k}={v}" for k, v in tc.models.items())) if tc.enabled
            else "no NIM key; model calls are off"))
    except think.ThinkError as exc:
        checks.append(_check("think", WARN, str(exc)))

    if settings.token is None:
        checks.append(_check("token", OK, "not set; the API is read-only"))
    elif len(settings.token) < MIN_TOKEN:
        checks.append(_check("token", FAIL, f"shorter than {MIN_TOKEN} characters"))
    else:
        checks.append(_check("token", OK, "set; the API accepts writes with it"))
    try:
        named = auth.list_tokens(settings)
    except auth.AuthError as exc:
        named = []
        checks.append(_check("tokens", FAIL, str(exc)))
    else:
        if not named:
            checks.append(_check("tokens", OK, "no named tokens; /mcp over HTTP is off "
                                               "(stdio MCP still works)"))
        else:
            approvers = [t["name"] for t in named if "approve" in t["scopes"]]
            detail = f"{len(named)} named" + (f"; can approve: {', '.join(approvers)}" if approvers else "")
            checks.append(_check("tokens", OK, detail))
        if settings.tokens_file.exists() and not auth.file_is_private(settings.tokens_file):
            checks.append(_check("tokens_file", FAIL,
                                 f"{settings.tokens_file} is readable by others; chmod 600 it"))
    duet_cli = Path(settings.duet_command[1])
    checks.append(_check("duet_cli", OK if duet_cli.is_file() else WARN,
                         str(duet_cli) if duet_cli.is_file()
                         else f"{duet_cli} not found; approve_request and decline_request won't work"))
    if settings.host not in LOOPBACK:
        signed_in = settings.sso is not None or auth.tokens_configured(settings)
        checks.append(_check("host", WARN if signed_in else FAIL,
                             f"listening on {settings.host}, beyond this machine; " +
                             ("every read needs a sign-in" if signed_in else
                              "set up a token or single sign-on first")))
    if check_port:
        free = port_free(settings.host, settings.port)
        hint = "" if free else "; fine if that's Office OS itself, otherwise set OFFICE_OS_PORT"
        checks.append(_check("port", OK if free else WARN,
                             f"{settings.host}:{settings.port} " + ("is free" if free else "is in use") + hint))

    levels = [c["level"] for c in checks]
    return {"ok": FAIL not in levels, "checks": checks}


def text(report: Dict[str, Any]) -> str:
    marks = {OK: "ok  ", WARN: "warn", FAIL: "FAIL"}
    lines = [f"{marks[c['level']]}  {c['name']:12s} {c['detail']}" for c in report["checks"]]
    lines.append("Ready." if report["ok"] else "Fix the FAIL lines above.")
    return "\n".join(lines)
