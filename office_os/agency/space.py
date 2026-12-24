"""The approval dashboard as plain functions, so any front end can show it.

The Hugging Face Space (deploy/hf-space/app.py) puts a Gradio page over
these; tests call them directly. Same rules as the web dashboard: deciding
needs the person's own words, and every decision goes in the audit log.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import audit, config
from . import checks, comparison, releases
from .brain import Brain

CHECK_COLUMNS = ["#", "What", "From", "Risk", "Status", "Their words"]
RELEASE_COLUMNS = ["#", "Piece", "Commit", "Status", "Tests", "Compared with the agencies"]


def settings_for_space(env: Optional[Dict[str, str]] = None):
    """State on the Space's persistent disk (/data) if it has one, else next to the app."""
    env = dict(os.environ if env is None else env)
    if "OFFICE_OS_STATE" not in env:
        env["OFFICE_OS_STATE"] = "/data/office-os" if Path("/data").is_dir() else str(Path.cwd() / "state")
    return config.load(env)


def check_rows(settings, show_all: bool = False) -> List[List[Any]]:
    items = checks.listing(settings)
    if not show_all:
        items = [c for c in items if c["status"] == checks.PENDING]
    return [[c["id"], c["summary"], c["source"], c["risk"], c["status"], c.get("owner_said") or ""]
            for c in reversed(items)]


def release_rows(settings) -> List[List[Any]]:
    rows = []
    for r in reversed(releases.listing(settings)):
        t = r.get("tests") or {}
        comp = r.get("comparison") or {}
        rows.append([r["id"], r["piece"], str(r["commit"])[:8], r["status"],
                     f"{t.get('passed', 0)} passed, {t.get('failed', 0)} failed" if t else "not run",
                     comp.get("verdict", "no comparison yet")])
    return rows


def gaps_text(piece: str) -> str:
    comp = comparison.score(piece, comparison.evidence_tests(piece))
    lines = [f"{piece}: {comp['verdict']}"]
    lines += [f"  missing: {g['what']} ({g['who']})" for g in comp["gaps"]]
    lines += [f"  ours adds: {e['what']}" for e in comp["extras"]]
    return "\n".join(lines)


def _audit(settings, who: str, tool: str, args: Dict[str, Any], ok: bool, err: str = "") -> None:
    audit.record(settings, who, "hf-space", tool, args, ok, err or None)


def decide_check(settings, n: Any, approve: bool, said: str, who: str) -> str:
    tool = "agency_checks_" + ("approve" if approve else "decline")
    try:
        c = checks.decide(settings, int(n), approve, said, who)
    except (checks.CheckError, ValueError, TypeError) as exc:
        _audit(settings, who, tool, {"id": n}, False, str(exc))
        return f"Not done: {exc}"
    _audit(settings, who, tool, {"id": n, "owner_said": c["owner_said"]}, True)
    return f"Check #{c['id']} is {c['status']}."


def decide_release(settings, n: Any, approve: bool, said: str, who: str, override: bool = False) -> str:
    tool = "agency_releases_" + ("approve" if approve else "decline")
    try:
        r = releases.decide(settings, int(n), approve, said, who, override=override)
    except (releases.ReleaseError, ValueError, TypeError) as exc:
        _audit(settings, who, tool, {"id": n}, False, str(exc))
        return f"Not done: {exc}"
    _audit(settings, who, tool, {"id": n, "override": override}, True)
    return f"Release #{r['id']} is {r['status']}."


def brain_text(settings) -> str:
    u = Brain(settings).usage_today()
    return f"{u['calls']} of {u['cap']} NIM calls today, {u['tokens']} tokens"


# --- the other tabs: WhatsApp, accounting, pipelines, browser ---
def whatsapp_summary(settings) -> Dict[str, Any]:
    from .store import Store, agency_root
    people = Store(agency_root(settings), "wa_people").all()
    wa = [c for c in checks.listing(settings) if c["source"] == "whatsapp"]
    return {"customers": len(people), "opted_out": sum(1 for p in people if p.get("opted_out")),
            "waiting": sum(1 for c in wa if c["status"] == checks.PENDING),
            "sent": sum(1 for c in wa if c["status"] == checks.DONE),
            "failed": sum(1 for c in wa if c["status"] == checks.FAILED)}


