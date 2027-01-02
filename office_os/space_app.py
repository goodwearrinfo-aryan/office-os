"""The Office app on the Hugging Face Space: one page at /app/, next to Dost's chat.

It joins the pieces Office's workers built (app_work, app_tree, app_words, app_live, app_approvals, app_guard,
app_results, app_shell, app_install, app_icon and the files in webapp/) to Office's own records.

  /app/                       the page; /app sends you there, so every address on it is relative
  /app/<file>                 its styles, scripts, icons, manifest and service worker
  /app/api/app/...            what the screens read and press

Who may use it: the same rule as Dost's chat (space_dost.principal_for). While the Space is
private, Hugging Face lets only its owner in; if it's public, or that can't be checked, every
answer needs a bearer token, and a token can read but never say yes.

A yes here records the decision. It sends, pays, merges and deploys nothing by itself.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import app_desk, app_words, auth, dost, dost_chat, dost_docs, dost_routines, dost_trust, space_dost
from .config import Settings

WEB = Path(__file__).with_name("webapp")
NAMES = ("chat", "map", "control", "team", "work", "terminals", "code", "approvals", "results", "schedules", "tools", "settings")
STYLES = ("layout.css", "look.css", "fleet.css", "code.css")
SCRIPTS = ("client.js", "dom.js", "fleet.js") + tuple(f"screen_{n}.js" for n in NAMES) + ("main.js",)
KINDS = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}
HANDOFF = ("books and gst", "messages to customers", "building and testing")
MAX_BODY = 64 * 1024
MAX_CODE = 600 * 1024  # a whole source file, saved on the Code page
SEEN = 1800  # a worker with no line in the log for this long reads "Not seen lately"
BOOT = time.time()  # when this process started: a job that began earlier lost its terminal in a restart
WATCH_ONLY = "You can watch each worker here. Typing in a terminal isn't open yet."
JSON = "application/json"
Answer = Tuple[int, str, bytes, Dict[str, str]]


class Refused(Exception):
    """A plain sentence for the person, with the HTTP status."""

    def __init__(self, status: int, words: str):
        super().__init__(words)
        self.status = status


# --- what the screens show ------------------------------------------------------------------

def _clock(ts: float) -> str:
    day = time.time() - float(ts or 0)
    t = dost_routines._local(float(ts or 0), dost_routines.owner_tz(None))
    return t.strftime("%I:%M %p").lstrip("0") if day < 86400 else t.strftime("%d %b").lstrip("0")


def frozen(settings: Settings) -> bool:
    """Is Office frozen? One switch for the whole of Office, kept by agency/autonomy.py."""
    from .agency import space
    return bool(space.autonomy_status(settings)["frozen"])


def freeze(settings: Settings, on: bool, who: str) -> None:
    """Freeze or unfreeze. A worker finishes the call it's on; nothing is lost."""
    from .agency import space
    if on:
        space.freeze(settings, "pressed Freeze in the Office app", by=who)
    else:
        space.unfreeze(settings, by=who)


def _jobs(settings: Settings) -> List[Dict[str, Any]]:
    from .agency import orchestra
    return orchestra.jobs(settings, limit=2000)


def _workers(settings: Settings, jobs: List[Dict[str, Any]]) -> List[str]:
    """The workers of the last round, plus anyone who has a job now."""
    from .agency import crew
    names = list(crew._ROSTER)
    names += [j["worker"] for j in jobs if j.get("status") == "running" and j.get("worker") and j["worker"] not in names]
    return list(dict.fromkeys(names))


def work(settings: Settings, now: Optional[float] = None) -> Dict[str, Any]:
    from . import app_work
    from .agency import orchestra
    jobs = _jobs(settings)
    out = app_work.snapshot(jobs, orchestra.activity(settings, 400), _workers(settings, jobs),
                            time.time() if now is None else now, frozen=frozen(settings))
    for row in (r for group in out["jobs"].values() for r in group):
        row["title"] = app_words.title(row.get("title"))
        if row.get("why"):
            row["why"] = app_words.why(row["why"])
    return out


