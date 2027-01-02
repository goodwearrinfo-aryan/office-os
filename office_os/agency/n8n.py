"""Self-hosted n8n: setup, monitoring, backups, security review and upgrades.

This is Office's own version of the "we run your n8n for you" service that
automation agencies sell. It talks to n8n's public REST API (`/api/v1`, with
the `X-N8N-API-KEY` header) and to `/healthz`, and it works on the
docker-compose file the instance runs from.

  check      is it up, which workflows fail and why (the NIM brain explains
             each failure in plain words, on a budget), which active
             workflows stopped succeeding
  backup     every workflow as JSON, with a manifest of hashes; logins are
             never exported (n8n's API only gives their names)
  diff       what changed between two backups: workflows added, removed,
             renamed, switched on or off, and which nodes changed
  security   a review of the compose file and .env, plus n8n's own audit
  setup      a compose file and .env for a new instance: Postgres, a pinned
             image, the port on localhost only, a random encryption key
  upgrade    compare the pinned version with n8n's latest release

Reading is free. Anything that changes the instance (switch a workflow on or
off, retry a failed run, restore from a backup, import a workflow, upgrade)
is a human check and runs only after a yes, once, through `carry_out`.

Standard library only. Nothing here runs docker or touches the server's shell.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import checks
from .brain import BrainError
from .store import Store, agency_root

Transport = Callable[[str, str, Dict[str, str], Optional[Dict[str, Any]]], Tuple[int, Any]]
TIMEOUT = 30
MAX_PAGES = 20
SOURCE = "n8n"
LATEST_URL = "https://api.github.com/repos/n8n-io/n8n/releases/latest"


class N8nError(RuntimeError):
    pass


def _http(method: str, url: str, headers: Dict[str, str], body: Optional[Dict[str, Any]]) -> Tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode() or "{}"
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode() or "{}")
        except ValueError:
            payload = {}
        return exc.code, payload
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise N8nError(f"couldn't reach n8n: {exc}")


class N8nClient:
    """A small client for n8n's public API. `transport` is swappable for tests."""

    def __init__(self, base_url: str, api_key: str, transport: Optional[Transport] = None,
                 clock: Callable[[], float] = time.time):
        if not base_url:
            raise N8nError("N8N_URL isn't set")
        self.base = base_url.rstrip("/")
        self.key = api_key
        self.transport = transport or _http
        self.clock = clock

    def _req(self, method: str, path: str, query: Optional[Dict[str, Any]] = None,
             body: Optional[Dict[str, Any]] = None, api: bool = True) -> Any:
        url = self.base + path
        q = {k: v for k, v in (query or {}).items() if v is not None}
        if q:
            url += "?" + urllib.parse.urlencode(q)
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if api:
            if not self.key:
                raise N8nError("N8N_API_KEY isn't set")
            headers["X-N8N-API-KEY"] = self.key
        status, payload = self.transport(method, url, headers, body)
        if status >= 400:
            msg = payload.get("message") if isinstance(payload, dict) else ""
            raise N8nError(f"n8n answered {status} for {method} {path}" + (f": {msg}" if msg else ""))
        return payload

    def _pages(self, path: str, query: Dict[str, Any], max_pages: int = MAX_PAGES) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        cursor = None
        for _ in range(max_pages):
            page = self._req("GET", path, dict(query, cursor=cursor))
            out.extend(page.get("data") or [])
            cursor = page.get("nextCursor")
            if not cursor:
                break
        return out

    # reads
    def health(self) -> Dict[str, Any]:
        start = self.clock()
        try:
            payload = self._req("GET", "/healthz", api=False)
        except N8nError as exc:
            return {"ok": False, "error": str(exc)}
        ms = int((self.clock() - start) * 1000)
        return {"ok": isinstance(payload, dict) and payload.get("status") == "ok", "ms": ms}

    def workflows(self) -> List[Dict[str, Any]]:
        return self._pages("/api/v1/workflows", {"limit": 100})

    def workflow(self, wid: Any) -> Dict[str, Any]:
        return self._req("GET", f"/api/v1/workflows/{wid}")

    def executions(self, status: Optional[str] = None, workflow_id: Any = None,
                   include_data: bool = False, since: float = 0.0,
                   max_pages: int = MAX_PAGES) -> List[Dict[str, Any]]:
        """Newest first, as n8n lists them; stops paging once runs are older than `since`."""
        out: List[Dict[str, Any]] = []
        cursor = None
        query = {"limit": 100, "status": status, "workflowId": workflow_id,
                 "includeData": "true" if include_data else None}
        for _ in range(max_pages):
            page = self._req("GET", "/api/v1/executions", dict(query, cursor=cursor))
            rows = page.get("data") or []
            out.extend(rows)
            cursor = page.get("nextCursor")
            oldest = min((_ts(r.get("stoppedAt") or r.get("startedAt")) for r in rows), default=0.0)
            if not cursor or (since and oldest and oldest < since):
                break
        return out

    def audit(self) -> Dict[str, Any]:
        return self._req("POST", "/api/v1/audit", body={})

    # writes: only ever called from carry_out, after a yes
    def activate(self, wid: Any) -> Any:
        return self._req("POST", f"/api/v1/workflows/{wid}/activate", body={})

    def deactivate(self, wid: Any) -> Any:
        return self._req("POST", f"/api/v1/workflows/{wid}/deactivate", body={})

    def retry(self, execution_id: Any) -> Any:
        return self._req("POST", f"/api/v1/executions/{execution_id}/retry", body={})

    def create_workflow(self, wf: Dict[str, Any]) -> Any:
        return self._req("POST", "/api/v1/workflows", body=writable(wf))

    def update_workflow(self, wid: Any, wf: Dict[str, Any]) -> Any:
        return self._req("PUT", f"/api/v1/workflows/{wid}", body=writable(wf))


