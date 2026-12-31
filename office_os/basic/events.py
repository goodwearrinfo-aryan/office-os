"""Basic Office events: one small JSONL file of agent happenings, read back as a board."""
from __future__ import annotations

import json
import os
import re
import threading
import time

FILE = "events.jsonl"
KEEP = 500
STATES = ("working", "waiting", "idle", "failed")
MAX_CHARS = 80
MAX_LINES = 4
MAX_LOG = 8
HANDOVER_SECONDS = 5.0
IDLE_SECONDS = 15 * 60
SECRET = re.compile(r"(sk-[A-Za-z0-9_\-]+|ghp_[A-Za-z0-9]+|hf_[A-Za-z0-9]+|nvapi-[A-Za-z0-9_\-]+|AKIA[A-Z0-9]{8,}|Bearer\s+[A-Za-z0-9._\-]+)")

_lock = threading.Lock()


def _clean(text):
    """Hide key-like text and put everything on one line, cut to 80 characters."""
    text = SECRET.sub("[hidden]", str(text))
    return text.replace("\n", " ").replace("\r", " ").strip()[:MAX_CHARS]


def _path(folder):
    """Return the events file path for a folder."""
    return os.path.join(str(folder), FILE)


def add(folder, agent, state, task="", line="", question="", group="Your agents", to="", now=None):
    """Append one event line, creating the folder, or raise ValueError for bad input."""
    if state not in STATES:
        raise ValueError("Unknown state: %s" % state)
    name = _clean(agent)
    if not name:
        raise ValueError("Agent name must not be empty")
    at = time.time() if now is None else float(now)
    record = {
        "at": at,
        "agent": name,
        "state": state,
        "task": _clean(task),
        "line": _clean(line),
        "question": _clean(question),
        "group": _clean(group) or "Your agents",
        "to": _clean(to),
    }
    with _lock:
        os.makedirs(str(folder), exist_ok=True)
        with open(_path(folder), "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        _trim(folder)


def _trim(folder):
    """Keep only the newest KEEP lines when the file grows past KEEP * 2."""
    path = _path(folder)
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return
    if len(lines) <= KEEP * 2:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines[-KEEP:]) + "\n")
    os.replace(tmp, path)


def _read(folder):
    """Read every JSON object line from the events file."""
    try:
        with open(_path(folder), encoding="utf-8") as f:
            raw = f.read().splitlines()
    except OSError:
        return []
    out = []
    for line in raw:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def _short_id(name, taken):
    """Return a short stable unique id for a name."""
    base = re.sub(r"[^a-z0-9]+", "", name.lower()) or "agent"
    id_ = base
    n = 2
    while id_ in taken:
        id_ = base + str(n)
        n += 1
    taken.add(id_)
    return id_


def board(folder, now=None):
    """Read the events file and return the board dict."""
    at = time.time() if now is None else float(now)
    records = _read(folder)
    groups = []
    agents = {}
    taken = set()
    handovers = []
    log = []
    for rec in records:
        name = rec.get("agent", "")
        if name not in agents:
            agents[name] = {
                "id": _short_id(name, taken),
                "name": name,
                "state": "idle",
                "task": "",
                "since": rec.get("at", at),
                "lines": [],
                "question": "",
                "group": rec.get("group", "Your agents"),
                "last": rec.get("at", at),
            }
            groups.append(agents[name]["group"])
        a = agents[name]
        state = rec.get("state", a["state"])
        if state != a["state"]:
            a["since"] = rec.get("at", a["since"])
        a["state"] = state
        if rec.get("task"):
            a["task"] = rec["task"]
        if rec.get("question"):
            a["question"] = rec["question"]
        if state != "waiting":
            a["question"] = ""
        if rec.get("line"):
            a["lines"] = (a["lines"] + [rec["line"]])[-MAX_LINES:]
        a["last"] = rec.get("at", a["last"])
        if rec.get("to"):
            handovers.append({"rec": rec, "at": rec.get("at", at)})
            log.append({"at": rec.get("at", at), "text": _handed_text(rec)})
    for a in agents.values():
        if a["state"] == "working" and at - a["last"] >= IDLE_SECONDS:
            a["state"] = "idle"
            a["lines"] = (a["lines"] + ["Not seen for 15 minutes"])[-MAX_LINES:]
    seen = []
    out_groups = []
    for gname in groups:
        if gname in seen:
            continue
        seen.append(gname)
        out_groups.append({
            "name": gname,
            "agents": [a for a in agents.values() if a["group"] == gname],
        })
    live = [h for h in handovers if at - h["at"] < HANDOVER_SECONDS]
    return {
        "title": "Your agents",
        "sample": False,
        "at": at,
        "groups": out_groups,
        "handovers": [
            {"from": agents[h["rec"]["agent"]]["id"], "to": _to_id(h["rec"]["to"], agents, taken), "task": h["rec"].get("task", "")}
            for h in live
        ],
        "log": sorted(log, key=lambda x: -x["at"])[:MAX_LOG],
    }


def _to_id(name, agents, taken):
    """Return the id for a handover target, reserving one if it is not an agent."""
    if name in agents:
        return agents[name]["id"]
    return _short_id(name, taken)


def _handed_text(rec):
    """Return the log line for a handover."""
    return "%s handed %s to %s" % (rec.get("agent", ""), rec.get("task", "") or "their task", rec.get("to", ""))