def _plain(note: Any) -> str:
    """A log line as it is, unless it's a model's own error, which gets plain words."""
    text = str(note or "")
    return app_words.why(text) if "s limit)" in text or re.search(r"answered \d", text) else text


def control(settings: Settings, now: Optional[float] = None) -> Dict[str, Any]:
    """Mission control: every agent from Office's own records, the handovers and what waits for a yes."""
    from . import app_tree
    from .agency import company, orchestra, space
    now = time.time() if now is None else now
    jobs = [dict(j, title=app_words.title(j.get("title"))) for j in _jobs(settings)]
    log = [dict(a, note=_plain(a.get("note"))) for a in orchestra.activity(settings, 1500)
           if now - float(a.get("ts") or 0) < 86400]
    status = space.company_status(settings)
    nodes: List[Dict[str, Any]] = []
    for n in app_tree.nodes(status, jobs, log, [], None, now, SEEN):
        # a try is a part of its worker's job, and a worker who leads two teams is still one worker
        if n["kind"] != "try" and all(n["id"] != seen["id"] for seen in nodes):
            nodes.append(n)
    if any(n["kind"] == "helper" for n in nodes):
        at = next(i for i, n in enumerate(nodes) if n["kind"] == "helper")
        nodes.insert(at, dict(nodes[0], id="team:Helpers", name="Helpers", kind="team", parent="dost"))
        for n in nodes[at + 1:]:
            if n["kind"] == "helper":
                n["parent"] = "team:Helpers"
    counted = company.numbers(jobs, company.day(now), now=now)
    goals = {g.get("team"): g for g in status["today"]}
    for n in nodes:
        t = next((t for t in status["teams"] if n["kind"] == "team" and t["team"] == n["name"]), None)
        if t:
            got, aim = counted.get(t["team"]), (goals.get(t["team"]) or {}).get("target")
            n["title"] = t["goal"][:1].upper() + t["goal"][1:]
            n["doing"] = f"Today, {t['number']}: {got if got is None else round(got)}".replace("None", "no number yet") \
                + (f", goal {round(aim)}" if aim is not None else "")
    return {"nodes": nodes, "frozen": frozen(settings), "at": _clock(now),
            "gate": [{"id": c["ref"], "title": c["title"]} for c in _cards(settings)],
            "handovers": [{"job": h["job"], "title": app_words.title(h["title"]), "from": h["from"], "to": h["to"], "at": h["at"]}
                          for h in status["handovers"]]}


def team(settings: Settings, name: str, worker: str = "", now: Optional[float] = None) -> Dict[str, Any]:
    """One team up close, or one of its workers: goal, desks, the live log and what the owner can press."""
    from . import app_control, app_worker
    from .agency import company, orchestra, space, steer
    now = time.time() if now is None else now
    jobs = [dict(j, title=app_words.title(j.get("title"))) for j in _jobs(settings)]
    status = space.company_status(settings)
    for t in status["teams"]:
        for j in t["running"]:
            j["title"] = app_words.title(j["title"])
    view = app_control.view(status, company.numbers(jobs, company.day(now), now=now), [], steer.paused(settings), frozen(settings))
    found = next((t for t in view["teams"] if t["team"] == name), None)
    if found is None:
        raise Refused(404, "Office has no team with that name.")
    found["does"] = found["does"][:1].upper() + found["does"][1:]
    if not worker:
        return {"team": found, "worker": None}
    if all(w["name"] != worker for w in found["workers"]):
        raise Refused(404, "That worker isn't on this team now.")
    job = next((j for j in jobs if j.get("status") == "running" and j.get("worker") == worker), None)
    log = [dict(a, note=_plain(a.get("note"))) for a in orchestra.activity(settings, 1500)] if job else []
    return {"team": found, "worker": app_worker.detail(worker, job, log, now)}


# What an empty table is waiting for, in the owner's words
EMPTY = {"releases": "Nothing waits to be released. A new version of Office's tools shows here with its tests, for your yes.",
         "pipelines": "No pipeline has run yet. One shows here when a schedule or a form starts it.",
         "triggers": "No pipeline runs on a schedule yet. You add one on the old dashboard for now.",
         "leads": "No sales leads yet. They show here when a form or a file brings one in.",
         "browser": "Office hasn't used its web browser yet. Each page it opens will be listed here."}