def writable(wf: Dict[str, Any]) -> Dict[str, Any]:
    """The fields n8n's API accepts on create/update (it refuses read-only ones)."""
    return {"name": wf.get("name") or "Imported workflow", "nodes": wf.get("nodes") or [],
            "connections": wf.get("connections") or {},
            "settings": wf.get("settings") or {"executionOrder": "v1"}}


def _ts(value: Any) -> float:
    """n8n timestamps are ISO strings like 2026-12-24T10:00:00.000Z."""
    if isinstance(value, (int, float)):
        return float(value)
    if not value:
        return 0.0
    from datetime import datetime
    text = str(value).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        try:
            return datetime.fromisoformat(text.split(".")[0] + "+00:00").timestamp()
        except ValueError:
            return 0.0


def _error_text(execution: Dict[str, Any]) -> str:
    data = execution.get("data") or {}
    err = ((data.get("resultData") or {}).get("error") or {}) if isinstance(data, dict) else {}
    msg = err.get("message") or err.get("description") or ""
    node = (err.get("node") or {}).get("name") if isinstance(err.get("node"), dict) else ""
    msg = " ".join(str(msg).split())[:300]
    return f"{node}: {msg}" if node and msg else (msg or "no error message recorded")


# --- check: health, failures, stale workflows ---
def failures(executions: List[Dict[str, Any]], names: Dict[str, str], since: float) -> List[Dict[str, Any]]:
    groups: Dict[str, Dict[str, Any]] = {}
    for e in executions:
        if e.get("status") not in ("error", "crashed"):
            continue
        at = _ts(e.get("stoppedAt") or e.get("startedAt"))
        if at < since:
            continue
        wid = str(e.get("workflowId"))
        g = groups.setdefault(wid, {"workflow_id": wid, "workflow": names.get(wid, f"workflow {wid}"),
                                    "count": 0, "first": at, "last": at, "last_execution": None,
                                    "last_error": ""})
        g["count"] += 1
        g["first"] = min(g["first"], at)
        if at >= g["last"] or g["last_execution"] is None:
            g["last"], g["last_execution"], g["last_error"] = at, e.get("id"), _error_text(e)
    return sorted(groups.values(), key=lambda g: (-g["count"], g["workflow"]))


