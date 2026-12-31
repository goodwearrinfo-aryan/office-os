"""Show Claude Code sessions and helpers as agents on the live page.

This is an independent tool, not made by Anthropic. Basic Office only
watches: it never sends, pays, deletes or merges, and it stores no
prompts, replies, commands, paths or tool inputs — only a tool's name.
"""
from __future__ import annotations

import json

GROUP = "Claude Code"

# hook_event_name -> (state, line)
SESSION_EVENTS = {
    "SessionStart": ("idle", "Ready"),
    "UserPromptSubmit": ("working", "Started on your message"),
    "PreToolUse": ("working", None),  # line names the tool
    "Notification": ("waiting", "Waiting for you"),
    "Stop": ("idle", "Finished its turn"),
    "SessionEnd": ("idle", "Closed"),
}

HELPER_EVENTS = {"SubagentStart", "PreToolUse", "SubagentStop"}


def _session_name(payload):
    """Name the session agent from the folder and session id."""
    import pathlib
    folder_name = pathlib.Path(str(payload.get("cwd") or "Session")).name or "Session"
    return "{} {}".format(folder_name, str(payload.get("session_id") or "Sess")[:4])


def _helper_name(payload):
    """Name a helper agent from its type and id."""
    kind = str(payload.get("agent_type") or "Helper")
    return "{} {}".format(kind, str(payload.get("agent_id") or "")[:4] or "help")


def _tool_line(payload):
    """Line for a tool use, naming only the tool."""
    return "Using {}".format(payload.get("tool_name") or "a tool")


def _add(folder, agent, state, line, now=None, **extra):
    """Send one event to events.add, hiding the clock when absent."""
    from . import events
    kwargs = dict(extra)
    if now is not None:
        kwargs["at"] = now
    events.add(folder, agent, state, line=line, group=GROUP, **kwargs)


def note(folder, payload, now=None):
    """Turn one hook payload into events.add calls."""
    name = payload.get("hook_event_name")
    if name in HELPER_EVENTS and (payload.get("agent_id") or payload.get("agent_type")):
        helper = _helper_name(payload)
        if name == "SubagentStart":
            _add(folder, _session_name(payload), "working", "Started a helper",
                 now=now, to=helper)
            _add(folder, helper, "working", "Started", now=now)
        elif name == "SubagentStop":
            _add(folder, helper, "idle", "Finished", now=now)
        else:
            _add(folder, helper, "working", _tool_line(payload), now=now)
        return
    if name in SESSION_EVENTS:
        state, line = SESSION_EVENTS[name]
        if line is None:
            line = _tool_line(payload)
        extra = {"question": line} if state == "waiting" else {}
        _add(folder, _session_name(payload), state, line, now=now, **extra)


def main(folder, stdin):
    """Read one hook payload, note it, always return 0 and print nothing."""
    try:
        payload = json.loads(stdin.read())
        if isinstance(payload, dict):
            note(folder, payload)
    except Exception:
        pass
    return 0


def settings(command):
    """Return the dict to paste into .claude/settings.json."""
    names = ["SessionStart", "UserPromptSubmit", "PreToolUse", "Notification",
             "SubagentStart", "SubagentStop", "Stop", "SessionEnd"]
    entry = [{"hooks": [{"type": "command", "command": command, "async": True}]}]
    return {"hooks": {name: entry for name in names}}
