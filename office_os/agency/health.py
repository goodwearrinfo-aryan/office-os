"""Office watches its own room to work in, so the Space doesn't freeze.

On Dec 30 and Jan 1 the Space stopped starting programs ("[Errno 11] Resource temporarily
unavailable") hours after a restart, and nearly every build failed after that. This module reads
how full the container is (processes and threads against its limit, memory against its limit),
and Office acts before the limit: it closes the test programs it started that are still around,
takes fewer jobs until there is room again, and, only if that doesn't help, saves its state and
restarts itself once through Hugging Face. It closes only programs it started, and deletes no
file or record. What it last did is one plain line for the app.
"""
from __future__ import annotations

import errno
import json
import os
import signal
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

TIGHT = 0.80        # from here Office closes its leftovers and takes fewer jobs
FULL = 0.92         # staying here, or programs failing to start, leads to one restart
EAGAIN_RESTART = 3  # this many builds in a row that couldn't start a program
RESTART_GAP = 3 * 3600
FEWER_FOR = 600     # seconds of fewer workers after a tight reading
FILE = "health.json"

_STARTED: Dict[int, float] = {}  # process groups Office's test runs started: pgid -> when
_UP_SINCE = time.time()  # this process's start: no self-restart sooner than RESTART_GAP after it


def started(pgid: int) -> None:
    """Remember a process group that one of Office's test runs started."""
    _STARTED[int(pgid)] = time.time()


def _read_int(*paths: str) -> Optional[int]:
    for p in paths:
        try:
            text = Path(p).read_text().strip()
        except OSError:
            continue
        if text and text != "max":
            try:
                return int(text.split()[0])
            except ValueError:
                continue
    return None