def stale(workflows: List[Dict[str, Any]], successes: List[Dict[str, Any]], now: float,
          days: int = 7) -> List[Dict[str, Any]]:
    """Active workflows with no successful run in `days` (that ran at all before)."""
    last_ok: Dict[str, float] = {}
    for e in successes:
        wid = str(e.get("workflowId"))
        last_ok[wid] = max(last_ok.get(wid, 0.0), _ts(e.get("stoppedAt") or e.get("startedAt")))
    out = []
    for w in workflows:
        wid = str(w.get("id"))
        if not w.get("active") or not _has_trigger(w):
            continue
        seen = last_ok.get(wid)
        if seen is None or now - seen > days * 86400:
            out.append({"workflow_id": wid, "workflow": w.get("name", wid),
                        "last_success": seen, "days": None if seen is None else int((now - seen) // 86400)})
    return out


def _has_trigger(w: Dict[str, Any]) -> bool:
    for n in w.get("nodes") or []:
        t = str(n.get("type", "")).lower()
        if "trigger" in t or t.endswith(".webhook") or t.endswith(".cron"):
            return True
    return not w.get("nodes")  # list views may omit nodes: assume it can run


def explain(brain, failure: Dict[str, Any]) -> Dict[str, str]:
    """One fast NIM call: what went wrong in plain words and what to try."""
    msgs = [{"role": "system", "content":
             "You help a small business owner keep their n8n automations running. Given a failing "
             "workflow and its last error, reply only with JSON {\"cause\": ..., \"fix\": ...}, each "
             "one plain sentence with no jargon. Never suggest disabling security."},
            {"role": "user", "content": json.dumps({"workflow": failure["workflow"],
                                                    "failed_runs": failure["count"],
                                                    "last_error": failure["last_error"]})}]
    out = brain.chat_json(msgs, tier="fast", purpose=f"n8n failure: {failure['workflow']}", max_tokens=200)
    return {"cause": str(out.get("cause", ""))[:300], "fix": str(out.get("fix", ""))[:300]}


def _reports(settings) -> Store:
    return Store(agency_root(settings), "n8n_reports")


def check(settings, client: N8nClient, brain=None, window_hours: int = 24, stale_days: int = 7,
          max_explain: int = 5, deactivate_after: int = 10, now: Optional[float] = None) -> Dict[str, Any]:
    """Look the instance over, save a report, and ask (as checks) for the fixes it suggests."""
    now = client.clock() if now is None else now
    health = client.health()
    report: Dict[str, Any] = {"at": now, "health": health, "failures": [], "stale": [],
                              "asked": [], "notes": []}
    if not health.get("ok"):
        report["notes"].append("n8n isn't answering its health check")
    try:
        wfs = client.workflows()
    except N8nError as exc:
        report["notes"].append(str(exc))
        return _reports(settings).add(report)
    names = {str(w.get("id")): w.get("name", "") for w in wfs}
    report["workflows"] = len(wfs)
    report["active"] = sum(1 for w in wfs if w.get("active"))
    since = now - window_hours * 3600
    errs = client.executions(status="error", include_data=True, since=since)
    fails = failures(errs, names, since)
    used = 0
    for f in fails:
        if brain is not None and used < max_explain:
            try:
                f.update(explain(brain, f))
            except BrainError as exc:
                f["cause"], f["fix"] = "", ""
                report["notes"].append(f"couldn't explain {f['workflow']}: {exc}")
            used += 1
        if f.get("last_execution") is not None:
            c = checks.ask(settings, SOURCE, "n8n_retry", {"execution_id": f["last_execution"]},
                           f"Retry the last failed run of {f['workflow']} (run {f['last_execution']})",
                           risk="medium", ref=f"n8n:retry:{f['last_execution']}")
            report["asked"].append(c["id"])
        active = next((w for w in wfs if str(w.get("id")) == f["workflow_id"]), {}).get("active")
        if active and f["count"] >= deactivate_after:
            c = checks.ask(settings, SOURCE, "n8n_deactivate", {"workflow_id": f["workflow_id"]},
                           f"Switch off {f['workflow']}: it failed {f['count']} times in {window_hours} hours",
                           risk="medium", ref=f"n8n:deactivate:{f['workflow_id']}:{int(f['last'])}")
            report["asked"].append(c["id"])
    report["failures"] = fails
    successes = client.executions(status="success", since=now - stale_days * 86400)
    report["stale"] = stale(wfs, successes, now, stale_days)
    return _reports(settings).add(report)


def latest_report(settings) -> Optional[Dict[str, Any]]:
    items = _reports(settings).all()
    return items[-1] if items else None


# --- backups and change tracking ---
def _digest(wf: Dict[str, Any]) -> str:
    keep = {k: wf.get(k) for k in ("name", "nodes", "connections", "settings")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()


def backup_root(settings) -> Path:
    return agency_root(settings) / "n8n-backups"


def backup(settings, client: N8nClient, keep: int = 30, now: Optional[float] = None) -> Dict[str, Any]:
    """Save every workflow, in full, under <state>/agency/n8n-backups/<UTC time>/."""
    now = client.clock() if now is None else now
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    root = backup_root(settings)
    dest = root / stamp
    n = 1
    while dest.exists():
        dest, n = root / f"{stamp}-{n}", n + 1
    dest.mkdir(parents=True)
    manifest = []
    for w in client.workflows():
        full = w if w.get("nodes") is not None else client.workflow(w["id"])
        full = {k: v for k, v in full.items() if k not in ("shared",)}
        name = f"{w['id']}.json"
        (dest / name).write_text(json.dumps(full, indent=1, sort_keys=True))
        (dest / name).chmod(0o600)
        manifest.append({"id": str(w["id"]), "name": full.get("name", ""), "active": bool(full.get("active")),
                         "file": name, "sha256": _digest(full),
                         "nodes": sorted(n.get("name", "") for n in full.get("nodes") or [])})
    (dest / "manifest.json").write_text(json.dumps({"at": now, "workflows": manifest}, indent=1))
    removed = _rotate(root, keep)
    return {"dir": str(dest), "workflows": len(manifest), "rotated_out": removed}


def _rotate(root: Path, keep: int) -> List[str]:
    if keep <= 0:
        return []
    dirs = sorted(p for p in root.iterdir() if p.is_dir() and (p / "manifest.json").is_file())
    gone = []
    for old in dirs[:-keep]:
        for f in old.iterdir():
            f.unlink()
        old.rmdir()
        gone.append(old.name)
    return gone


def backups(settings) -> List[str]:
    root = backup_root(settings)
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if (p / "manifest.json").is_file())


def _manifest(path: Path) -> Dict[str, Dict[str, Any]]:
    data = json.loads((path / "manifest.json").read_text())
    return {w["id"]: w for w in data.get("workflows", [])}


def diff(old_dir: Path, new_dir: Path) -> Dict[str, Any]:
    old, new = _manifest(Path(old_dir)), _manifest(Path(new_dir))
    out: Dict[str, Any] = {"added": [], "removed": [], "changed": []}
    for wid, w in new.items():
        if wid not in old:
            out["added"].append({"id": wid, "name": w["name"]})
    for wid, w in old.items():
        if wid not in new:
            out["removed"].append({"id": wid, "name": w["name"]})
    for wid in sorted(set(old) & set(new)):
        a, b = old[wid], new[wid]
        what = []
        if a["name"] != b["name"]:
            what.append(f"renamed from {a['name']!r}")
        if a["active"] != b["active"]:
            what.append("switched on" if b["active"] else "switched off")
        added = sorted(set(b["nodes"]) - set(a["nodes"]))
        dropped = sorted(set(a["nodes"]) - set(b["nodes"]))
        if added:
            what.append("nodes added: " + ", ".join(added))
        if dropped:
            what.append("nodes removed: " + ", ".join(dropped))
        if a["sha256"] != b["sha256"] and not (added or dropped or a["name"] != b["name"]):
            what.append("settings or node details changed")
        if what:
            out["changed"].append({"id": wid, "name": b["name"], "what": what})
    return out


def ask_restore(settings, backup_dir: Path, workflow_id: Any) -> Dict[str, Any]:
    path = Path(backup_dir) / f"{workflow_id}.json"
    if not path.is_file():
        raise N8nError(f"no workflow {workflow_id} in {backup_dir}")
    wf = json.loads(path.read_text())
    return checks.ask(settings, SOURCE, "n8n_restore", {"workflow_id": str(workflow_id), "file": str(path)},
                      f"Put {wf.get('name', workflow_id)} back as it was in backup {Path(backup_dir).name}",
                      risk="high", ref=f"n8n:restore:{workflow_id}:{Path(backup_dir).name}")


def inventory(workflows: List[Dict[str, Any]]) -> str:
    """A plain runbook: each workflow, what starts it, and which logins it uses."""
    lines = ["# n8n workflows", ""]
    for w in sorted(workflows, key=lambda w: str(w.get("name", ""))):
        nodes = w.get("nodes") or []
        triggers = [n.get("name", "") for n in nodes if _is_trigger_node(n)]
        creds = sorted({c.get("name", t) for n in nodes for t, c in (n.get("credentials") or {}).items()
                        if isinstance(c, dict)})
        lines.append(f"## {w.get('name', w.get('id'))} ({'on' if w.get('active') else 'off'})")
        lines.append(f"- Starts from: {', '.join(triggers) or 'run by hand or by another workflow'}")
        lines.append(f"- Steps: {len(nodes)}")
        lines.append(f"- Logins used: {', '.join(creds) or 'none'}")
        lines.append("")
    return "\n".join(lines)


def _is_trigger_node(n: Dict[str, Any]) -> bool:
    t = str(n.get("type", "")).lower()
    return "trigger" in t or t.endswith(".webhook") or t.endswith(".cron")


# --- security review ---
def _env_lines(text: str) -> Dict[str, str]:
    out = {}
    for line in (text or "").splitlines():
        line = line.strip().lstrip("-").strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Z][A-Z0-9_]*)\s*[=:]\s*(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2).strip().strip("'\"")
    return out


def image_tag(compose: str) -> Optional[str]:
    m = re.search(r"image:\s*['\"]?(?:[\w.\-]+/)?n8nio/n8n(?::([\w.\-]+))?", compose or "")
    if not m:
        return None
    return m.group(1) or "latest"


def security_review(compose: str, env_text: str = "", audit: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    env = _env_lines(compose)
    env.update(_env_lines(env_text))
    found: List[Dict[str, str]] = []

    def add(level: str, what: str, fix: str) -> None:
        found.append({"level": level, "what": what, "fix": fix})

    if not env.get("N8N_ENCRYPTION_KEY"):
        add("high", "No N8N_ENCRYPTION_KEY is set, so saved logins depend on a key inside the container",
            "Set N8N_ENCRYPTION_KEY in .env and keep a copy somewhere safe")
    if str(env.get("N8N_SECURE_COOKIE", "")).lower() == "false":
        add("high", "N8N_SECURE_COOKIE is false, so the sign-in cookie can travel without HTTPS",
            "Put n8n behind HTTPS and remove N8N_SECURE_COOKIE=false")
    if re.search(r"['\"]?(?:0\.0\.0\.0:)?5678:5678['\"]?", compose or "") and "127.0.0.1:5678" not in (compose or ""):
        add("medium", "Port 5678 is open to the whole network", "Publish it as 127.0.0.1:5678:5678 behind a reverse proxy")
    tag = image_tag(compose)
    if tag in ("latest", "next"):
        add("medium", f"The image tag is {tag!r}, so a restart can upgrade n8n without anyone choosing to",
            "Pin a version, such as n8nio/n8n:1.x.y")
    if env.get("DB_TYPE", "sqlite") in ("sqlite", ""):
        add("low", "n8n stores everything in SQLite inside the container",
            "Use Postgres (DB_TYPE=postgresdb) with its own volume and backups")
    if str(env.get("EXECUTIONS_DATA_PRUNE", "")).lower() != "true":
        add("low", "Old run data is never cleaned up, so the database keeps growing",
            "Set EXECUTIONS_DATA_PRUNE=true and EXECUTIONS_DATA_MAX_AGE=336")
    if not env.get("GENERIC_TIMEZONE"):
        add("low", "No GENERIC_TIMEZONE, so schedules run on UTC", "Set GENERIC_TIMEZONE=Asia/Kolkata (or yours)")
    if str(env.get("N8N_BLOCK_ENV_ACCESS_IN_NODE", "")).lower() == "false":
        add("medium", "Workflows can read the server's environment variables, keys included",
            "Remove N8N_BLOCK_ENV_ACCESS_IN_NODE=false")
    if "healthcheck" not in (compose or ""):
        add("low", "The container has no health check", "Add a healthcheck on /healthz")
    for title, section in (audit or {}).items():
        for item in (section or {}).get("sections", []) if isinstance(section, dict) else []:
            add("medium", f"n8n audit, {title}: {item.get('title', '')}",
                str(item.get("recommendation", "see n8n's audit"))[:200])
    return found


# --- setup ---
def compose_file(version: str, domain: str = "localhost", tz: str = "Asia/Kolkata") -> str:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version or ""):
        raise N8nError("pin an exact n8n version, like 1.95.3")
    return f"""# n8n with Postgres, made by Office. Put a reverse proxy with HTTPS in front of port 5678.
services:
  postgres:
    image: postgres:16-alpine
    restart: unless-stopped
    env_file: .env
    environment:
      POSTGRES_USER: ${{POSTGRES_USER}}
      POSTGRES_PASSWORD: ${{POSTGRES_PASSWORD}}
      POSTGRES_DB: n8n
    volumes:
      - pg_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${{POSTGRES_USER}} -d n8n"]
      interval: 10s
      retries: 5
  n8n:
    image: docker.n8n.io/n8nio/n8n:{version}
    restart: unless-stopped
    env_file: .env
    environment:
      DB_TYPE: postgresdb
      DB_POSTGRESDB_HOST: postgres
      DB_POSTGRESDB_DATABASE: n8n
      DB_POSTGRESDB_USER: ${{POSTGRES_USER}}
      DB_POSTGRESDB_PASSWORD: ${{POSTGRES_PASSWORD}}
      N8N_HOST: {domain}
      N8N_PROTOCOL: https
      WEBHOOK_URL: https://{domain}/
      GENERIC_TIMEZONE: {tz}
      TZ: {tz}
      EXECUTIONS_DATA_PRUNE: "true"
      EXECUTIONS_DATA_MAX_AGE: "336"
      N8N_DIAGNOSTICS_ENABLED: "false"
    ports:
      - "127.0.0.1:5678:5678"
    volumes:
      - n8n_data:/home/node/.n8n
    depends_on:
      postgres:
        condition: service_healthy
    healthcheck:
      test: ["CMD-SHELL", "wget -qO- http://localhost:5678/healthz || exit 1"]
      interval: 30s
      retries: 3
volumes:
  pg_data:
  n8n_data:
"""


def env_file() -> str:
    return ("# Keep this file private and back it up: without N8N_ENCRYPTION_KEY saved logins can't be read.\n"
            f"N8N_ENCRYPTION_KEY={secrets.token_hex(24)}\n"
            "POSTGRES_USER=n8n\n"
            f"POSTGRES_PASSWORD={secrets.token_urlsafe(24)}\n")


def setup(dest: Path, version: str, domain: str = "localhost", tz: str = "Asia/Kolkata") -> List[str]:
    """Write docker-compose.yml and .env into an empty or new folder. Never overwrites."""
    dest = Path(dest)
    files = {"docker-compose.yml": compose_file(version, domain, tz), ".env": env_file()}
    for name in files:
        if (dest / name).exists():
            raise N8nError(f"{dest / name} already exists; Office won't overwrite it")
    dest.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (dest / name).write_text(text)
    (dest / ".env").chmod(0o600)
    return [str(dest / n) for n in files]


# --- upgrades ---
def _ver(text: str) -> Optional[Tuple[int, int, int]]:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]


