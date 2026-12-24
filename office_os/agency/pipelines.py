"""LLM agent pipelines with approval checkpoints, saved between steps.

A pipeline is plain JSON: a list of steps that run in order.

  llm       ask the brain; `prompt` may use {placeholders} from earlier steps;
            `json: true` parses the answer; `tier` is fast (default) or hard
  tool      call a registered Python tool with rendered `args`; `retries`
            tries again on failure. A tool that writes (sends, books, posts)
            must name, in `requires`, an approval step that came before it
  approval  stop and ask a person (a human check). The run waits, saved, and
            `resume` carries on once they decide. A no ends the run
  branch    `if` a simple comparison ("score.value >= 7") go to `then`,
            else to `else` (a step id, or "end"); or `go` to jump unconditionally
  team      several agents, each with its own role and prompt, answer the
            same job; their answers are saved under their names, so a later
            step (a lead, a reviewer) can weigh them

Each run is saved after every step, so a crash or a restart loses nothing,
and has a budget of brain calls (`max_llm_calls`, default 8). Placeholders and
conditions are read by a tiny parser, never eval'd.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from . import checks
from .brain import BrainError, parse_json
from .store import Store, agency_root

STEP_TYPES = ("llm", "tool", "approval", "branch", "team")
PLACEHOLDER = re.compile(r"\{([a-zA-Z_][\w.]*)\}")
COND = re.compile(r"^\s*([a-zA-Z_][\w.]*)\s*(==|!=|>=|<=|>|<|in)\s*(.+?)\s*$")
RUNNING, WAITING, DONE, FAILED, DECLINED = "running", "waiting", "done", "failed", "declined"
MAX_STEPS_PER_RUN = 200


class PipelineError(ValueError):
    pass


@dataclass
class Tool:
    fn: Callable[[Dict[str, Any], Dict[str, Any]], Any]
    writes: bool = False


def lookup(ctx: Dict[str, Any], path: str) -> Any:
    cur: Any = ctx
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            raise PipelineError(f"nothing at {path!r} yet")
    return cur


def render(value: Any, ctx: Dict[str, Any]) -> Any:
    if isinstance(value, str):
        whole = PLACEHOLDER.fullmatch(value)
        if whole:
            return lookup(ctx, whole.group(1))  # keep the type for a bare placeholder
        return PLACEHOLDER.sub(lambda m: str(lookup(ctx, m.group(1))), value)
    if isinstance(value, dict):
        return {k: render(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, ctx) for v in value]
    return value


def _literal(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text.strip("'\"")


def condition(expr: str, ctx: Dict[str, Any]) -> bool:
    m = COND.match(expr or "")
    if not m:
        raise PipelineError(f"can't read the condition {expr!r}")
    left = lookup(ctx, m.group(1))
    op, right = m.group(2), _literal(m.group(3))
    try:
        return {"==": lambda: left == right, "!=": lambda: left != right,
                ">=": lambda: left >= right, "<=": lambda: left <= right,
                ">": lambda: left > right, "<": lambda: left < right,
                "in": lambda: left in right}[op]()
    except TypeError:
        raise PipelineError(f"can't compare {left!r} {op} {right!r}")


def validate(spec: Dict[str, Any], tools: Dict[str, Tool]) -> None:
    steps = spec.get("steps")
    if not spec.get("name") or not isinstance(steps, list) or not steps:
        raise PipelineError("a pipeline needs a name and at least one step")
    ids = [s.get("id") for s in steps]
    if len(set(ids)) != len(ids) or not all(ids):
        raise PipelineError("every step needs its own id")
    approvals_before: set = set()
    for s in steps:
        t = s.get("type")
        if t not in STEP_TYPES:
            raise PipelineError(f"step {s['id']}: type must be one of {', '.join(STEP_TYPES)}")
        if t == "llm" and not s.get("prompt"):
            raise PipelineError(f"step {s['id']}: an llm step needs a prompt")
        if t == "tool":
            tool = tools.get(s.get("tool", ""))
            if tool is None:
                raise PipelineError(f"step {s['id']}: no tool named {s.get('tool')!r}")
            if tool.writes and s.get("requires") not in approvals_before:
                raise PipelineError(f"step {s['id']}: {s['tool']} writes, so it must "
                                    "require an approval step that comes before it")
        if t == "team":
            agents = s.get("agents")
            if not isinstance(agents, list) or len(agents) < 2:
                raise PipelineError(f"step {s['id']}: a team needs at least two agents")
            names = [a.get("name") for a in agents]
            if len(set(names)) != len(names) or not all(names) or not all(a.get("prompt") for a in agents):
                raise PipelineError(f"step {s['id']}: every agent needs its own name and a prompt")
        if t == "approval" and not s.get("summary"):
            raise PipelineError(f"step {s['id']}: an approval step needs a summary")
        if t == "approval":
            approvals_before.add(s["id"])
        if t == "branch":
            if "go" not in s and not s.get("if"):
                raise PipelineError(f"step {s['id']}: a branch needs an `if` (or `go` to jump)")
            targets = (s["go"],) if "go" in s else (s.get("then", "end"), s.get("else", "end"))
            for target in targets:
                if target != "end" and target not in ids:
                    raise PipelineError(f"step {s['id']}: no step {target!r} to go to")


class Runner:
    def __init__(self, settings, brain, tools: Dict[str, Tool]):
        self.s, self.brain, self.tools = settings, brain, tools
        self.runs = Store(agency_root(settings), "runs")

    def start(self, spec: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
        validate(spec, self.tools)
        run = self.runs.add({"pipeline": spec["name"], "spec": spec, "status": RUNNING, "at": 0,
                             "ctx": {"input": inputs}, "llm_calls": 0, "log": [], "error": None,
                             "waiting_on": None, "approved": []})
        return self._go(run["id"])

    def resume(self, run_id: int) -> Dict[str, Any]:
        run = self.runs.get(run_id)
        if run is None:
            raise PipelineError(f"no run #{run_id}")
        if run["status"] != WAITING:
            return run
        c = checks.get(self.s, run["waiting_on"])
        if c is None or c["status"] in (checks.PENDING,):
            return run
        if c["status"] != checks.APPROVED:
            return self._save(run_id, status=DECLINED, waiting_on=None,
                              error=f"check #{c['id']} was {c['status']}")
        step_id = run["spec"]["steps"][run["at"]]["id"]
        run = self._save(run_id, status=RUNNING, waiting_on=None, at=run["at"] + 1,
                         approved=run["approved"] + [step_id],
                         ctx=dict(run["ctx"], **{step_id: {"approved": True, "said": c["owner_said"]}}))
        return self._go(run_id)

    def _save(self, run_id: int, **fields: Any) -> Dict[str, Any]:
        return self.runs.update(run_id, lambda r: dict(r, **fields))

    def _log(self, run: Dict[str, Any], step: str, note: str) -> List[Dict[str, Any]]:
        return run["log"] + [{"at": time.time(), "step": step, "note": note[:300]}]

    def _go(self, run_id: int) -> Dict[str, Any]:
        run = self.runs.get(run_id)
        steps = run["spec"]["steps"]
        index = {s["id"]: i for i, s in enumerate(steps)}
        budget = int(run["spec"].get("max_llm_calls", 8))
        for _ in range(MAX_STEPS_PER_RUN):
            if run["at"] >= len(steps):
                return self._save(run_id, status=DONE, log=self._log(run, "end", "finished"))
            step = steps[run["at"]]
            sid, ctx = step["id"], run["ctx"]
            try:
                if step["type"] == "llm":
                    if run["llm_calls"] >= budget:
                        raise PipelineError(f"the run used its {budget} brain calls")
                    prompt = render(step["prompt"], ctx)
                    msgs = ([{"role": "system", "content": render(step["system"], ctx)}] if step.get("system") else [])
                    msgs.append({"role": "user", "content": prompt})
                    tier = step.get("tier", "fast")
                    if step.get("json"):
                        out: Any = self.brain.chat_json(msgs, tier=tier, purpose=f"{run['pipeline']}:{sid}")
                    else:
                        out = self.brain.chat(msgs, tier=tier, purpose=f"{run['pipeline']}:{sid}")
                    run = self._save(run_id, ctx=dict(ctx, **{sid: out}), at=run["at"] + 1,
                                     llm_calls=run["llm_calls"] + 1, log=self._log(run, sid, "brain answered"))
                elif step["type"] == "team":
                    agents = step["agents"]
                    if run["llm_calls"] + len(agents) > budget:
                        raise PipelineError(f"the run used its {budget} brain calls")
                    answers: Dict[str, Any] = {}
                    for agent in agents:
                        msgs = [{"role": "system", "content": render(agent.get("role", agent["name"]), ctx)},
                                {"role": "user", "content": render(agent["prompt"], ctx)}]
                        tier = agent.get("tier", "fast")
                        purpose = f"{run['pipeline']}:{sid}:{agent['name']}"
                        answers[agent["name"]] = (self.brain.chat_json(msgs, tier=tier, purpose=purpose)
                                                  if agent.get("json") else
                                                  self.brain.chat(msgs, tier=tier, purpose=purpose))
                    run = self._save(run_id, ctx=dict(ctx, **{sid: answers}), at=run["at"] + 1,
                                     llm_calls=run["llm_calls"] + len(agents),
                                     log=self._log(run, sid, f"{len(agents)} agents answered"))
                elif step["type"] == "tool":
                    tool = self.tools[step["tool"]]
                    if tool.writes and step.get("requires") not in run["approved"]:
                        raise PipelineError(f"{step['tool']} writes and {step.get('requires')} isn't approved")
                    args = render(step.get("args", {}), ctx)
                    tries, last = int(step.get("retries", 0)) + 1, None
                    for _attempt in range(tries):
                        try:
                            out = tool.fn(args, ctx)
                            break
                        except Exception as exc:  # a tool's own failure: retry, then stop the run
                            last = exc
                    else:
                        raise PipelineError(f"{step['tool']} failed: {last}")
                    run = self._save(run_id, ctx=dict(ctx, **{sid: out}), at=run["at"] + 1,
                                     log=self._log(run, sid, f"{step['tool']} ran"))
                elif step["type"] == "approval":
                    c = checks.ask(self.s, f"pipeline:{run['pipeline']}", step.get("action", "pipeline.step"),
                                   render(step.get("args", {}), ctx), render(step["summary"], ctx),
                                   risk=step.get("risk", "medium"), ref=f"run:{run_id}:{sid}")
                    return self._save(run_id, status=WAITING, waiting_on=c["id"],
                                      log=self._log(run, sid, f"waiting on check #{c['id']}"))
                elif step["type"] == "branch":
                    if "go" in step:
                        target = step["go"]
                    else:
                        target = step.get("then", "end") if condition(step["if"], ctx) else step.get("else", "end")
                    nxt = len(steps) if target == "end" else index[target]
                    run = self._save(run_id, at=nxt, log=self._log(run, sid, f"went to {target}"))
            except (PipelineError, BrainError) as exc:
                return self._save(run_id, status=FAILED, error=str(exc), log=self._log(run, sid, str(exc)))
        return self._save(run_id, status=FAILED, error="too many steps (a branch loop?)")

    def get(self, run_id: int) -> Optional[Dict[str, Any]]:
        return self.runs.get(run_id)


def http_tool(allowed_hosts, transport=None) -> Tool:
    """POST JSON to an https webhook on an allowed host: an n8n, Zapier or Make
    webhook reaches thousands of apps. It writes, so it needs an approval first."""
    from urllib.parse import urlsplit
    import urllib.request
    hosts = {h.lower() for h in allowed_hosts}

    def fn(args: Dict[str, Any], ctx: Dict[str, Any]) -> Any:
        url = str(args.get("url", ""))
        parts = urlsplit(url)
        if parts.scheme != "https" or (parts.hostname or "").lower() not in hosts:
            raise PipelineError(f"{parts.hostname or url!r} isn't an allowed https webhook host")
        body = args.get("json", {})
        if transport:
            return transport(url, body)
        req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode()
        return parse_json(raw) or {"status": resp.status, "body": raw[:500]}
    return Tool(fn, writes=True)


RESEARCH_TEAM = {
    "name": "research-team",
    "max_llm_calls": 4,
    "steps": [
        {"id": "team", "type": "team", "agents": [
            {"name": "analyst", "role": "You find the facts and numbers.", "prompt": "Job: {input.job}"},
            {"name": "critic", "role": "You look for what could go wrong.", "prompt": "Job: {input.job}"},
            {"name": "writer", "role": "You write it plainly for a busy owner.", "prompt": "Job: {input.job}"}]},
        {"id": "lead", "type": "llm", "tier": "hard",
         "prompt": "Combine these into one short answer. Analyst: {team.analyst} Critic: {team.critic} "
                   "Writer: {team.writer}"},
    ],
}

LEAD_FOLLOWUP = {
    "name": "lead-followup",
    "max_llm_calls": 3,
    "steps": [
        {"id": "score", "type": "llm", "json": True,
         "prompt": "Score this sales lead from 0 to 10 for fit and urgency. Lead: {input.lead}. "
                   "Answer JSON {\"value\": number, \"why\": short text}."},
        {"id": "worth_it", "type": "branch", "if": "score.value >= 6", "then": "draft", "else": "note_cold"},
        {"id": "draft", "type": "llm", "json": True,
         "prompt": "Write a short, friendly WhatsApp follow-up for this lead: {input.lead}. "
                   "Answer JSON {\"text\": the message}."},
        {"id": "ok", "type": "approval", "action": "whatsapp.send", "risk": "low",
         "summary": "Send to {input.lead.name}: {draft.text}",
         "args": {"to": "{input.lead.phone}", "text": "{draft.text}"}},
        {"id": "send", "type": "tool", "tool": "send_message", "requires": "ok",
         "args": {"to": "{input.lead.phone}", "text": "{draft.text}"}},
        {"id": "log_hot", "type": "tool", "tool": "crm_note",
         "args": {"lead": "{input.lead.name}", "note": "followed up, score {score.value}"}},
        {"id": "stop", "type": "branch", "go": "end"},
        {"id": "note_cold", "type": "tool", "tool": "crm_note",
         "args": {"lead": "{input.lead.name}", "note": "cold lead, score {score.value}: {score.why}"}},
    ],
}
EXAMPLES = {"lead-followup": LEAD_FOLLOWUP, "research-team": RESEARCH_TEAM}
