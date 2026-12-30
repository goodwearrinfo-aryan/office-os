"""The free crew through Office's MCP server and HTTP API: one connector that Claude,
ChatGPT, Codex or any MCP client can use to see the crew and hand it jobs.

  crew_status      read    what the crew is doing, the queue by kind and today's NIM calls
  crew_jobs        read    the latest jobs, optionally by status or kind
  crew_job         read    one job, with what its worker wrote
  crew_reviews     read    PASS or FAIL for every reviewed PR, with reasons and a secrets check
  crew_queue_job   submit  queue a build job (code, tests, a draft PR) or a plan

Access goes through Office's own tokens and scopes (auth.py): reading needs `read`,
queueing needs `submit`. Queueing only adds a job to the crew's queue. The crew writes
only the files a build job lists, under office_os/, tests/ or docs/, runs every test and
ends at a draft PR; nothing here merges, deploys, sends, pays or deletes.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List

from .. import auth

KINDS = ("build", "upgrade")
OUT_CHARS = 4000


def _tool():
    from ..tools import Tool  # late: tools.py imports this module at its end
    return Tool


def _obj(props: Dict[str, Any], required: List[str] = ()) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


def _brief(j: Dict[str, Any]) -> Dict[str, Any]:
    pr = j.get("pr") or {}
    return {"id": j.get("id"), "kind": j.get("kind"), "title": j.get("title"), "status": j.get("status"),
            "model": j.get("model", ""), "worker": j.get("worker", ""), "tries": int(j.get("tries", 0) or 0),
            "error": str(j.get("error") or "")[:240], "draft_pr": pr.get("number")}


def status(settings, args, who) -> Dict[str, Any]:
    from . import crew, orchestra
    from .brain import Brain
    js = orchestra._jobs(settings).all()
    by: Dict[str, Dict[str, int]] = {}
    for j in js:
        by.setdefault(j.get("kind", "?"), {}).setdefault(j.get("status", "?"), 0)
        by[j.get("kind", "?")][j.get("status", "?")] += 1
    usage = Brain(settings, env={}).usage_today()
    return {"line": crew.status(settings), "jobs": by,
            "nim_calls_today": usage["calls"], "nim_cap": usage["cap"]}


def jobs(settings, args, who) -> List[Dict[str, Any]]:
    from . import orchestra
    out = [j for j in reversed(orchestra._jobs(settings).all())
           if (not args.get("status") or j.get("status") == args["status"])
           and (not args.get("kind") or j.get("kind") == args["kind"])]
    return [_brief(j) for j in out[:int(args.get("limit", 20))]]


def job(settings, args, who) -> Dict[str, Any]:
    from . import orchestra
    j = orchestra._jobs(settings).get(int(args["id"]))
    if not j:
        raise KeyError(f"no crew job #{args['id']}")
    out = dict(_brief(j), output=str(j.get("output") or "")[:OUT_CHARS],
               files_waiting=sorted((j.get("partial") or {}).get("files") or {}))
    if j.get("kind") == "build":
        out["writes"] = list((j.get("inputs") or {}).get("write") or [])
    return out


def reviews(settings, args, who) -> List[Dict[str, Any]]:
    from . import orchestra
    rows = orchestra.verdicts(settings)
    if args.get("verdict"):
        rows = [r for r in rows if r["verdict"] == args["verdict"]]
    return rows[:int(args.get("limit", 50))]


def queue(settings, args, who) -> Dict[str, Any]:
    from . import builder, orchestra
    kind, title, goal = args["kind"], str(args["title"]).strip(), str(args["goal"]).strip()
    tag = hashlib.sha256(f"{kind}\n{title}\n{goal}".encode()).hexdigest()[:12]
    ref = f"mcp:{who.name}:{kind}:{tag}"
    if kind == "build":
        spec = {"key": f"mcp-{tag}", "title": title, "goal": goal, "write": list(args.get("write") or []),
                "show": list(args.get("show") or [])}
        if not builder._ok_job(spec):
            raise ValueError("a build job needs a title, a goal and 1 to 6 files to write, all under "
                             "office_os/, tests/ or docs/ (never .github)")
        made = builder.seed(settings, [dict(spec, version=f"mcp-{who.name}")])
        j = made[0] if made else None
    else:
        j = orchestra.add(settings, "upgrade", title[:120], {"piece": str(args.get("piece") or "office"),
                                                               "goal": goal[:600]}, ref=ref)
    if j is None:
        return {"queued": False, "note": "the same job is already queued, running or done"}
    return {"queued": True, "id": j["id"], "kind": j["kind"],
            "note": "Queued for the free crew. A build ends at a draft PR at most; nothing merges."}


def tools():
    Tool = _tool()
    return [
        Tool("crew_status", "Office's free NIM crew: what it is doing now, the queue by kind and status, and "
             "today's NIM calls against the daily cap.", _obj({}), status, title="Crew status"),
        Tool("crew_jobs", "The crew's latest jobs, newest first, optionally only one status or kind.",
             _obj({"status": {"type": "string", "enum": ["queued", "running", "done", "failed"]},
                   "kind": {"type": "string"},
                   "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}}),
             jobs, title="Crew jobs"),
        Tool("crew_job", "One crew job by its number, with what its worker wrote and any files waiting.",
             _obj({"id": {"type": "integer", "minimum": 1}}, ["id"]), job, title="One crew job"),
        Tool("crew_reviews", "The crew's verdict on every open PR it reviewed: PASS only when every part of the "
             "change passed and no key or token was found, FAIL with the reasons otherwise. A verdict informs a "
             "person's merge decision; nothing merges on it.",
             _obj({"verdict": {"type": "string", "enum": ["PASS", "FAIL", "waiting", "unclear"]},
                   "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50}}),
             reviews, title="PR verdicts"),
        Tool("crew_queue_job",
             "Hand Office's free crew a job. kind 'build': a worker writes the listed files (1 to 6, under "
             "office_os/, tests/ or docs/), runs every test and opens a draft PR; give the goal in plain words "
             "with the functions, behaviour and tests you want. kind 'upgrade': a short build plan. Queueing "
             "never merges, deploys, sends, pays or deletes anything.",
             _obj({"kind": {"type": "string", "enum": list(KINDS)},
                   "title": {"type": "string", "minLength": 4, "maxLength": 120},
                   "goal": {"type": "string", "minLength": 20, "maxLength": 4000},
                   "write": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
                   "show": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
                   "piece": {"type": "string", "maxLength": 40}},
                  ["kind", "title", "goal"]),
             queue, scope=auth.SUBMIT, title="Queue a crew job", idempotent=True),
    ]