def latest_release(transport: Optional[Transport] = None) -> str:
    status, payload = (transport or _http)("GET", LATEST_URL, {"Accept": "application/vnd.github+json"}, None)
    tag = payload.get("tag_name", "") if isinstance(payload, dict) else ""
    v = _ver(tag)
    if status >= 400 or not v:
        raise N8nError("couldn't read n8n's latest release")
    return "%d.%d.%d" % v


def upgrade_plan(compose: str, latest: str) -> Dict[str, Any]:
    tag = image_tag(compose)
    cur, new = _ver(tag or ""), _ver(latest)
    if tag is None:
        return {"needed": False, "why": "no n8n image in this compose file"}
    if cur is None:
        return {"needed": False, "current": tag, "latest": latest,
                "why": f"the image tag {tag!r} isn't a pinned version; pin one first"}
    if new is None or cur >= new:
        return {"needed": False, "current": tag, "latest": latest, "why": "already on the latest"}
    major = new[0] > cur[0]
    return {"needed": True, "current": tag, "latest": latest, "major": major,
            "why": ("a new major version: read n8n's breaking-changes notes first" if major
                    else "a newer release is out")}


def ask_upgrade(settings, compose_path: Path, latest: str) -> Optional[Dict[str, Any]]:
    plan = upgrade_plan(Path(compose_path).read_text(), latest)
    if not plan["needed"]:
        return None
    return checks.ask(settings, SOURCE, "n8n_upgrade",
                      {"compose": str(compose_path), "from": plan["current"], "to": plan["latest"]},
                      f"Upgrade n8n from {plan['current']} to {plan['latest']} (a backup is taken first)"
                      + (". This is a major version." if plan["major"] else ""),
                      risk="high" if plan["major"] else "medium",
                      ref=f"n8n:upgrade:{plan['current']}:{plan['latest']}")