def _threads_in_proc(proc: str) -> int:
    try:
        for line in Path(proc, "status").read_text().splitlines():
            if line.startswith("Threads:"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return 1


def readings(proc: str = "/proc", cgroup: str = "/sys/fs/cgroup") -> Dict[str, Any]:
    """How full the container is: tasks (processes and threads) and memory, with their limits."""
    tasks, zombies = 0, 0
    try:
        names = [d for d in os.listdir(proc) if d.isdigit()]
    except OSError:
        names = []
    for d in names:
        try:
            stat = Path(proc, d, "stat").read_text()
        except OSError:
            continue
        if stat[stat.rindex(")") + 2:].split()[0] == "Z":
            zombies += 1
        tasks += _threads_in_proc(os.path.join(proc, d))
    used = _read_int(f"{cgroup}/pids.current", f"{cgroup}/pids/pids.current")
    cap = _read_int(f"{cgroup}/pids.max", f"{cgroup}/pids/pids.max")
    try:
        import resource
        soft = resource.getrlimit(resource.RLIMIT_NPROC)[0]
        nproc = None if soft in (-1, resource.RLIM_INFINITY) else int(soft)
    except (ImportError, ValueError, OSError, AttributeError):
        nproc = None
    mem = _read_int(f"{cgroup}/memory.current", f"{cgroup}/memory/memory.usage_in_bytes")
    mem_cap = _read_int(f"{cgroup}/memory.max", f"{cgroup}/memory/memory.limit_in_bytes")
    if mem_cap and mem_cap > 1 << 50:  # cgroup v1 writes a huge number for "no limit"
        mem_cap = None
    return {"tasks": used if used is not None else tasks, "task_cap": cap or nproc, "zombies": zombies,
            "memory": mem, "memory_cap": mem_cap, "threads_here": _threads_in_proc(os.path.join(proc, "self"))}


def share(r: Dict[str, Any]) -> float:
    """The fullest of the limits, from 0 to 1; 0 where no limit can be read."""
    parts = [0.0]
    if r.get("task_cap"):
        parts.append(r["tasks"] / r["task_cap"])
    if r.get("memory") and r.get("memory_cap"):
        parts.append(r["memory"] / r["memory_cap"])
    return max(parts)


def is_eagain(exc_or_text: Any) -> bool:
    """A program couldn't start because the container has no room: Errno 11."""
    if isinstance(exc_or_text, OSError):
        return exc_or_text.errno == errno.EAGAIN
    t = str(exc_or_text or "")
    return "[Errno 11]" in t or "Resource temporarily unavailable" in t or "can't start new thread" in t


def close_leftovers(kill: Callable[[int, int], None] = os.killpg, older_than: float = 5.0,
                    now: Optional[float] = None) -> int:
    """Close the test programs Office started that are still around. Returns how many groups."""
    now = time.time() if now is None else now
    closed = 0
    for pgid, at in list(_STARTED.items()):
        if now - at < older_than:
            continue
        try:
            kill(pgid, signal.SIGKILL)
            closed += 1
        except (ProcessLookupError, PermissionError, OSError):
            pass
        _STARTED.pop(pgid, None)
    return closed


def _state(settings) -> Path:
    from .store import agency_root
    return Path(agency_root(settings)) / FILE


def load(settings) -> Dict[str, Any]:
    try:
        return json.loads(_state(settings).read_text())
    except (OSError, ValueError):
        return {}


def _save(settings, data: Dict[str, Any]) -> None:
    p = _state(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, p)


def note_eagain(settings, now: Optional[float] = None) -> int:
    """A build couldn't start a program: count it. Returns how many in a row."""
    d = load(settings)
    d["eagain_in_a_row"] = int(d.get("eagain_in_a_row") or 0) + 1
    d["eagain_at"] = time.time() if now is None else now
    _save(settings, d)
    return d["eagain_in_a_row"]


def fresh_start(settings) -> None:
    """A new server has room: a count carried over in a restored copy of the state starts again."""
    d = load(settings)
    if d.get("eagain_in_a_row") or d.get("full_ticks"):
        d["eagain_in_a_row"], d["full_ticks"] = 0, 0
        _save(settings, d)


def note_ok(settings) -> None:
    """A build's tests could start their programs, passed or failed: the count in a row starts again."""
    d = load(settings)
    if d.get("eagain_in_a_row"):
        d["eagain_in_a_row"] = 0
        _save(settings, d)


def fewer(settings, now: Optional[float] = None) -> bool:
    """Should the crew take fewer jobs right now, to make room?"""
    now = time.time() if now is None else now
    return float(load(settings).get("fewer_until") or 0) > now


def restart_space(env: Dict[str, str], post=None) -> bool:
    """Ask Hugging Face to restart this Space, with the token the Space already has."""
    space = str(env.get("SPACE_ID") or "").strip()
    token = "".join(str(env.get("HF_TOKEN") or "").split())
    if not space or not token or "/" not in space:
        return False
    url = f"https://huggingface.co/api/spaces/{space}/restart"

    def _post(u: str, headers: Dict[str, str]) -> int:
        req = urllib.request.Request(u, data=b"", method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:  # nosec B310: huggingface.co only
            return resp.status
    try:
        return 200 <= (post or _post)(url, {"Authorization": f"Bearer {token}"}) < 300
    except Exception:  # nosec B110: a failed restart is written down, never raised
        return False


def _when(ts: float) -> str:
    return time.strftime("%b %d, %H:%M UTC", time.gmtime(ts))


def tick(settings, env: Dict[str, str], save: Callable[[], Any] = lambda: None, read=None,
         restart=None, kill=os.killpg, now: Optional[float] = None,
         up_since: Optional[float] = None) -> Dict[str, Any]:
    """One look before each round: close leftovers and take fewer jobs when it's tight, and
    restart once (at most every few hours) when that didn't help. Returns what it did."""
    now = time.time() if now is None else now
    r = (read or readings)()
    s = share(r)
    d = load(settings)
    did: List[str] = []
    if s >= TIGHT:
        closed = close_leftovers(kill, now=now)
        d["fewer_until"] = now + FEWER_FOR
        did.append(f"it was {round(s * 100)}% full, so it closed {closed} leftover test run(s) and took fewer jobs")
    full_for = int(d.get("full_ticks") or 0) + 1 if s >= FULL else 0
    d["full_ticks"] = full_for
    stuck = int(d.get("eagain_in_a_row") or 0) >= EAGAIN_RESTART
    up = now - (_UP_SINCE if up_since is None else up_since)
    d["reading"] = {"share": round(s, 3), "tasks": r.get("tasks"), "task_cap": r.get("task_cap"),
                    "zombies": r.get("zombies"), "at": now}
    if (full_for >= 3 or stuck) and now - float(d.get("restart_at") or 0) >= RESTART_GAP and up >= RESTART_GAP:
        # written down first, so the copy that the save sends away (and a wiped disk brings back)
        # already says a restart happened and counts nothing in a row: it can't restart again
        d["restart_at"], d["full_ticks"], d["eagain_in_a_row"] = now, 0, 0
        did.append("it saved its state and restarted itself")
        d["last"] = f"{_when(now)}: {'; '.join(did)}."
        _save(settings, d)
        try:
            save()
        except Exception:  # nosec B110: the restart goes ahead; the last save stands
            pass
        if not (restart or (lambda: restart_space(env)))():
            did[-1] = "it saved its state; the restart through Hugging Face didn't go through"
            d["last"] = f"{_when(now)}: {'; '.join(did)}."
            _save(settings, d)
        return {"share": s, "did": did}
    if did:
        d["last"] = f"{_when(now)}: {'; '.join(did)}."
    _save(settings, d)
    return {"share": s, "did": did}


def line(settings) -> str:
    """What Office last did to keep room to work, in one plain line, or ''."""
    last = load(settings).get("last") or ""
    return f"Room to work: {last}" if last else ""