def tools(settings: Settings) -> Dict[str, Any]:
    """What the old dashboard shows, one table per tool. Only to look at: its uploads and buttons are still there."""
    from .agency import space

    def pairs(got: Dict[str, Any]) -> List[List[Any]]:
        return [[str(k).replace("_", " ").capitalize(), v if isinstance(v, (str, int, float)) else json.dumps(v, default=str)]
                for k, v in got.items()]
    each: List[Tuple[str, str, Callable[[], str], List[str], Callable[[], List[List[Any]]]]] = [
        ("models", "Models at work", lambda: space.models_now(settings),
         ["When", "Worker", "Model", "Job", "Status", "Note"], lambda: [r[:5] + [_plain(r[5])] for r in space.activity_rows(settings)]),
        ("releases", "Releases", lambda: "", space.RELEASE_COLUMNS, lambda: space.release_rows(settings)),
        ("whatsapp", "WhatsApp agent", lambda: "", ["What", "Now"], lambda: pairs(space.whatsapp_summary(settings))),
        ("pipelines", "Agent pipelines", lambda: "", ["#", "Pipeline", "Status", "Brain calls", "Note"], lambda: space.run_rows(settings)),
        ("triggers", "Pipeline schedules", lambda: "", ["#", "Name", "Kind", "When", "Next", "Pipeline", "Runs", "On"],
         lambda: space.trigger_rows(settings)),
        ("leads", "Sales leads", lambda: "", space.LEAD_COLUMNS, lambda: space.lead_rows(settings)),
        ("n8n", "n8n upkeep", lambda: "", ["What", "Now"], lambda: pairs(space.n8n_summary(settings))),
        ("browser", "Browser log", lambda: "", ["When", "Action", "Where", "Result"], lambda: space.browser_rows(settings))]
    out = []
    for key, name, line, columns, rows in each:
        try:
            out.append({"id": key, "name": name, "line": line(), "columns": columns, "rows": rows()[:100]})
        except Exception:  # one tool that can't be read mustn't hide the others
            out.append({"id": key, "name": name, "line": "Office couldn't read this one just now.", "columns": columns, "rows": []})
    return {"tools": [dict(t, empty=EMPTY.get(t["id"], "")) for t in out]}


def terminals(settings: Settings, now: Optional[float] = None) -> Dict[str, Any]:
    """What each worker writes, as text: the running jobs, then the last few that ended this hour."""
    from . import app_terminal_view
    from .agency import orchestra
    now = time.time() if now is None else now
    log, jobs = orchestra.activity(settings, 3000), [j for j in _jobs(settings) if j.get("worker")]
    live = [j for j in jobs if j.get("status") == "running"]
    ended = sorted((j for j in jobs if j.get("status") in ("done", "failed") and now - float(j.get("finished_at") or 0) < 3600),
                   key=lambda j: -float(j["finished_at"]))
    out = [dict(app_terminal_view.view(j, log, seen=0, boot=BOOT, limit=80), mine=False) for j in live[:24] + ended[:6]]
    for t in out:
        t["state"] = {"done": "finished"}.get(t["state"], t["state"])
        t["title"] = app_words.title(t.get("title"))
        t["lines"] = [dict(ln, text=_plain(ln.get("text"))) for ln in t["lines"]]
    return {"terminals": out, "why_not": WATCH_ONLY}


def _detail(value: Any, depth: int = 0) -> List[str]:
    """What a step would do, as plain lines, so a yes covers what was read."""
    if isinstance(value, dict):
        return [ln for k, v in value.items() for ln in
                ([f"{k}: {v}"] if not isinstance(v, (dict, list)) else [f"{k}:"] + ["  " + x for x in _detail(v, depth + 1)])]
    if isinstance(value, list):
        return [ln for v in value[:50] for ln in _detail(v, depth + 1)] + (["and more"] if len(value) > 50 else [])
    return [str(value)]


