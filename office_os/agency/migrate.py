"""Move automations from Zapier or Make into n8n workflows.

Reads what each tool lets you export:
  Make      a scenario blueprint (Scenario > ... > Export blueprint): {"name", "flow": [modules]}
  Zapier    the zaps export (Settings > Data management > Export Zaps): {"zaps": [...]}, each
            zap a set of `nodes` linked by `parent_id`. A plain {"title", "steps": [...]} also works.

and writes an n8n workflow JSON that n8n can import, switched off, plus a report
that says exactly what moved and what didn't:

  * each step mapped to an n8n node: `full` when every setting carried over,
    `partial` when the node is right but a person must pick fields or a login,
    `manual` when n8n has no match (a No-op placeholder holding the original)
  * Make `{{1.email}}` and Zapier `{{123__email}}` references become n8n
    expressions pointing at the right node; ones using functions are listed
  * filters become IF nodes; Make routers and Zapier paths become branches
  * AI steps (OpenAI, ChatGPT and friends) are moved onto the NVIDIA NIM brain
    over HTTP, so the business stops paying for a second model
  * the logins to recreate in n8n are listed; none are carried, none are guessed

The brain can suggest an n8n node for a step it doesn't know (`suggest`), but
only ever as a note: the node type comes from the fixed table below.

Importing into n8n is a human check (`ask_import`); `n8n.carry_out` does it
once approved. Nothing here calls Zapier or Make.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from . import checks
from .brain import BrainError

NIM_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NIM_FAST = "nvidia/llama-3.3-nemotron-super-49b-v1.5"

# app key -> (n8n node type, typeVersion, plain name, needs a login)
NODES: Dict[str, Tuple[str, float, str, bool]] = {
    "webhook": ("n8n-nodes-base.webhook", 2, "Webhook", False),
    "schedule": ("n8n-nodes-base.scheduleTrigger", 1.2, "Schedule", False),
    "http": ("n8n-nodes-base.httpRequest", 4.2, "HTTP Request", False),
    "set": ("n8n-nodes-base.set", 3.4, "Set fields", False),
    "filter": ("n8n-nodes-base.if", 2.2, "Filter", False),
    "iterator": ("n8n-nodes-base.splitOut", 1, "Split out", False),
    "aggregator": ("n8n-nodes-base.aggregate", 1, "Aggregate", False),
    "json": ("n8n-nodes-base.set", 3.4, "Parse JSON", False),
    "googlesheets": ("n8n-nodes-base.googleSheets", 4.5, "Google Sheets", True),
    "googlesheets_trigger": ("n8n-nodes-base.googleSheetsTrigger", 1, "Google Sheets Trigger", True),
    "gmail": ("n8n-nodes-base.gmail", 2.1, "Gmail", True),
    "gmail_trigger": ("n8n-nodes-base.gmailTrigger", 1.2, "Gmail Trigger", True),
    "email": ("n8n-nodes-base.emailSend", 2.1, "Send Email", True),
    "slack": ("n8n-nodes-base.slack", 2.2, "Slack", True),
    "telegram": ("n8n-nodes-base.telegram", 1.2, "Telegram", True),
    "shopify": ("n8n-nodes-base.shopify", 1, "Shopify", True),
    "shopify_trigger": ("n8n-nodes-base.shopifyTrigger", 1, "Shopify Trigger", True),
    "airtable": ("n8n-nodes-base.airtable", 2.1, "Airtable", True),
    "hubspot": ("n8n-nodes-base.hubspot", 2, "HubSpot", True),
    "notion": ("n8n-nodes-base.notion", 2.2, "Notion", True),
    "trello": ("n8n-nodes-base.trello", 1, "Trello", True),
    "googledrive": ("n8n-nodes-base.googleDrive", 3, "Google Drive", True),
    "googlecalendar": ("n8n-nodes-base.googleCalendar", 1.3, "Google Calendar", True),
    "whatsapp": ("n8n-nodes-base.whatsApp", 1, "WhatsApp", True),
    "delay": ("n8n-nodes-base.wait", 1.1, "Wait", False),
    "code": ("n8n-nodes-base.code", 2, "Code", False),
    "ai": ("n8n-nodes-base.httpRequest", 4.2, "NIM brain", True),
}
NOOP = ("n8n-nodes-base.noOp", 1)
AI_APPS = ("openai", "chatgpt", "gpt", "anthropic", "claude", "gemini", "googleai", "aibyzapier", "mistral")

# Make module ids ("app:action") and Zapier selected_api names, normalized to keys above.
ALIASES = {
    "gateway": "webhook", "webhooks": "webhook", "webhookapi": "webhook", "webhooksapi": "webhook",
    "catchhook": "webhook", "util": "set", "builtin": "set", "formatter": "set", "formatterapi": "set",
    "scheduleapi": "schedule", "scheduler": "schedule", "filterapi": "filter",
    "googlesheetsapi": "googlesheets", "google-sheets": "googlesheets", "googlesheetsv2api": "googlesheets",
    "google-email": "gmail", "gmailapi": "gmail", "gmailv2api": "gmail", "slackapi": "slack",
    "telegramapi": "telegram", "shopifyapi": "shopify", "airtableapi": "airtable", "hubspotapi": "hubspot",
    "notionapi": "notion", "trelloapi": "trello", "google-drive": "googledrive",
    "googledriveapi": "googledrive", "google-calendar": "googlecalendar", "googlecalendarapi": "googlecalendar",
    "whatsapp-business-cloud": "whatsapp", "delayapi": "delay", "codeapi": "code", "javascript": "code",
    "emailapi": "email", "smtp": "email", "http": "http", "httpapi": "http", "json": "json",
}


class MigrateError(ValueError):
    pass


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9\-]", "", str(text or "").lower())


def app_key(app: str, action: str = "", trigger: bool = False) -> Optional[str]:
    raw = _norm(app)
    if any(a in raw for a in AI_APPS):
        return "ai"
    key = ALIASES.get(raw) or ALIASES.get(re.sub(r"v\d+api$", "api", raw))
    if key is None:
        stripped = re.sub(r"(v\d+)?api$", "", raw).replace("-", "")
        key = stripped if stripped in NODES else None
    a = _norm(action)
    if raw in ("builtin", "util"):
        if "feeder" in a or "iterator" in a:
            return "iterator"
        if "aggregator" in a:
            return "aggregator"
        if "sleep" in a:
            return "delay"
    if raw == "json" and "create" in a:
        return "set"
    if raw == "http" or (raw.startswith("http") and key is None):
        return "http"
    if key == "webhook" and not trigger:
        return "http"  # a webhook step after the trigger sends a request out
    if key and trigger and f"{key}_trigger" in NODES:
        return f"{key}_trigger"
    if key and (a.startswith("watch") or a.startswith("new") or "trigger" in a) and f"{key}_trigger" in NODES:
        return f"{key}_trigger"
    return key


class _Builder:
    def __init__(self, name: str):
        self.name = name
        self.nodes: List[Dict[str, Any]] = []
        self.connections: Dict[str, Dict[str, List[List[Dict[str, Any]]]]] = {}
        self.names: Dict[str, str] = {}  # source step id -> node name
        self.report: Dict[str, Any] = {"steps": 0, "full": 0, "partial": 0, "manual": [],
                                       "credentials": [], "expressions_to_check": [], "ai_steps_moved": 0}

    def _unique(self, base: str) -> str:
        taken = {n["name"] for n in self.nodes}
        name, i = base, 1
        while name in taken:
            name, i = f"{base} {i}", i + 1
        return name

    def add(self, step_id: str, ntype: str, version: float, base: str, params: Dict[str, Any],
            notes: str = "") -> str:
        name = self._unique(base)
        node = {"id": str(uuid.uuid4()), "name": name, "type": ntype, "typeVersion": version,
                "position": [240 * (len(self.nodes) + 1), 300], "parameters": params}
        if notes:
            node["notes"], node["notesInFlow"] = notes[:2000], True
        self.nodes.append(node)
        if step_id:
            self.names[str(step_id)] = name
        return name

    def link(self, src: str, dst: str, output: int = 0) -> None:
        outs = self.connections.setdefault(src, {"main": []})["main"]
        while len(outs) <= output:
            outs.append([])
        outs[output].append({"node": dst, "type": "main", "index": 0})

    def workflow(self) -> Dict[str, Any]:
        return {"name": self.name, "nodes": self.nodes, "connections": self.connections,
                "settings": {"executionOrder": "v1"}, "active": False}


# --- references: Make {{1.email}} and Zapier {{123__email}} ---
MAKE_REF = re.compile(r"\{\{\s*(\d+)\.([\w.\[\]]+)\s*\}\}")
ZAP_REF = re.compile(r"\{\{\s*(\d+)__([\w]+)\s*\}\}")
ANY_REF = re.compile(r"\{\{(.+?)\}\}")


def convert_refs(value: Any, b: _Builder, style: str) -> Any:
    if isinstance(value, dict):
        return {k: convert_refs(v, b, style) for k, v in value.items()}
    if isinstance(value, list):
        return [convert_refs(v, b, style) for v in value]
    if not isinstance(value, str) or "{{" not in value:
        return value
    pattern = MAKE_REF if style == "make" else ZAP_REF

    def sub(m: "re.Match[str]") -> str:
        node = b.names.get(m.group(1))
        if node is None:
            b.report["expressions_to_check"].append(m.group(0))
            return m.group(0)
        path = m.group(2).replace("[]", "") if style == "make" else m.group(2).replace("__", ".")
        path = ".".join(p for p in path.split(".") if p)
        return "{{ $('%s').item.json.%s }}" % (node.replace("'", "\\'"), path)

    out = pattern.sub(sub, value)
    for m in ANY_REF.finditer(out):
        if not m.group(1).strip().startswith("$"):
            b.report["expressions_to_check"].append(m.group(0))
    return "=" + out if "{{ $" in out else out


def _notes(original: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> str:
    what = original.get("module") or "{} {}".format(original.get("selected_api") or original.get("app") or "",
                                                     original.get("action") or "").strip()
    text = f"Moved by Office from {what}."
    if settings:
        text += " Settings to fill in here: " + json.dumps(settings, sort_keys=True, default=str)
    return text[:1800]


def _ai_params(prompt: str) -> Dict[str, Any]:
    body = {"model": NIM_FAST, "max_tokens": 600,
            "messages": [{"role": "user", "content": prompt or "{{ $json.text }}"}]}
    return {"method": "POST", "url": NIM_URL, "authentication": "genericCredentialType",
            "genericAuthType": "httpHeaderAuth", "sendBody": True, "specifyBody": "json",
            "jsonBody": "=" + json.dumps(body), "options": {}}


def _if_params(conditions: List[Tuple[str, str, Any]]) -> Dict[str, Any]:
    ops = {"equal": ("string", "equals"), "notequal": ("string", "notEquals"),
           "contain": ("string", "contains"), "notcontain": ("string", "notContains"),
           "greater": ("number", "gt"), "less": ("number", "lt"), "greaterorequal": ("number", "gte"),
           "lessorequal": ("number", "lte"), "exist": ("string", "exists"), "notexist": ("string", "notExists"),
           "startwith": ("string", "startsWith"), "endwith": ("string", "endsWith")}
    rows = []
    for left, op, right in conditions:
        kind, operation = ops.get(op, ("string", "equals"))
        row = {"id": str(uuid.uuid4()), "leftValue": left, "rightValue": right,
               "operator": {"type": kind, "operation": operation}}
        if operation in ("exists", "notExists"):
            row["operator"]["singleValue"] = True
        rows.append(row)
    return {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"},
                           "conditions": rows, "combinator": "and"}, "options": {}}


def _op_word(op: str) -> str:
    """Make 'text:equal', 'number:greater'; Zapier 'text_exactly_matches', 'number_greater_than'."""
    o = _norm(op).replace("-", "")
    for word, key in (("notcontain", "notcontain"), ("notequal", "notequal"), ("doesnotexist", "notexist"),
                      ("notexist", "notexist"), ("exactlymatch", "equal"), ("equal", "equal"),
                      ("contain", "contain"), ("greaterorequal", "greaterorequal"),
                      ("lessorequal", "lessorequal"), ("greater", "greater"), ("less", "less"),
                      ("exist", "exist"), ("startswith", "startwith"), ("startwith", "startwith"),
                      ("endswith", "endwith"), ("endwith", "endwith")):
        if word in o:
            return key
    return ""


def _add_step(b: _Builder, step_id: str, app: str, action: str, settings: Dict[str, Any], style: str,
              trigger: bool, original: Dict[str, Any], label: str = "") -> str:
    b.report["steps"] += 1
    key = app_key(app, action, trigger)
    settings = convert_refs(settings or {}, b, style)
    if key is None:
        b.report["manual"].append({"step": str(step_id), "app": app, "action": action})
        return b.add(step_id, NOOP[0], NOOP[1], label or f"Needs a person: {app}", {}, _notes(original, settings))
    ntype, version, base, login = NODES[key]
    params: Dict[str, Any] = {}
    full = False
    if key == "ai":
        prompt = next((str(v) for k, v in settings.items()
                       if isinstance(v, str) and k.lower() in ("prompt", "text", "message", "content", "user_message")), "")
        params, full = _ai_params(prompt[1:] if prompt.startswith("=") else prompt), True
        b.report["ai_steps_moved"] += 1
        _cred(b, "NVIDIA NIM (header auth: Authorization = Bearer <your NVIDIA key>)")
        login = False
    elif key == "webhook":
        params, full = {"path": _norm(b.name)[:40] or "office", "httpMethod": "POST", "options": {}}, True
    elif key == "http":
        params = {"method": str(settings.get("method", "GET")).upper(), "url": settings.get("url", ""),
                  "options": {}}
        full = bool(params["url"])
    elif key in ("set", "json"):
        pairs = [(k, v) for k, v in settings.items() if isinstance(v, (str, int, float, bool))]
        params = {"assignments": {"assignments": [
            {"id": str(uuid.uuid4()), "name": k, "value": v, "type": "string"} for k, v in pairs]},
            "options": {}}
        full = bool(pairs)
    elif key == "schedule":
        minutes = settings.get("interval") or settings.get("minutes")
        params = {"rule": {"interval": [{"field": "minutes", "minutesInterval": int(minutes)}]}} if str(
            minutes or "").isdigit() else {"rule": {"interval": [{"field": "hours"}]}}
        full = bool(minutes)
    elif key == "delay":
        secs = settings.get("duration") or settings.get("delay_for")
        params, full = ({"amount": int(secs), "unit": "seconds"}, True) if str(secs or "").isdigit() else ({}, False)
    if login:
        _cred(b, base)
    b.report["full" if full else "partial"] += 1
    return b.add(step_id, ntype, version, label or base, params, "" if full else _notes(original, settings))


def _cred(b: _Builder, name: str) -> None:
    if name not in b.report["credentials"]:
        b.report["credentials"].append(name)


# --- Make ---
def _make_filter(b: _Builder, flt: Dict[str, Any]) -> Optional[str]:
    groups = flt.get("conditions") or []
    rows: List[Tuple[str, str, Any]] = []
    ok = len(groups) == 1  # Make ORs groups; one AND group maps cleanly
    for cond in (groups[0] if groups else []):
        op = _op_word(cond.get("o", ""))
        if not op:
            ok = False
        rows.append((convert_refs(cond.get("a", ""), b, "make"), op or "equal",
                     convert_refs(cond.get("b", ""), b, "make")))
    if not rows:
        return None
    name = b.add("", NODES["filter"][0], NODES["filter"][1], flt.get("name") or "Filter", _if_params(rows),
                 "" if ok else _notes(flt))
    b.report["steps"] += 1
    b.report["full" if ok else "partial"] += 1
    return name


def _make_flow(b: _Builder, flow: List[Dict[str, Any]], prev: Optional[str], first: bool) -> Optional[str]:
    for i, m in enumerate(flow):
        mod = str(m.get("module", ""))
        app, _, action = mod.partition(":")
        if m.get("filter") and prev is not None:
            f = _make_filter(b, m["filter"])
            if f:
                b.link(prev, f)
                prev = f
        if mod == "builtin:BasicRouter":
            for route in m.get("routes") or []:
                _make_flow(b, route.get("flow") or [], prev, False)
            return None
        settings = dict(m.get("parameters") or {})
        settings.update(m.get("mapper") or {})
        label = (m.get("metadata") or {}).get("designer", {}).get("name", "") if isinstance(m.get("metadata"), dict) else ""
        node = _add_step(b, str(m.get("id", "")), app, action, settings, "make", first and i == 0 and prev is None,
                         m, label)
        if prev is not None:
            b.link(prev, node)
        prev = node
    return prev


def from_make(blueprint: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    flow = blueprint.get("flow")
    if not isinstance(flow, list) or not flow:
        raise MigrateError("this Make blueprint has no modules (no 'flow')")
    b = _Builder(str(blueprint.get("name") or "From Make"))
    _make_flow(b, flow, None, True)
    return b.workflow(), _finish(b, "make")


# --- Zapier ---
def _zap_order(nodes: Dict[str, Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    children: Dict[Optional[str], List[str]] = {}
    for nid, n in nodes.items():
        parent = n.get("parent_id")
        children.setdefault(str(parent) if parent is not None else None, []).append(str(nid))
    out: List[Tuple[str, Dict[str, Any]]] = []
    stack = sorted(children.get(None, []), key=lambda x: int(x) if x.isdigit() else 0)
    seen = set()
    while stack:
        nid = stack.pop(0)
        if nid in seen:
            continue
        seen.add(nid)
        out.append((nid, nodes[nid]))
        stack = sorted(children.get(nid, []), key=lambda x: int(x) if x.isdigit() else 0) + stack
    return out


def _zap(b: _Builder, zap: Dict[str, Any]) -> None:
    nodes = zap.get("nodes")
    if isinstance(nodes, dict):
        ordered = _zap_order({str(k): v for k, v in nodes.items()})
    else:
        ordered = [(str(s.get("id", i + 1)), s) for i, s in enumerate(zap.get("steps") or nodes or [])]
    if not ordered:
        raise MigrateError(f"zap {zap.get('title', '')!r} has no steps")
    by_id = {nid: n for nid, n in ordered}
    for nid, n in ordered:
        app = n.get("selected_api") or n.get("app") or ""
        action = n.get("action") or ""
        params = n.get("params") or n.get("settings") or {}
        parent = n.get("parent_id")
        prev = b.names.get(str(parent)) if parent is not None else (b.nodes[-1]["name"] if b.nodes and not isinstance(zap.get("nodes"), dict) else None)
        trigger = n.get("type_of") == "read" and parent is None or (prev is None and not b.nodes)
        if _norm(app) in ("filterapi", "filter") or "filter" in _norm(action):
            rows = []
            ok = True
            for group in params.get("filter_criteria") or params.get("conditions") or []:
                for c in group if isinstance(group, list) else [group]:
                    op = _op_word(c.get("action") or c.get("match") or "")
                    ok = ok and bool(op)
                    rows.append((convert_refs(c.get("key", ""), b, "zapier"), op or "equal",
                                 convert_refs(c.get("value", ""), b, "zapier")))
            name = b.add(nid, NODES["filter"][0], NODES["filter"][1], n.get("title") or "Filter",
                         _if_params(rows), "" if ok and rows else _notes(n))
            b.report["steps"] += 1
            b.report["full" if ok and rows else "partial"] += 1
        else:
            name = _add_step(b, nid, app, action, params, "zapier", bool(trigger), n, n.get("title") or "")
        if prev is not None:
            b.link(prev, name)
        del by_id[nid]


def from_zapier(export: Dict[str, Any]) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    zaps = export.get("zaps") if isinstance(export.get("zaps"), list) else [export]
    out = []
    for zap in zaps:
        b = _Builder(str(zap.get("title") or zap.get("name") or "From Zapier"))
        _zap(b, zap)
        out.append((b.workflow(), _finish(b, "zapier")))
    return out


def _finish(b: _Builder, source: str) -> Dict[str, Any]:
    r = dict(b.report, source=source, name=b.name, nodes=len(b.nodes))
    r["expressions_to_check"] = sorted(set(r["expressions_to_check"]))
    done = r["full"] + r["partial"]
    r["moved"] = f"{done} of {r['steps']} steps moved, {r['full']} fully"
    return r


def detect(data: Dict[str, Any]) -> str:
    if isinstance(data.get("flow"), list):
        return "make"
    if isinstance(data.get("zaps"), list) or "nodes" in data and isinstance(data["nodes"], dict) or "steps" in data:
        return "zapier"
    if isinstance(data.get("nodes"), list) and "connections" in data:
        return "n8n"
    raise MigrateError("this doesn't look like a Make blueprint or a Zapier export")


def convert(data: Dict[str, Any]) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    kind = detect(data)
    if kind == "make":
        return [from_make(data)]
    if kind == "zapier":
        return from_zapier(data)
    raise MigrateError("this is already an n8n workflow")


def suggest(brain, workflow: Dict[str, Any], report: Dict[str, Any], max_calls: int = 3) -> Dict[str, Any]:
    """Ask the brain which n8n node fits each step that needs a person. Notes only."""
    tips = []
    for m in report.get("manual", [])[:max_calls]:
        msgs = [{"role": "system", "content":
                 "You know n8n well. For a Zapier or Make step that has no direct n8n node, reply only "
                 "with JSON {\"node\": <n8n node name or HTTP Request>, \"how\": <one plain sentence>}."},
                {"role": "user", "content": json.dumps({"app": m["app"], "action": m["action"]})}]
        try:
            out = brain.chat_json(msgs, tier="hard", purpose=f"migrate: {m['app']}", max_tokens=200)
        except BrainError as exc:
            tips.append({"step": m["step"], "error": str(exc)})
            continue
        tip = {"step": m["step"], "node": str(out.get("node", ""))[:80], "how": str(out.get("how", ""))[:300]}
        tips.append(tip)
        for n in workflow["nodes"]:
            if n["type"] == NOOP[0] and m["app"] in n["name"]:
                n["notes"] = (f"Suggested: {tip['node']}. {tip['how']}\n\n" + n.get("notes", ""))[:2000]
    report["suggestions"] = tips
    return report


def ask_import(settings, workflow: Dict[str, Any], report: Dict[str, Any]) -> Dict[str, Any]:
    summary = (f"Import {workflow['name']!r} into n8n, switched off ({report['moved']}"
               + (f"; {len(report['manual'])} need a person" if report["manual"] else "")
               + (f"; logins to add: {', '.join(report['credentials'])}" if report["credentials"] else "") + ")")
    return checks.ask(settings, "n8n", "n8n_import", {"workflow": workflow}, summary, risk="low",
                      ref=f"n8n:import:{report['source']}:{workflow['name']}")
