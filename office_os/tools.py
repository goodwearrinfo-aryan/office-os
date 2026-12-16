"""The operations Office OS offers, described once and used by both the MCP
server and the HTTP API.

All tools read, except the two `submit_*` tools, which only drop a file into
the brain's or the mini worker's inbox. No tool approves, declines, trades,
sends or deletes anything: approving stays with Duet in the office repo.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List

from . import bridge, digest, insights, status
from .brain import STATUSES
from .config import Settings


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: Dict[str, Any]
    handler: Callable[[Settings, Dict[str, Any]], Any]
    writes: bool = False


def _obj(props: Dict[str, Any], required: List[str] = ()) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(required),
            "additionalProperties": False}


def _limit(args: Dict[str, Any], default: int = 20) -> int:
    return int(args.get("limit", default))


def _hours(args: Dict[str, Any], default: float = 24) -> float:
    try:
        value = float(args.get("hours", default))
    except (TypeError, ValueError):
        raise bridge.BridgeError("hours must be a number")
    if not 1 <= value <= 720:
        raise bridge.BridgeError("hours must be between 1 and 720")
    return value


TOOLS: List[Tool] = [
    Tool(
        "office_health",
        "Health of the office: brain database, brain loop activity, stuck tasks, "
        "pending Duet approvals and the mini worker queue.",
        _obj({}),
        lambda s, a: status.health(s),
    ),
    Tool(
        "office_needs_you",
        "What is waiting on the owner: pending Duet approvals, tasks that failed in "
        "the last day and tasks stuck in progress.",
        _obj({}),
        lambda s, a: status.needs_you(s),
    ),
    Tool(
        "office_tasks",
        "List brain tasks, newest first, optionally by status.",
        _obj({
            "status": {"type": "string", "enum": list(STATUSES)},
            "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
        }),
        lambda s, a: status.reader(s).tasks(a.get("status"), _limit(a)),
    ),
    Tool(
        "office_task",
        "One brain task by its task_id, with its result.",
        _obj({"task_id": {"type": "string"}}, ["task_id"]),
        lambda s, a: status.reader(s).task(str(a["task_id"])),
    ),
    Tool(
        "office_events",
        "Recent brain events (decisions, audits, sweeps), newest first, optionally for one agent.",
        _obj({
            "agent": {"type": "string"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 30},
        }),
        lambda s, a: status.reader(s).events(a.get("agent"), _limit(a, 30)),
    ),
    Tool(
        "office_brief",
        "The latest daily brief Duet wrote, as markdown.",
        _obj({}),
        lambda s, a: status.reader(s).latest_brief(),
    ),
    Tool(
        "mini_queue",
        "The mini worker's queue: whether it is paused, how many tasks wait, recent answers.",
        _obj({"limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 20}}),
        lambda s, a: bridge.mini_queue(s, _limit(a)),
    ),
    Tool(
        "mini_result",
        "The answer to one mini worker task, or whether it is still waiting.",
        _obj({"id": {"type": "string"}}, ["id"]),
        lambda s, a: bridge.mini_result(s, str(a["id"])),
    ),
    Tool(
        "office_search",
        "Find brain tasks whose title, body or result contains some text.",
        _obj({
            "text": {"type": "string", "minLength": 2},
            "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 20},
        }, ["text"]),
        lambda s, a: status.reader(s).search_tasks(str(a["text"]), _limit(a)),
    ),
    Tool(
        "office_digest",
        "A markdown snapshot of the office: failing checks, what needs the owner, the last "
        "N hours of work, quiet agents and the mini worker.",
        _obj({"hours": {"type": "number", "minimum": 1, "maximum": 720, "default": 24}}),
        lambda s, a: digest.summary(s, _hours(a)),
    ),
    Tool(
        "office_agents",
        "Brain agent roster: each agent's cycle, when it last logged an event, whether it "
        "looks active or quiet, and how many tasks it has in progress.",
        _obj({}),
        lambda s, a: insights.agents(s, status.reader(s)),
    ),
    Tool(
        "office_throughput",
        "Brain tasks created, done and failed over the last N hours, with failure rate "
        "and a split by category and by agent.",
        _obj({"hours": {"type": "number", "minimum": 1, "maximum": 720, "default": 24}}),
        lambda s, a: insights.throughput(status.reader(s), _hours(a)),
    ),
    Tool(
        "office_locks",
        "Advisory locks the brain holds, flagging any held longer than an hour.",
        _obj({}),
        lambda s, a: {"locks": status.reader(s).locks(),
                      "stale": insights.stale_locks(status.reader(s))},
    ),
    Tool(
        "mini_stats",
        "Mini worker answers over the last N hours: completion rate, and counts by "
        "status, model and task type.",
        _obj({"hours": {"type": "number", "minimum": 1, "maximum": 720, "default": 24}}),
        lambda s, a: insights.mini_stats(s, _hours(a)),
    ),
    Tool(
        "submit_brain_task",
        "Queue a task for the office brain by dropping it in the brain's inbox. "
        "The brain decides who works on it; anything outward still waits for a Duet approval.",
        _obj({
            "title": {"type": "string", "maxLength": bridge.MAX_TITLE},
            "body": {"type": "string", "maxLength": bridge.MAX_TEXT},
            "category": {"type": "string", "default": "general"},
        }, ["title"]),
        lambda s, a: bridge.submit_brain_task(
            s, a["title"], a.get("body", ""), a.get("category", "general")),
        writes=True,
    ),
    Tool(
        "submit_mini_task",
        "Give the mini worker a prompt to answer with its local model. Returns the task id; "
        "read the answer later with mini_result.",
        _obj({
            "prompt": {"type": "string", "maxLength": bridge.MAX_TEXT},
            "type": {"type": "string", "default": "analysis"},
            "priority": {"type": "integer", "minimum": 1, "maximum": 5, "default": 3},
            "repeat": {"type": "string", "enum": list(bridge.REPEATS)},
            "chain": {"type": "string"},
        }, ["prompt"]),
        lambda s, a: bridge.submit_mini_task(
            s, a["prompt"], a.get("type", "analysis"), a.get("priority", 3),
            a.get("repeat"), a.get("chain")),
        writes=True,
    ),
]

BY_NAME: Dict[str, Tool] = {t.name: t for t in TOOLS}


def call(settings: Settings, name: str, args: Dict[str, Any] | None) -> Any:
    tool = BY_NAME.get(name)
    if tool is None:
        raise KeyError(name)
    args = dict(args or {})
    allowed = set(tool.schema["properties"])
    unknown = set(args) - allowed
    if unknown:
        raise bridge.BridgeError(f"unknown argument(s): {', '.join(sorted(unknown))}")
    missing = [r for r in tool.schema["required"] if r not in args]
    if missing:
        raise bridge.BridgeError(f"missing argument(s): {', '.join(missing)}")
    return tool.handler(settings, args)