def _cards(settings: Settings) -> List[Dict[str, Any]]:
    from . import app_approvals
    from .agency import checks
    waiting = checks.listing(settings, "pending")
    # a task whose own draft waits also says so as a question; the draft's card is the one to answer
    asks = [t for t in dost.tasks(settings, state="ready", limit=200) if t.get("question") and t.get("needs") != "review"]
    cards = app_approvals.cards(waiting, dost.drafts(settings, status="waiting"), asks)
    args = {f"check:{c['id']}": c.get("args") or {} for c in waiting}
    for c in cards:
        if c["ref"] in args and not c["text"] and args[c["ref"]]:
            c["text"] = "\n".join(_detail(args[c["ref"]]))[:4000]
    return cards


def approvals(settings: Settings, can: bool) -> Dict[str, Any]:
    return {"cards": _cards(settings), "can": can, "decided": _decided(settings)}


def _log_file(settings: Settings) -> Path:
    return Path(settings.state) / "app-decisions.jsonl"


def _decided(settings: Settings, most: int = 10) -> List[Dict[str, Any]]:
    try:
        lines = _log_file(settings).read_text().splitlines()[-most:]
    except OSError:
        return []
    rows = [json.loads(ln) for ln in reversed(lines)]
    return [{"ref": r["ref"], "title": r.get("title", ""), "choice": r["decision"], "when": _clock(r["at"]),
             "device": r["device"], "undo": False} for r in rows]


def _docs(settings: Settings, text: bool = False) -> List[Dict[str, Any]]:
    out = []
    for d in dost_docs.documents(settings):
        p = Path(d["path"])
        title = p.stem[12:].replace("-", " ").strip().capitalize() or p.stem
        out.append({"name": d["name"], "title": title, "created_at": p.stat().st_mtime,
                    "text": dost_docs.read(settings, d["name"])["text"] if text else ""})
    return out


def results(settings: Settings) -> Dict[str, Any]:
    from . import app_results
    rows = app_results.listing(_jobs(settings), _docs(settings))[:100]
    shown = [dict({k: v for k, v in r.items() if k != "at"}, when=_clock(r["at"])) for r in rows]
    names = {t["ref"]: t["name"] for t in app_words.tidy([{"ref": r["ref"], "name": r["title"], "when": r["when"]} for r in shown])}
    return {"rows": [dict(r, title=names[r["ref"]]) for r in shown if r["ref"] in names], "open": None}


def result(settings: Settings, ref: str) -> Dict[str, Any]:
    from . import app_results
    got = app_results.detail(ref, _jobs(settings), _docs(settings, text=True))
    if got is None:
        raise Refused(404, "That result isn't here any more.")
    out = {"head": [], "rows": [], "text": "", "link": "", **got}
    out["when"], out["text"] = _clock(out.pop("at", 0) or 0), out["text"] or ""
    return out


def schedules(settings: Settings, can: bool) -> Dict[str, Any]:
    got = dost_routines.routines(settings)

    def line(r: Dict[str, Any]) -> Dict[str, Any]:
        rule = r["schedule"][len("weekly "):] if r["schedule"].startswith("weekly mon") else r["schedule"]
        return {"id": r["id"], "name": r["name"], "schedule": rule, "state": r["state"], "next": r["next"]}
    return {"can": can, "scheduled": [line(r) for r in got["scheduled"]], "watches": [line(r) for r in got["watches"]],
            "reminders": [{"id": r["id"], "text": r["text"], "when": r["when"]} for r in got["reminders"]]}


def settings_view(settings: Settings, can: bool, agent: str) -> Dict[str, Any]:
    from . import app_install
    from .agency.brain import Brain
    levels = {r["kind"]: r["level"] for r in dost_trust.levels(settings)}
    kinds = list(dict.fromkeys(HANDOFF + tuple(levels)))
    return {"can": can, "you": "You", "frozen": frozen(settings), "calls": Brain(settings).usage_today()["calls"],
            "install": app_install.steps(app_install.device(agent)),
            "people": [{"person": "You", "role": "admin" if can else "viewer"}], "invites": [],
            "devices": [{"id": "this", "device": "This device", "here": True, "when": "now"}],
            "handoff": [{"kind": (k[:1].upper() + k[1:]).replace(" gst", " GST"), "level": levels.get(k, dost_trust.DEFAULT)} for k in kinds]}