def _apply_upgrade(compose_path: Path, old: str, new: str) -> Dict[str, Any]:
    path = Path(compose_path)
    text = path.read_text()
    if image_tag(text) != old:
        raise N8nError(f"the compose file no longer pins {old}; nothing changed")
    (path.parent / (path.name + f".before-{new}")).write_text(text)
    path.write_text(re.sub(r"(n8n(?:io)?/n8n:)" + re.escape(old), r"\g<1>" + new, text, count=1))
    return {"compose": str(path), "kept_copy": path.name + f".before-{new}",
            "next": f"cd {path.parent} && docker compose pull n8n && docker compose up -d n8n"}


# --- carry out an approved check ---
def carry_out(settings, client: Optional[N8nClient], check_id: Any) -> Dict[str, Any]:
    c = checks.claim(settings, check_id)
    a, args = c["action"], c["args"]
    try:
        if a == "n8n_retry":
            result = client.retry(args["execution_id"])
        elif a == "n8n_deactivate":
            result = client.deactivate(args["workflow_id"])
        elif a == "n8n_activate":
            result = client.activate(args["workflow_id"])
        elif a == "n8n_restore":
            wf = json.loads(Path(args["file"]).read_text())
            result = client.update_workflow(args["workflow_id"], wf)
        elif a == "n8n_import":
            wf = dict(args["workflow"])
            wf.pop("active", None)  # n8n creates it switched off; switching on is its own yes
            result = client.create_workflow(wf)
        elif a == "n8n_upgrade":
            if client is not None:
                result = {"backup": backup(settings, client)}
            else:
                result = {}
            result.update(_apply_upgrade(Path(args["compose"]), args["from"], args["to"]))
        else:
            raise N8nError(f"{a} isn't an n8n action")
    except (N8nError, OSError, KeyError, ValueError) as exc:
        checks.finish(settings, c["id"], False, {"error": str(exc)})
        raise N8nError(f"check #{c['id']} failed: {exc}")
    if isinstance(result, dict):
        result = {k: v for k, v in result.items() if k not in ("nodes", "connections")}
    checks.finish(settings, c["id"], True, result)
    return checks.get(settings, c["id"])


def run_approved(settings, client: Optional[N8nClient]) -> List[Dict[str, Any]]:
    done = []
    for c in checks.listing(settings, checks.APPROVED):
        if c["source"] != SOURCE:
            continue
        try:
            done.append(carry_out(settings, client, c["id"]))
        except (N8nError, checks.CheckError) as exc:
            done.append({"id": c["id"], "error": str(exc)})
    return done


def client_from_env(env: Optional[Dict[str, str]] = None, transport: Optional[Transport] = None) -> N8nClient:
    import os
    env = dict(os.environ if env is None else env)
    return N8nClient(env.get("N8N_URL", ""), env.get("N8N_API_KEY", ""), transport)