def reconcile_files(settings, bank_path: str, books_path: str, ask: bool = False) -> Dict[str, Any]:
    from . import accounting
    bank = accounting.read_lines(Path(bank_path).read_text(), "bank")
    books = accounting.read_lines(Path(books_path).read_text(), "books")
    out = accounting.reconcile(bank, books)
    if ask:
        out["checks"] = [c["id"] for c in accounting.ask_to_post(settings, out)]
    return out


def gst_file(path: str) -> Dict[str, Any]:
    import csv
    from . import accounting
    with open(path, newline="") as fh:
        return accounting.check_invoices(csv.DictReader(fh))


def run_rows(settings) -> List[List[Any]]:
    from .store import Store, agency_root
    runs = Store(agency_root(settings), "runs").all()
    return [[r["id"], r["pipeline"], r["status"], r.get("llm_calls", 0),
             r.get("error") or (f"waiting on check #{r['waiting_on']}" if r.get("waiting_on") else "")]
            for r in reversed(runs)]


def browser_rows(settings, limit: int = 50) -> List[List[Any]]:
    """The browser tool's action log, if it writes one (one JSON object per line)."""
    import json
    path = Path(os.environ.get("OFFICE_BROWSER_LOG", "") or Path(settings.state) / "browser" / "actions.jsonl")
    try:
        lines = path.read_text().splitlines()[-limit:]
    except OSError:
        return []
    rows = []
    for line in reversed(lines):
        try:
            a = json.loads(line)
        except ValueError:
            continue
        rows.append([a.get("ts", ""), a.get("action", ""), a.get("target", ""), a.get("status", "")])
    return rows


def editor_dir() -> str:
    return str(Path(__file__).resolve().parent / "editor")


def check_pipeline(text: str) -> str:
    import json as _json
    from .pipelines import PipelineError, Tool, validate
    try:
        spec = _json.loads(text or "")
    except ValueError as exc:
        return f"That isn't JSON: {exc}"
    if not isinstance(spec, dict):
        return "Not ready: a pipeline is a JSON object with a name and steps"
    steps = [s for s in spec.get("steps", []) if isinstance(s, dict)]
    names = {s.get("tool") for s in steps if s.get("type") == "tool"}
    try:
        validate(spec, {n: Tool(lambda a, c: None) for n in names if n})
    except PipelineError as exc:
        return f"Not ready: {exc}"
    free = sorted({s["tool"] for s in steps if s.get("type") == "tool" and not s.get("requires")})
    note = (f" These tools run without asking, so they must only read or log: {', '.join(free)}."
            if free else " Every tool waits for a yes.")
    return f"Ready: {len(steps)} steps.{note}"


def test_brain(settings, env: Optional[Dict[str, str]] = None, transport=None) -> str:
    """One short Nemotron call, counted against today's cap. Never shows the key."""
    from .brain import BrainError
    b = Brain(settings, env=env, transport=transport)
    if not b.key:
        return "No NVIDIA_API_KEY in this Space's secrets yet."
    try:
        out = b.chat([{"role": "user", "content": "Reply with the single word: ok"}], tier="fast",
                     purpose="dashboard test", max_tokens=5, temperature=0)
    except BrainError as exc:
        return f"The brain didn't answer: {exc}"
    u = b.usage_today()
    return (f"The brain works. {b.models['fast']} answered \"{out.strip()[:40]}\". "
            f"{u['calls']} of {u['cap']} calls used today.")


def aging_file(settings, path: str, ask: bool = False) -> Dict[str, Any]:
    import csv
    from datetime import date
    from . import books
    with open(path, newline="") as fh:
        report = books.aging(csv.DictReader(fh), date.today())
    if ask:
        report["checks"] = [c["id"] for c in books.ask_reminders(settings, report)]
    return report