# --- what a press does ----------------------------------------------------------------------

def decide(settings: Settings, body: Dict[str, Any], person: Dict[str, Any], device: str,
           now: Optional[float] = None) -> Dict[str, Any]:
    """One yes, no or answer, only on what is still waiting and only as it was shown."""
    from . import app_approvals, app_guard
    from .agency import checks
    now = time.time() if now is None else now
    ref, choice = str(body.get("ref", "")), str(body.get("choice", ""))
    card = next((c for c in _cards(settings) if c["ref"] == ref), None)
    why = app_approvals.problem(card, choice, body.get("revision"))
    if why:
        raise Refused(409, why)
    why = app_guard.why_not(person, dict(card, office=person["office"], asked_by=""), now, only_approver=True)
    if why:
        raise Refused(403, why)
    kind, _, number = ref.partition(":")
    who, yes = person["person"], choice == "allow"
    said = f"pressed {choice} in the Office app"
    if kind == "draft":
        dost.decide_draft(settings, number, yes, said, who=who, revision=body.get("revision"))
    elif kind == "check":
        checks.decide(settings, int(number), yes, said, who=who)
    else:
        dost.answer(settings, number, choice, said, who=who)
    line = app_guard.record(person, card, "decline" if choice == "decline" else "allow", device, card["revision"], now)
    with open(_log_file(settings), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(line, title=card["title"], choice=choice)) + "\n")
    return {"ok": True}


def press(settings: Settings, body: Dict[str, Any], who: str) -> Dict[str, Any]:
    """Every other button. An unknown one is refused."""
    from .agency import steer
    act, ref, value = str(body.get("act", "")), body.get("ref"), str(body.get("value") or "")
    said = f"pressed {act} in the Office app"
    if act == "edit" and str(ref).startswith("draft:"):
        d = dost.edit_draft(settings, str(ref)[len("draft:"):], body=value)
        return {"ok": True, "revision": d["revision"]}
    try:
        if act in ("pause", "resume") and str(ref).startswith(("team:", "worker:")):
            steer.set_paused(settings, str(ref), act == "pause")
            return {"ok": True}
        if act in ("tell", "lesson"):
            steer.tell(settings, int(ref), value, lesson=act == "lesson")
            return {"ok": True}
        if act in ("first", "again", "stop-job"):
            {"first": steer.start_next, "again": steer.again, "stop-job": steer.stop}[act](settings, ref)
            return {"ok": True}
        if act == "goal":
            aim = float(value)
            if not 0 <= aim <= 1000:
                raise steer.SteerError("Give a number from 0 to 1,000.")
            from .agency import space
            space.set_team_goal(settings, str(ref), aim, "owner")
            return {"ok": True}
    except steer.SteerError as no:
        raise Refused(409, str(no)) from no
    if act in ("pause", "resume"):
        dost_routines.set_routine_state(settings, ref, act)
    elif act == "end-reminder":
        dost_routines.end_reminder(settings, ref)
    elif act == "add-schedule":
        rule = "weekly " + value if value.startswith("mon ") else value
        dost_routines.add_routine(settings, str(ref or "")[:80], rule, str(ref or ""))
    elif act == "handoff":
        dost_trust.set_level(settings, str(ref), value, said)
    elif act in ("freeze", "unfreeze"):
        freeze(settings, act == "freeze", who)
    elif act in ("invite", "role", "cancel-invite"):
        raise Refused(409, "Only you can open this office for now, because it's private.")
    elif act in ("sign-out", "end-device"):
        raise Refused(409, "You're signed in through Hugging Face, so sign out there.")
    else:
        raise Refused(404, "Office doesn't know that button.")
    return {"ok": True}


def code(settings: Settings, body: Dict[str, Any]) -> Dict[str, Any]:
    """A button of the Code page. Its worker rests while Office is frozen; the owner's own hands don't."""
    if body.get("act") == "send" and frozen(settings):
        raise Refused(409, "Office is frozen, so the worker rests. You can still change files yourself.")
    try:
        app_desk.press(app_desk.room(settings), body)
    except app_desk.CodeError as no:
        raise Refused(409, str(no)) from no
    return {"ok": True}


