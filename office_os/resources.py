"""MCP resources and prompts for Office OS.

Resources are read-only views an MCP client can attach as context:

  office://health              health checks, as JSON
  office://needs-you           what waits on the owner, as JSON
  office://brief/latest        the newest daily brief, as markdown
  office://digest              a 24-hour snapshot, as markdown
  office://agents              the brain's agent roster, as JSON
  office://rules               the owner's saved Duet rules, as JSON
  office://tasks/{task_id}     one brain task
  office://approvals/{id}      one Duet request
  office://mini/results/{id}   one mini worker answer

Prompts are ready-made requests that pull those views in:

  morning_review      what changed overnight and what needs the owner
  triage_failures     why tasks failed and what to do about each
  decide_approval     lay out one Duet request so the owner can decide it
  weekly_report       a week of office work, for the owner
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from . import approvals, bridge, digest, insights, status
from .config import Settings

JSON, MARKDOWN = "application/json", "text/markdown"


class NotFound(LookupError):
    pass


def _json(value: Any) -> str:
    return json.dumps(value, indent=2, default=str)


@dataclass(frozen=True)
class Resource:
    uri: str
    name: str
    description: str
    mime: str
    read: Callable[[Settings], str]


@dataclass(frozen=True)
class Template:
    uri_template: str
    pattern: "re.Pattern[str]"
    name: str
    description: str
    mime: str
    read: Callable[[Settings, str], Optional[str]]


def _brief(s: Settings) -> str:
    brief = status.reader(s).latest_brief()
    return brief["text"] if brief else "_No brief has been written yet._\n"


RESOURCES: List[Resource] = [
    Resource("office://health", "Office health",
             "Health checks for the brain database, brain loop, stuck tasks, locks and "
             "the mini worker.", JSON, lambda s: _json(status.health(s))),
    Resource("office://needs-you", "Needs you",
             "Pending Duet requests, tasks failed in the last day and tasks stuck in progress.",
             JSON, lambda s: _json(status.needs_you(s))),
    Resource("office://brief/latest", "Latest brief", "The newest daily brief Duet wrote.",
             MARKDOWN, _brief),
    Resource("office://digest", "24-hour digest",
             "Failing checks, what needs the owner, the last day of work, quiet agents and "
             "the mini worker.", MARKDOWN, lambda s: digest.build(s, 24)),
    Resource("office://agents", "Agent roster",
             "Each brain agent's cycle, last activity and tasks in progress.",
             JSON, lambda s: _json(insights.agents(s, status.reader(s)))),
    Resource("office://rules", "Owner's rules",
             "The rules the owner saved in Duet.", JSON,
             lambda s: _json(status.reader(s).owner_rules())),
]


def _task(s: Settings, task_id: str) -> Optional[str]:
    row = status.reader(s).task(task_id)
    return _json(row) if row else None


def _approval(s: Settings, raw: str) -> Optional[str]:
    row = status.reader(s).approval(approvals._approval_id(raw))
    return _json(row) if row else None


def _mini(s: Settings, task_id: str) -> Optional[str]:
    return _json(bridge.mini_result(s, task_id))


TEMPLATES: List[Template] = [
    Template("office://tasks/{task_id}", re.compile(r"^office://tasks/([A-Za-z0-9_.:-]{1,80})$"),
             "Brain task", "One brain task with its body and result.", JSON, _task),
    Template("office://approvals/{id}", re.compile(r"^office://approvals/(\d{1,9})$"),
             "Duet request", "One Duet request in full.", JSON, _approval),
    Template("office://mini/results/{id}",
             re.compile(r"^office://mini/results/([A-Za-z0-9_.-]{1,80})$"),
             "Mini worker answer", "One mini worker answer, or whether it still waits.",
             JSON, _mini),
]


def list_resources() -> List[Dict[str, Any]]:
    return [{"uri": r.uri, "name": r.name, "description": r.description, "mimeType": r.mime}
            for r in RESOURCES]


def list_templates() -> List[Dict[str, Any]]:
    return [{"uriTemplate": t.uri_template, "name": t.name, "description": t.description,
             "mimeType": t.mime} for t in TEMPLATES]


def read(settings: Settings, uri: str) -> Dict[str, Any]:
    for r in RESOURCES:
        if r.uri == uri:
            return {"uri": uri, "mimeType": r.mime, "text": r.read(settings)}
    for t in TEMPLATES:
        m = t.pattern.match(uri or "")
        if m:
            text = t.read(settings, m.group(1))
            if text is None:
                raise NotFound(f"nothing at {uri}")
            return {"uri": uri, "mimeType": t.mime, "text": text}
    raise NotFound(f"unknown resource: {uri}")


# --- prompts -------------------------------------------------------------------

@dataclass(frozen=True)
class Prompt:
    name: str
    title: str
    description: str
    arguments: List[Dict[str, Any]]
    build: Callable[[Settings, Dict[str, str]], List[Dict[str, Any]]]


def _user(text: str) -> Dict[str, Any]:
    return {"role": "user", "content": {"type": "text", "text": text}}


def _attach(settings: Settings, uri: str) -> Dict[str, Any]:
    return {"role": "user", "content": {"type": "resource", "resource": read(settings, uri)}}


def _hours(raw: Optional[str], default: float) -> float:
    if raw in (None, ""):
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError("hours must be a number")
    if not 1 <= value <= 720:
        raise ValueError("hours must be between 1 and 720")
    return value


def _morning(s: Settings, a: Dict[str, str]) -> List[Dict[str, Any]]:
    return [
        _attach(s, "office://brief/latest"),
        _attach(s, "office://needs-you"),
        _user("Here is my office this morning. In a few short lines: what changed overnight, "
              "what needs me and by when, and anything that looks wrong. Don't approve or "
              "queue anything; just tell me."),
    ]


def _triage(s: Settings, a: Dict[str, str]) -> List[Dict[str, Any]]:
    hours = _hours(a.get("hours"), 24)
    since = time.time() - hours * 3600
    failed = [t for t in status.reader(s).tasks("FAILED", 200) if (t.get("updated_at") or 0) >= since]
    return [
        {"role": "user", "content": {"type": "text", "text": "Failed brain tasks:\n" + _json(failed)}},
        _user(f"For each task that failed in the last {hours:g} hours, say in one line why it "
              "failed, going by its result, and what you'd do next: retry, fix something "
              "first, or drop it. Group repeats. Don't queue anything until I say."),
    ]


def _decide(s: Settings, a: Dict[str, str]) -> List[Dict[str, Any]]:
    n = approvals._approval_id(a.get("id"))
    return [
        _attach(s, f"office://approvals/{n}"),
        _attach(s, "office://rules"),
        _user(f"Lay out Duet request #{n} for me: what it would do, who asked, what it "
              "risks, and whether it fits my saved rules. Then ask me to approve or decline. "
              "Only call approve_request or decline_request after I answer, with my exact "
              "words in owner_said."),
    ]


def _weekly(s: Settings, a: Dict[str, str]) -> List[Dict[str, Any]]:
    return [
        {"role": "user", "content": {"type": "text", "text": digest.build(s, 168)}},
        _user("Write my weekly office report from this: what got done, what failed and why, "
              "which agents went quiet, and three things worth fixing next week. Keep it "
              "under 200 words."),
    ]


PROMPTS: List[Prompt] = [
    Prompt("morning_review", "Morning review",
           "What changed overnight and what needs the owner.", [], _morning),
    Prompt("triage_failures", "Triage failures",
           "Why brain tasks failed and what to do about each.",
           [{"name": "hours", "description": "How far back to look (1-720, default 24)",
             "required": False}], _triage),
    Prompt("decide_approval", "Decide a Duet request",
           "Lay out one pending request so the owner can approve or decline it.",
           [{"name": "id", "description": "The request's number", "required": True}], _decide),
    Prompt("weekly_report", "Weekly report", "A week of office work, for the owner.", [],
           _weekly),
]
PROMPTS_BY_NAME = {p.name: p for p in PROMPTS}


def list_prompts() -> List[Dict[str, Any]]:
    return [{"name": p.name, "title": p.title, "description": p.description,
             "arguments": p.arguments} for p in PROMPTS]


def get_prompt(settings: Settings, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    prompt = PROMPTS_BY_NAME.get(name)
    if prompt is None:
        raise NotFound(f"unknown prompt: {name}")
    args = {k: str(v) for k, v in (args or {}).items()}
    known = {x["name"] for x in prompt.arguments}
    extra = set(args) - known
    if extra:
        raise ValueError(f"unknown argument(s): {', '.join(sorted(extra))}")
    for x in prompt.arguments:
        if x["required"] and not args.get(x["name"]):
            raise ValueError(f"missing argument: {x['name']}")
    return {"description": prompt.description, "messages": prompt.build(settings, args)}


def complete(settings: Settings, ref: Dict[str, Any], argument: Dict[str, Any]) -> List[str]:
    """Suggestions for a prompt or template argument (completion/complete)."""
    name = argument.get("name")
    prefix = str(argument.get("value") or "")
    values: List[str] = []
    try:
        if name == "id":
            values = [str(a["id"]) for a in status.reader(settings).pending_approvals()]
        elif name == "task_id":
            values = [t["task_id"] for t in status.reader(settings).tasks(None, 100)]
        elif name == "hours":
            values = ["6", "24", "72", "168"]
    except Exception:
        values = []
    return [v for v in values if v.startswith(prefix)][:100]