def reports_file(path: str) -> Dict[str, Any]:
    import csv
    from . import books
    with open(path, newline="") as fh:
        return books.reports(csv.DictReader(fh))

# --- n8n upkeep and moving from Zapier or Make ---
def n8n_summary(settings) -> Dict[str, Any]:
    """The last n8n check, the backups on disk, and what waits on a yes."""
    from . import n8n
    rep = n8n.latest_report(settings) or {}
    waiting = [c for c in checks.listing(settings, checks.PENDING) if c["source"] == n8n.SOURCE]
    return {"last_check": rep.get("at"), "up": (rep.get("health") or {}).get("ok"),
            "workflows": rep.get("workflows"), "active": rep.get("active"),
            "failing": [{"workflow": f["workflow"], "failed_runs": f["count"], "last_error": f["last_error"],
                         "cause": f.get("cause", ""), "fix": f.get("fix", "")} for f in rep.get("failures", [])],
            "stopped_succeeding": [s["workflow"] for s in rep.get("stale", [])],
            "notes": rep.get("notes", []), "backups": n8n.backups(settings)[-5:],
            "waiting_on_you": [c["summary"] for c in waiting]}


def n8n_check_now(settings) -> Dict[str, Any]:
    from . import n8n
    try:
        client = n8n.client_from_env()
    except n8n.N8nError as exc:
        return {"error": f"{exc}: add N8N_URL and N8N_API_KEY to the Space's secrets"}
    try:
        brain = Brain(settings) if os.environ.get("NVIDIA_API_KEY") else None
        n8n.check(settings, client, brain)
        n8n.backup(settings, client)
    except n8n.N8nError as exc:
        return {"error": str(exc)}
    return n8n_summary(settings)


def migrate_file(settings, path: str, ask: bool = False) -> Dict[str, Any]:
    """Convert a Make blueprint or Zapier export; optionally put each import on the Approvals tab."""
    import json
    from . import migrate
    try:
        data = json.loads(Path(path).read_text())
        if not isinstance(data, dict):
            raise migrate.MigrateError("expected a JSON object")
        out = []
        for wf, rep in migrate.convert(data):
            item = {"report": rep, "workflow": wf}
            if ask:
                item["check"] = migrate.ask_import(settings, wf, rep)["id"]
            out.append(item)
        return {"workflows": out}
    except (ValueError, OSError) as exc:
        return {"error": str(exc)}


# --- sales and leads, and the D2C store pack ---
LEAD_COLUMNS = ["#", "Name", "Band", "Score", "Stage", "From", "Why"]


def lead_rows(settings) -> List[List[Any]]:
    from . import sales
    return [[l["id"], l.get("name") or "", l.get("band", ""), l.get("score", ""), l.get("stage", ""),
             ", ".join(l.get("sources", [])), "; ".join(l.get("why", []))[:120]]
            for l in reversed(sales.leads(settings))]


def sales_text(settings) -> Dict[str, Any]:
    from . import sales
    return sales.summary(settings)


def sales_due(settings) -> str:
    from . import sales
    asked = sales.due(settings)
    return f"{len(asked)} follow-up(s) or nudge(s) now wait on the Approvals tab."


def listings_files(settings, master_path: str, market_path: str, market: str, ask: bool = False) -> Dict[str, Any]:
    from . import d2c
    diff = d2c.compare_listings(d2c.read_rows(Path(master_path).read_text()),
                                d2c.read_rows(Path(market_path).read_text()), market)
    if ask:
        diff["checks"] = [c["id"] for c in d2c.ask_listing_fixes(settings, diff)]
    return diff


def stock_files(inventory_path: str, sales_path: str) -> List[Dict[str, Any]]:
    from . import d2c
    return d2c.stock_cover(d2c.read_rows(Path(inventory_path).read_text()),
                           d2c.read_rows(Path(sales_path).read_text()))