# --- the web part ----------------------------------------------------------------------------

def _files() -> List[str]:
    return ["./"] + list(STYLES) + list(SCRIPTS)


def _version() -> str:
    import hashlib
    h = hashlib.sha256()
    for name in STYLES + SCRIPTS:
        f = WEB / name
        h.update(f.read_bytes() if f.is_file() else b"-")
    return h.hexdigest()[:12]


def page(settings: Settings, can: bool) -> bytes:
    """The workers' shell, with the look and every script put in after it."""
    from . import app_shell
    html = app_shell.page("Your office", "Owner" if can else "Can look", waiting=len(_cards(settings)))
    html = html.replace('<link rel="stylesheet" href="layout.css">',
                        "".join(f'<link rel="stylesheet" href="{s}">' for s in STYLES), 1)
    html = html.replace('<link rel="icon" href="icon.svg">',
                        '<link rel="icon" href="icon-192.png"><link rel="apple-touch-icon" href="icon-180.png">', 1)
    html = html.replace('<script src="client.js" defer></script>',
                        "".join(f'<script src="{s}" defer></script>' for s in SCRIPTS), 1)
    if "main.js" not in html or "look.css" not in html or "icon.svg" in html:
        raise RuntimeError("the shell page has no place for the app's scripts or styles")
    return html.encode()


def _static(name: str) -> Optional[Tuple[str, bytes]]:
    if name in STYLES + SCRIPTS:
        return KINDS[Path(name).suffix], (WEB / name).read_bytes()
    if name in ("icon-180.png", "icon-192.png", "icon-512.png"):
        from . import app_icon
        return "image/png", app_icon.icon(int(name[5:8]))
    if name not in ("app.webmanifest", "sw.js"):
        return None
    from . import app_install
    if name == "app.webmanifest":
        return "application/manifest+json", app_install.manifest("Office").encode()
    return KINDS[".js"], app_install.service_worker(_files(), version=_version()).encode()


def _device(agent: str) -> str:
    return "phone" if any(w in agent for w in ("iPhone", "Android")) else "laptop"


def _api(settings: Settings, method: str, name: str, raw: bytes, headers: Dict[str, str],
         principal: auth.Principal) -> Answer:
    from . import app_live
    owner = principal is space_dost.OWNER   # came in through the private Space's own door
    can = owner
    agent = headers.get("user-agent", "")
    person = {"person": principal.name, "role": "admin" if owner else "viewer", "office": "home",
              "via": "session" if owner else "token", "signed_in_at": time.time()}
    if method == "GET":
        views: Dict[str, Callable[[], Dict[str, Any]]] = {
            "work": lambda: work(settings), "control": lambda: control(settings), "tools": lambda: tools(settings),
            "approvals": lambda: approvals(settings, can),
            "chat": lambda: {"can": can, "messages": [
                {"role": "owner" if m["role"] == "owner" else "dost", "text": m["text"]} for m in dost_chat.history(settings)]},
            "terminals": lambda: terminals(settings), "results": lambda: results(settings), "schedules": lambda: schedules(settings, can),
            "settings": lambda: settings_view(settings, can, agent)}
        if name.startswith("results/"):
            data = result(settings, name[len("results/"):])
        elif name.startswith("team/"):
            data = team(settings, *name[len("team/"):].split("/", 1))
        elif name == "code" or name.startswith("code/"):
            if not owner:
                raise Refused(403, "Only the owner can open the Code page.")
            data = app_desk.room(settings).view(name[len("code/"):])
        elif name in views:
            data = views[name]()
        else:
            raise Refused(404, "Office doesn't know that page.")
        status, body, extra = app_live.reply(data, headers.get("if-none-match"))
        return status, JSON, b"" if body is None else json.dumps(body, default=str).encode(), extra
    if not can:
        raise Refused(403, "You can look at this office, but not change it.")
    if headers.get("sec-fetch-site", "same-origin") != "same-origin" or JSON not in headers.get("content-type", ""):
        raise Refused(403, "That didn't come from the Office app.")
    if len(raw) > (MAX_CODE if name == "code" else MAX_BODY):
        raise Refused(413, "That's too long.")
    try:
        body = json.loads(raw.decode() or "{}")
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise Refused(400, "Send a JSON object.")
    if name == "say":
        done = dost_chat.say(settings, str(body.get("text", "")))
    elif name == "decide":
        done = decide(settings, body, person, _device(agent))
    elif name == "code":
        done = code(settings, body)
    elif name == "do":
        done = press(settings, body, principal.name)
    else:
        raise Refused(404, "Office doesn't know that button.")
    return 200, JSON, json.dumps({"ok": True, "revision": done.get("revision")}).encode(), {"Cache-Control": "no-store"}


