"""Approving and declining Duet requests, through Duet itself.

Office OS never writes brain.db. To decide a request it runs the office's own
CLI, `duet.py approve|decline ID NOTE`, which owns that table and logs the
decision as a brain event. What Office OS adds:

  * the caller needs the `approve` scope;
  * `owner_said` is required: the owner's own words that approve or decline.
    They are written into Duet's note and the audit log, so every decision
    shows who asked for it and in what words;
  * the request must still be PENDING, checked before and after the call.
"""
from __future__ import annotations

import os
import subprocess
from typing import Any, Dict

from .brain import BrainReader
from .bridge import BridgeError
from .config import Settings

MAX_SAID = 500
TIMEOUT = 20


def _reader(settings: Settings) -> BrainReader:
    return BrainReader(settings.brain_db, settings.reports)


def _approval_id(value: Any) -> int:
    if isinstance(value, bool):
        raise BridgeError("id must be a positive whole number")
    if isinstance(value, int):
        n = value
    elif isinstance(value, str) and value.strip().isdigit():
        n = int(value.strip())
    else:
        raise BridgeError("id must be a positive whole number")
    if n < 1:
        raise BridgeError("id must be a positive whole number")
    return n


def _owner_said(text: Any) -> str:
    said = " ".join(str(text or "").split())
    if len(said) < 2:
        raise BridgeError("owner_said is required: quote the owner's own words that decide this")
    if len(said) > MAX_SAID:
        raise BridgeError(f"owner_said is longer than {MAX_SAID} characters")
    return said


def decide(settings: Settings, approval_id: Any, approve: bool, owner_said: Any,
           who: str = "office-os") -> Dict[str, Any]:
    n = _approval_id(approval_id)
    said = _owner_said(owner_said)
    before = _reader(settings).approval(n)
    if before is None:
        raise BridgeError(f"no approval #{n}")
    if before["status"] != "PENDING":
        raise BridgeError(f"approval #{n} is already {before['status'].lower()}")

    cmd = settings.duet_command
    if not os.path.isfile(cmd[1]):
        raise BridgeError(f"Duet CLI not found at {cmd[1]}; set OFFICE_DUET_CLI")
    note = f"via office-os ({who}); owner said: {said}"
    env = dict(os.environ)
    config_yaml = settings.office_tree / "brain" / "config.yaml"
    if "OFFICE_BRAIN_CONFIG" not in env and config_yaml.is_file():
        env["OFFICE_BRAIN_CONFIG"] = str(config_yaml)
    try:
        proc = subprocess.run(cmd + ["approve" if approve else "decline", str(n), note],
                              capture_output=True, text=True, timeout=TIMEOUT, env=env,
                              cwd=os.path.dirname(cmd[1]) or None)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BridgeError(f"couldn't run Duet: {exc}")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise BridgeError(f"Duet refused: {detail[-1] if detail else 'exit ' + str(proc.returncode)}")

    after = _reader(settings).approval(n) or {}
    want = "APPROVED" if approve else "DECLINED"
    if after.get("status") != want:
        raise BridgeError(f"Duet ran but approval #{n} reads {after.get('status')!r}, not {want}")
    return {"id": n, "status": after["status"], "summary": after.get("summary"),
            "kind": after.get("kind"), "requested_by": after.get("requested_by"),
            "note": after.get("note")}