def handle(settings: Settings, method: str, path: str, raw: bytes, headers: Dict[str, str],
           privacy: space_dost.Privacy) -> Answer:
    """One request: (status, content type, body, headers). Header names come in lower case."""
    name = path[len("/app/"):]
    try:
        if path == "/app":
            return 307, "text/plain", b"", {"Location": "app/"}
        principal = space_dost.principal_for(settings, headers.get("authorization"), privacy)
        if name.startswith("api/app/"):
            if principal is None:
                raise Refused(401, "Sign in first.")
            return _api(settings, method, name[len("api/app/"):], raw, headers, principal)
        if method != "GET":
            raise Refused(405, "Office can't do that here.")
        if name == "":
            from . import app_shell
            if principal is None:
                raise Refused(401, "Sign in first.")
            return (200, "text/html; charset=utf-8", page(settings, principal is space_dost.OWNER),
                    dict(app_shell.headers(), **{"Cache-Control": "no-store"}))
        found = _static(name)
        if found is None:
            raise Refused(404, "Not found.")
        return 200, found[0], found[1], {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
    except app_desk.CodeError as no:
        return 409, JSON, json.dumps({"error": str(no)}).encode(), {"Cache-Control": "no-store"}
    except Refused as no:
        return no.status, JSON, json.dumps({"error": str(no)}).encode(), {"Cache-Control": "no-store"}
    except (dost.DostError, ValueError, KeyError) as exc:
        words = str(exc) if isinstance(exc, dost.DostError) else "That didn't work. Nothing was changed."
        return 409, JSON, json.dumps({"error": words}).encode(), {"Cache-Control": "no-store"}


def keep(settings: Settings, after: Callable[[str], Any]) -> None:
    """Save what was just pressed: a free Space forgets its disk when it restarts."""
    try:
        space_dost.snapshot(settings)
    finally:
        after("app")


def add_routes(app: Any, settings: Settings, privacy: Optional[space_dost.Privacy] = None,
               after: Optional[Callable[[str], Any]] = None) -> None:
    """Put the app's routes first on the Gradio app's own server."""
    from starlette.background import BackgroundTask
    from starlette.concurrency import run_in_threadpool
    from starlette.requests import Request
    from starlette.responses import Response
    from starlette.routing import Route
    priv = privacy or space_dost.Privacy()

    async def endpoint(request: Request) -> Response:
        raw = await request.body() if request.method == "POST" else b""
        status, kind, data, extra = await run_in_threadpool(
            handle, settings, request.method, request.url.path, raw, {k.lower(): v for k, v in request.headers.items()}, priv)
        # saved once the answer has gone out, so a press never waits for the upload
        later = BackgroundTask(keep, settings, after) if after and request.method == "POST" and status == 200 else None
        return Response(data, status_code=status, headers=dict(extra, **{"Content-Type": kind}), background=later)

    for r in reversed([Route("/app", endpoint, methods=["GET"]), Route("/app/", endpoint, methods=["GET"]),
                       Route("/app/{rest:path}", endpoint, methods=["GET", "POST"])]):
        app.router.routes.insert(0, r)


def start(app: Any, settings: Settings, privacy: Optional[space_dost.Privacy] = None,
          after: Optional[Callable[[str], Any]] = None) -> None:
    """Everything the app needs on the Space: its routes, and "after" to save each press."""
    add_routes(app, settings, privacy, after)
